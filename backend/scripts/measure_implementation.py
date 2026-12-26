"""実装まとめ(docs/implementation_summary.md)の数字を、実コードと実テストから測る。

実行(backend で): .venv\\Scripts\\python.exe scripts/measure_implementation.py
出力: docs/img/implementation_facts.json(図は scripts/make_implementation_figures.py がこれを読む)

意図: 設定の既定値・ミドルウェアの順番・テスト件数を手で写すと、コードとずれる。ここで測ったものだけを図と表に使う。
やらないこと: Gemini / Omni / HeyGen / Ollama は呼ばない(偽物かモック)。.env も読まない。
必要なもの: backend の依存(dev グループ)と、フロントの依存(npm ci 済み。node が PATH にあること)。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
FRONTEND = ROOT / "frontend"
OUT = ROOT / "docs" / "img" / "implementation_facts.json"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

import app.main as main_mod  # noqa: E402
import app.security as security  # noqa: E402
from app.agents.mock import MockChatResponder, MockLessonPlanner  # noqa: E402
from app.config import Settings  # noqa: E402

logging.disable(logging.CRITICAL)


# ---- 1. 設定 ----
def settings_table() -> list[dict]:
    rows = []
    for name, field in Settings.model_fields.items():
        rows.append({"env": name.upper(), "default": field.default, "secret": "SecretStr" in str(field.annotation)})
    return rows


# ---- 2. ミドルウェアと、ルートの Depends の順番 ----
def layers(app) -> dict:
    routes = []
    for router in (main_mod.router, main_mod.admin_router):
        for route in router.routes:
            names = [d.call.__name__ for d in route.dependant.dependencies]
            routes.append({"method": sorted(route.methods)[0], "path": route.path, "depends": names})
    return {"middleware_outer_to_inner": [m.cls.__name__ for m in app.user_middleware], "routes": routes}


# ---- 3. どの層が先に断るか(2 つの違反を同時に起こし、勝ったほうの応答を見る) ----
def make(tmp: str, **over) -> Settings:
    base = dict(
        _env_file=None, mock_mode=True, google_api_key=None, heygen_api_key=None, demo_llm_enabled=False, local_enabled=False,
        video_cache_dir=f"{tmp}/v", library_dir="", curriculum_db_path=f"{tmp}/c.sqlite3", mock_video_delay_seconds=0,
        allowed_hosts="testserver", rate_limit_per_minute=1000,
    )
    return Settings(**{**base, **over})


H = {"X-Runtime-Mode": "production"}  # 差し込んだ部品(services)を使う。モックなので外部へは出ない
UNIT = {"unit_id": "zzz-no-such-unit"}
BIG = b"x" * (main_mod.MAX_JSON_BYTES + 1)


def order_probes(tmp: str) -> list[dict]:
    out = []

    def add(label, expect_first, response):
        out.append({"probe": label, "status": response.status_code, "first": expect_first,
                    "security_headers": "x-content-type-options" in response.headers})

    def exhausted(c):
        c.app.state.limiter = security.RateLimiter(1)
        c.app.state.limiter.record("testclient")  # もう上限に達している状態(TestClient の接続元の名前)

    with TestClient(main_mod.create_app(make(tmp, demo_access_code=SecretStr("right")))) as c:
        add("偽の Host + 大きすぎる本文", "Host 検証", c.post("/api/lessons", content=BIG, headers={**H, "Host": "evil.example"}))
        exhausted(c)
        assert c.get("/api/curriculum", headers=H).status_code == 429  # 前提の確認: ほんとうに上限に達している
        add("大きすぎる本文 + レート上限", "BodyLimit", c.post("/api/lessons", content=BIG, headers=H))
        add("壊れた JSON + レート上限", "レート制限", c.post("/api/lessons", content=b"{", headers={**H, "Content-Type": "application/json"}))
        add("レート上限 + 間違ったコード", "レート制限", c.post("/api/lessons", json=UNIT, headers={**H, "X-Demo-Code": "wrong"}))
        assert not c.app.state.failure_limiter._hits  # レート制限で断られた分は、コードの間違いに数えない
        c.app.state.limiter = security.RateLimiter(1000)
        add("間違ったコード + 項目の形が不正", "アクセスコード", c.post("/api/lessons", json={"unit_id": "!!"}, headers={**H, "X-Demo-Code": "wrong"}))
        add("正しいコード + 項目の形が不正", "入力の検証", c.post("/api/lessons", json={"unit_id": "!!"}, headers={**H, "X-Demo-Code": "right"}))
        add("正しいコード + 無い単元", "ルートの処理", c.post("/api/lessons", json=UNIT, headers={**H, "X-Demo-Code": "right"}))
        for _ in range(20):
            last = c.post("/api/lessons", json=UNIT, headers={**H, "X-Demo-Code": "wrong"})
        add("コードの間違いを続けたあと", "失敗回数の上限", last)
        add("↑の直後に正しいコード", "失敗回数の上限", c.post("/api/lessons", json=UNIT, headers={**H, "X-Demo-Code": "right"}))
    return out


# ---- 4. 予算と、映像づくりの失敗 ----
def wait(c, lesson_id):
    for _ in range(500):
        body = c.get(f"/api/lessons/{lesson_id}", headers=H).json()
        if body["status"] in ("ready", "failed", "refused"):
            return body
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError("lesson did not finish")


def budget_probes(tmp: str) -> dict:
    out = {}
    with TestClient(main_mod.create_app(make(tmp + "/b", max_videos_per_day=2))) as c:
        units = [u.id for u in c.app.state.services.curriculum.units() if u.media == "video"]
        states = []
        for unit_id in units[:4]:
            view = wait(c, c.post("/api/lessons", json={"unit_id": unit_id}, headers=H).json()["id"])
            states.append({"status": view["status"], "video": view["video_status"]})
        out["mock_videos_with_limit_2"] = states
        out["mock_chat_budget_is_none"] = c.app.state.services.chat_budget is None

    class DiskFull(main_mod.VideoCache):
        def put(self, key, data):
            raise OSError("disk full")

    with TestClient(main_mod.create_app(make(tmp + "/d"), cache=DiskFull(tmp + "/d/v2"))) as c:
        view = wait(c, c.post("/api/lessons", json={"unit_id": units[0]}, headers=H).json()["id"])
        out["video_write_oserror"] = {"status": view["status"], "video": view["video_status"], "has_lesson": view["lesson"] is not None}

    # 会話の予算は「授業がある」ことを確かめたあとに減る。答えに失敗しても戻らない
    class Broken(MockChatResponder):
        async def reply(self, **_):
            raise RuntimeError("x")

    with TestClient(main_mod.create_app(make(tmp + "/e"), planner=MockLessonPlanner(), responder=Broken())) as c:
        c.app.state.services.chat_budget = main_mod.DailyBudget(1)
        slides = next(u.id for u in c.app.state.services.curriculum.units() if u.media == "slides")
        ok = wait(c, c.post("/api/lessons", json={"unit_id": slides}, headers=H).json()["id"])["id"]
        ask = lambda i: c.post(f"/api/lessons/{i}/chat", json={"message": "a"}, headers=H).status_code  # noqa: E731
        out["chat_statuses_limit_1"] = {"無い授業": ask("0" * 32), "1 回目(答えの作成に失敗)": ask(ok), "2 回目": ask(ok)}
    return out


# ---- 5. レート制限 × 2 秒ごとのポーリング(本物の RateLimiter を、偽の時計で動かす) ----
POLL_SECONDS, GIVE_UP_AFTER = 2.0, 5  # frontend/src/hooks/useLessonPolling.ts の INTERVAL_MS / MAX_CONSECUTIVE_FAILURES


def poll_gives_up_at(limit: int, clients: int, burst: int, horizon: float = 300, latency: float = 0.05) -> float | None:
    """同じ接続元に見える clients 人が授業の準備を待つとき、最初の 1 人があきらめる時刻(秒)。あきらめなければ None。

    burst: 待ち始めた瞬間に、すでに数えられている他のリクエスト(画面の読み込みなど)の数。1 回の往復は latency 秒とする。
    """
    now = [0.0]
    real = security.time.monotonic
    security.time.monotonic = lambda: now[0]
    try:
        limiter = security.RateLimiter(limit)
        for _ in range(burst):
            limiter.record("same")
        nxt = [i * POLL_SECONDS / clients for i in range(clients)]
        fails = [0] * clients
        while min(nxt) < horizon:
            now[0] = min(nxt)
            i = nxt.index(now[0])
            try:
                limiter.check("same")
                fails[i] = 0
            except security.HTTPException:
                fails[i] += 1
                if fails[i] >= GIVE_UP_AFTER:
                    return round(now[0], 1)
            nxt[i] = now[0] + POLL_SECONDS + latency
        return None
    finally:
        security.time.monotonic = real


def polling_grid() -> dict:
    default = Settings.model_fields["rate_limit_per_minute"].default
    limits, clients, bursts = sorted({30, 60, default, 120, 300, 600}), [1, 2, 3, 5, 10], list(range(0, 61, 5))
    return {
        "poll_seconds": POLL_SECONDS, "give_up_after": GIVE_UP_AFTER, "horizon": 300, "latency": 0.05,
        "limits": limits, "clients": clients, "bursts": bursts, "burst_clients": 2,
        "by_clients": [[poll_gives_up_at(li, c, 0) for c in clients] for li in limits],
        "by_burst": {str(default): [poll_gives_up_at(default, 2, b) for b in bursts]},
    }


# ---- 6. テスト(実際に走らせて数える) ----
def run_backend_tests(tmp: str) -> dict:
    xml = Path(tmp) / "junit.xml"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp}/pt", f"--junitxml={xml}"],
                   cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, check=False)
    cases = list(ET.parse(xml).getroot().iter("testcase"))
    bad = sum(1 for c in cases if c.find("failure") is not None or c.find("error") is not None)
    skipped = sum(1 for c in cases if c.find("skipped") is not None)
    files = Counter(c.get("classname").split(".")[1] for c in cases)
    return {"total": len(cases), "passed": len(cases) - bad - skipped, "failed": bad, "skipped": skipped, "files": dict(files)}


def run_frontend_tests(tmp: str) -> dict:
    out = Path(tmp) / "vitest.json"
    vitest = FRONTEND / "node_modules" / "vitest" / "vitest.mjs"
    subprocess.run(["node", str(vitest), "run", "--reporter=json", f"--outputFile={out}"], cwd=FRONTEND, stdout=subprocess.DEVNULL, check=False)
    data = json.loads(out.read_text(encoding="utf-8"))
    files = {Path(f["name"]).name: len(f["assertionResults"]) for f in data["testResults"]}
    return {"total": data["numTotalTests"], "passed": data["numPassedTests"], "failed": data["numFailedTests"], "files": files}


def dump_flow() -> dict:
    r = subprocess.run(["node", "scripts/dump-flow.mjs"], cwd=FRONTEND, capture_output=True, encoding="utf-8", check=True)
    return json.loads(r.stdout)


def main() -> None:
    os.chdir(BACKEND)
    for name in Settings.model_fields:
        os.environ.pop(name.upper(), None)  # この PC の環境変数に左右されないように(このプロセスだけ)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = main_mod.create_app(make(tmp))
        facts = {
            "settings": settings_table(),
            "layers": layers(app),
            "order_probes": order_probes(tmp),
            "budget_probes": budget_probes(tmp),
            "polling": polling_grid(),
            "flow": dump_flow(),
            "tests": {"backend": run_backend_tests(tmp), "frontend": run_frontend_tests(tmp)},
        }
    OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("saved", OUT.relative_to(ROOT))
    for key in ("order_probes", "budget_probes", "polling", "tests"):
        print(key, json.dumps(facts[key], ensure_ascii=False))
    print(facts["layers"]["middleware_outer_to_inner"])
    for r in facts["layers"]["routes"]:
        print(r["method"], r["path"], r["depends"])
    print(json.dumps(facts["flow"], ensure_ascii=False))


if __name__ == "__main__":
    main()
