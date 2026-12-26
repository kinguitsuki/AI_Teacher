"""実装まとめの図を作る。

実行: python scripts/make_implementation_figures.py   → docs/img/impl_*.png(日本語)と impl_*_en.png(英語)
先に: scripts/measure_implementation.py が書いた docs/img/implementation_facts.json(数字はすべてここから読む)
依存: matplotlib だけ。アプリは import しない。日本語フォントは Yu Gothic / Meiryo などを順に探す。
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

IMG = Path(__file__).resolve().parent.parent.parent / "docs" / "img"
FACTS = json.loads((IMG / "implementation_facts.json").read_text(encoding="utf-8"))
ENV = {s["env"]: s["default"] for s in FACTS["settings"]}

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#efefef"
CRITICAL, PALE = "#dc3c3d", "#cce3fd"
for _name in ["Yu Gothic", "Meiryo", "BIZ UDGothic", "Noto Sans CJK JP", "IPAexGothic"]:
    if any(f.name == _name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = _name
        break
plt.rcParams.update({
    "axes.unicode_minus": False, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": AXIS,
    "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK, "font.size": 10,
})


def save(fig, name: str, en: bool) -> None:
    out = f"{name}{'_en' if en else ''}.png"
    fig.savefig(IMG / out, dpi=130, facecolor="white", bbox_inches="tight", pad_inches=0.2)
    plt.close(fig)
    print("saved", out)


# ---- 1. 防御層 ----
def box(ax, x, y, w, h, title, sub="", *, face="#ffffff", edge=AXIS):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.08", fc=face, ec=edge, lw=1.2))
    if sub:
        ax.text(x + 0.15, y + h * 0.68, title, va="center", fontsize=10, weight="bold")
        ax.text(x + 0.15, y + h * 0.29, sub, va="center", fontsize=8.3, color=INK2)
    else:
        ax.text(x + 0.15, y + h / 2, title, va="center", fontsize=10, weight="bold")


def arrow(ax, x, y0, y1):
    ax.annotate("", (x, y1), (x, y0), arrowprops={"arrowstyle": "-|>", "color": INK2, "lw": 1.2})


def fig_layers(en: bool) -> None:
    t = (lambda ja, e: e) if en else (lambda ja, e: ja)
    order = FACTS["layers"]["middleware_outer_to_inner"]
    assert order == ["SecurityHeadersMiddleware", "TrustedHostMiddleware", "CORSMiddleware", "BodyLimitMiddleware"]
    chat = next(r for r in FACTS["layers"]["routes"] if r["path"].endswith("/chat"))
    assert chat["depends"] == ["enforce_rate_limit", "enforce_access_code", "get_services"]
    rate, wrong = ENV["RATE_LIMIT_PER_MINUTE"], ENV["ACCESS_CODE_FAILURES_PER_MINUTE"]
    common = [
        (t("1 応答ヘッダー付与", "1 Response headers"), t("SecurityHeadersMiddleware / 下の層が断った応答にも付く", "SecurityHeadersMiddleware / also on refusals below"), "", "mw"),
        (t("2 Host 検証", "2 Host check"), "TrustedHostMiddleware / ALLOWED_HOSTS", "400", "mw"),
        (t("3 CORS", "3 CORS"), t("CORSMiddleware / ALLOWED_ORIGINS(断るのはブラウザ)", "CORSMiddleware / ALLOWED_ORIGINS (browser enforces)"), "", "mw"),
        (t("4 本文の大きさ", "4 Body size"), t("BodyLimitMiddleware / JSON 512KB・資料 5MB+64KB", "BodyLimitMiddleware / JSON 512KB, upload 5MB+64KB"), "413", "mw"),
        (t("5 レート制限", "5 Rate limit"), t(f"RateLimitFirstRoute / 接続元ごと {rate} 回/分(本文を読む前)", f"RateLimitFirstRoute / {rate} per min per client, before body"), "429", "dep"),
        (t("6 本文の読み取り", "6 Body parsing"), t("FastAPI(壊れた JSON はここで終わる)", "FastAPI (malformed JSON stops here)"), "400/422", "mw"),
        (t("7 アクセスコード", "7 Access code"), t(f"enforce_access_code / 間違い {wrong} 回/分で締め出し", f"enforce_access_code / lockout at {wrong} wrong per min"), "401/429", "dep"),
        (t("8 モードと入力の検証", "8 Mode and input checks"), t("get_services・pydantic の型・長さ", "get_services, pydantic types and lengths"), "400/422", "dep"),
    ]
    fig, ax = plt.subplots(figsize=(13.9, 9.6))
    ax.set_xlim(0, 13.9); ax.set_ylim(0, 10.2); ax.axis("off")
    ax.text(0.2, 9.95, t("リクエストが通る層(上から順)", "Layers a request passes, top to bottom"), fontsize=14, weight="bold", va="center")
    ax.text(0.2, 9.6, t("左: すべての高コスト API に共通。右: その先は用途ごとに順番が違う。赤字は、そこで断るときの HTTP の番号",
                        "Left: shared by every high-cost API. Right: after that the order differs per route. Red: HTTP status when refused there"), fontsize=9, color=INK2, va="center")
    h, gap, top = 0.82, 0.29, 9.2
    for i, (title, sub, code, kind) in enumerate(common):
        y = top - h - i * (h + gap)
        box(ax, 0.2, y, 4.9, h, title, sub, face=PALE if kind == "dep" else "#ffffff")
        if code:
            ax.text(5.2, y + h / 2, code, color=CRITICAL, fontsize=9.5, va="center")
        if i:
            arrow(ax, 2.6, y + h + gap, y + h + 0.02)
    ax.text(0.2, 0.05, t("白 = ミドルウェアと FastAPI / 水色 = ルートごとの守り(レート制限と Depends)", "White = middleware and FastAPI / blue = per-route guards (rate limit and Depends)"), fontsize=8.5, color=INK2)

    lessons = ENV["MAX_LESSONS_PER_DAY"]
    videos, chats, speech = ENV["MAX_VIDEOS_PER_DAY"], ENV["MAX_CHATS_PER_DAY"], ENV["MAX_SPEECH_PER_DAY"]
    lanes = [
        (t("質問 POST …/chat", "Question POST …/chat"), [
            (t("授業がある・台本ができている", "Lesson and script exist"), "404/409", ""),
            (t(f"会話の予算 {chats} 回/日", f"Chat budget {chats}/day"), "429", t("本物のモードのみ", "real mode only")),
            (t("会話ごとのロック", "Per-conversation lock"), "", t("制限時間に待ち時間も含む", "waiting counts toward timeout")),
            (t("Gemini(chat_teacher)", "Gemini (chat_teacher)"), "502", ""),
        ]),
        (t("声 POST /speech", "Voice POST /speech"), [
            (t("同じ文の合成に相乗り", "Join identical request"), "", ""),
            (t("保管済みなら、すぐ返す", "Return cached audio"), "", t("予算は減らない", "no budget used")),
            (t("同時 3 本まで", "Up to 3 at once"), "", ""),
            (t(f"音声の予算 {speech} 回/日", f"Speech budget {speech}/day"), "429", ""),
            (t("Gemini 音声合成", "Gemini TTS"), "502", ""),
        ]),
        (t("授業 POST /lessons", "Lesson POST /lessons"), [
            (t(f"授業の予算 {lessons} 件/日", f"Lesson budget {lessons}/day"), "429", t("通れば 202 を返し裏で続ける", "else 202, continue behind")),
            (t("危険な語句の簡易検査", "Unsafe-phrase filter"), t("拒否", "refused"), ""),
            (t("台本: 単元ロック→保管庫", "Script: unit lock → library"), "", t("ロックは本物のモードのみ", "lock: real mode only")),
            (t("Gemini(調査→執筆)", "Gemini (research→write)"), "", t("保管済みなら予算は減らない", "no budget if stored")),
            (t("映像: 単元ロック→保管物", "Video: unit lock → stored"), "", t("あれば予算は減らない", "no budget if stored")),
            (t(f"映像の予算 {videos} 本/日", f"Video budget {videos}/day"), t("映像なし", "no video"), t("本物のモードのみ", "real mode only")),
            (t("同時 2 本 → Omni", "2 at once → Omni"), t("映像なし", "no video"), ""),
        ]),
    ]
    lw = 2.45
    for j, (name, steps) in enumerate(lanes):
        x = 6.15 + j * (lw + 0.08)
        ax.text(x, top + 0.05, name, fontsize=9.6, weight="bold")
        for i, (title, code, note) in enumerate(steps):
            y = top - 0.95 - i * (h + gap)
            lock = "ロック" in title or "lock" in title
            budget = ("予算" in title or "budget" in title)
            ax.add_patch(FancyBboxPatch((x, y), lw - 0.12, h, boxstyle="round,pad=0,rounding_size=0.08",
                                        fc="#fdf0d5" if budget else "#ffffff", ec=AXIS, lw=1.8 if lock else 1.0, ls="--" if lock else "-"))
            ax.text(x + 0.09, y + h * 0.72, title, fontsize=8.2, va="center")
            if note:
                ax.text(x + 0.09, y + h * 0.42, note, fontsize=7.3, va="center", color=INK2)
            if code:
                ax.text(x + 0.09, y + h * 0.16, code, fontsize=8, va="center", color=CRITICAL)
            if i:
                arrow(ax, x + lw / 2, y + h + gap, y + h + 0.02)
    ax.text(6.15, 0.42, t("黄 = 1 日の予算(プロセス内。再起動で 0 に戻る) / 破線 = ロック", "Yellow = daily budget (in-process, resets on restart) / dashed = lock"), fontsize=8.5, color=INK2)
    ax.text(6.15, 0.12, t("外部 API から先は、実際には動かしていない(偽物でのテストのみ)", "External APIs beyond this point were never actually called (fakes only)"), fontsize=8.5, color=INK2)
    save(fig, "impl_defense_layers", en)


# ---- 2. 上限と設定の既定値 ----
def fig_limits(en: bool) -> None:
    t = (lambda ja, e: e) if en else (lambda ja, e: ja)
    panels = [
        (t("1 日の予算(回/日)", "Daily budgets (per day)"), ["MAX_LESSONS_PER_DAY", "MAX_AVATAR_SESSIONS_PER_DAY", "MAX_VIDEOS_PER_DAY", "MAX_CHATS_PER_DAY", "MAX_SPEECH_PER_DAY"], ORANGE),
        (t("1 分の上限(回/分・接続元ごと)", "Per-minute limits (per client)"), ["RATE_LIMIT_PER_MINUTE", "ACCESS_CODE_FAILURES_PER_MINUTE"], BLUE),
        (t("メモリに置く数(件・往復)", "Kept in memory (count)"), ["MAX_STORED_LESSONS", "MAX_RESTORED_LESSONS", "MAX_CHAT_TURNS", "RETRIEVAL_TOP_K"], BLUE),
        (t("時間の上限(秒)", "Time limits (seconds)"),
         ["VIDEO_TIMEOUT_SECONDS", "LOCAL_LLM_TIMEOUT_SECONDS", "HEYGEN_MAX_SESSION_SECONDS", "AGENT_TIMEOUT_SECONDS", "TTS_TIMEOUT_SECONDS"], BLUE),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(13, 6.6), gridspec_kw={"hspace": 0.45, "wspace": 0.72})
    for ax, (title, keys, color) in zip(axes.flat, panels):
        vals = [ENV[k] for k in keys]
        ax.barh(range(len(keys)), vals, height=0.5, color=color)
        for i, v in enumerate(vals):
            ax.text(v + max(vals) * 0.015, i, f"{v:g}", va="center", fontsize=10)
        ax.set_yticks(range(len(keys)), keys, fontsize=8.5)
        ax.invert_yaxis(); ax.set_xlim(0, max(vals) * 1.15); ax.set_ylim(len(keys) - 0.4, -0.6)
        ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)
        ax.set_title(title, fontsize=11, loc="left", weight="bold")
    fig.suptitle(t("上限の既定値(環境変数で変えられる)", "Default limits (changeable by environment variable)"), x=0.01, y=1.0, ha="left", fontsize=14, weight="bold")
    fig.text(0.01, 0.0, t("枠ごとに単位が違うので、長さは枠の中だけで比べる。1 日の予算は回数だけを数え、金額は数えない。",
                          "Units differ per panel, so compare lengths only within a panel. Daily budgets count calls, not money."), fontsize=9, color=INK2)
    save(fig, "impl_limits", en)


# ---- 3. レート制限とポーリング ----
def fig_polling(en: bool) -> None:
    t = (lambda ja, e: e) if en else (lambda ja, e: ja)
    p, default = FACTS["polling"], ENV["RATE_LIMIT_PER_MINUTE"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.9), gridspec_kw={"wspace": 0.25, "width_ratios": [1.05, 1]})
    ax = axes[0]
    for i, row in enumerate(p["by_clients"]):
        for j, v in enumerate(row):
            ax.add_patch(plt.Rectangle((j + 0.03, i + 0.04), 0.94, 0.92, fc=GRAY if v is None else ("#84b9f3" if v > 30 else "#1757ac")))
            ax.text(j + 0.5, i + 0.5, t("続く", "OK") if v is None else t(f"{v:.0f} 秒", f"{v:.0f} s"), ha="center", va="center",
                    fontsize=10.5, color=INK if v is None or v > 30 else "white")
    ax.set_xlim(0, len(p["clients"])); ax.set_ylim(len(p["limits"]), 0)
    ax.set_xticks([k + 0.5 for k in range(len(p["clients"]))], p["clients"]); ax.set_yticks([k + 0.5 for k in range(len(p["limits"]))], p["limits"])
    ax.tick_params(length=0); [s.set_visible(False) for s in ax.spines.values()]
    ax.set_xlabel(t("同じ接続元に見える、準備を待っている人数", "Students waiting who look like one client"))
    ax.set_ylabel(t(f"RATE_LIMIT_PER_MINUTE(既定 {default})", f"RATE_LIMIT_PER_MINUTE (default {default})"))
    ax.set_title(t("画面が授業の準備をあきらめるまでの時間", "Time until a page gives up waiting for the lesson"), fontsize=11, loc="left", weight="bold")
    ax = axes[1]
    ys = p["by_burst"][str(default)]
    for b, v in zip(p["bursts"], ys):
        if v is None:
            ax.text(b, 1.2, t("続く", "OK"), ha="center", fontsize=8.5, color=INK2)
        else:
            ax.bar(b, v, width=3.4, color=BLUE); ax.text(b, v + 1, f"{v:.0f}", ha="center", fontsize=9)
    ax.set_xticks(p["bursts"]); ax.set_xlim(-3, p["bursts"][-1] + 3); ax.set_ylim(0, 72)
    ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)
    ax.set_xlabel(t("待ち始めた時点で、すでに数えられている他のリクエスト数", "Other requests already counted when waiting starts"))
    ax.set_ylabel(t("あきらめるまでの秒数", "Seconds until giving up"))
    ax.set_title(t(f"{p['burst_clients']} 人・既定の上限 {default} のとき", f"{p['burst_clients']} students, default limit {default}"), fontsize=11, loc="left", weight="bold")
    fig.suptitle(t("計算(シミュレーション): レート制限 × 2 秒ごとの確認", "Simulated: rate limit × polling every 2 seconds"), x=0.07, y=1.05, ha="left", fontsize=14, weight="bold")
    fig.text(0.07, -0.08, t("本物の RateLimiter を偽の時計で 300 秒動かした。1 往復 0.05 秒と仮定。5 回続けて断られると画面があきらめる。授業がそれより早くできれば問題は出ない。",
                            "The real RateLimiter on a fake clock for 300 s, assuming 0.05 s per round trip. A page gives up after 5 refusals in a row. No problem if the lesson is ready sooner."), fontsize=9, color=INK2)
    save(fig, "impl_rate_limit_polling", en)


# ---- 4. テスト ----
AREAS = {
    "backend": [
        ("授業の API と動作モード", "Lesson API and modes", ["test_api", "test_environments", "test_runtime_mode"]),
        ("資料・目的・間違いノート", "Uploads, purpose, notebook", ["test_scenario", "test_minutes", "test_purpose", "test_notebook"]),
        ("費用の上限と保存の失敗", "Cost limits and save failures", ["test_cost_limits"]),
        ("レビュー指摘の回帰", "Review-finding regressions", ["test_hardening"]),
        ("映像・声・HeyGen・ADK の配線", "Video, voice, HeyGen, ADK wiring", ["test_services", "test_agents"]),
        ("MCP 連携", "MCP connectors", ["test_mcp"]),
        ("教材 DB と検索", "Curriculum DB and retrieval", ["test_curriculum", "test_retrieval_selfcheck"]),
        ("授業データの検証", "Lesson-data validation", ["test_rules"]),
        ("安全の設計ルール", "Security rules", ["test_security"]),
    ],
    "frontend": [
        ("保存と学習の記録", "Saved data and records", ["notebook.test.ts", "savedLessons.test.ts", "testHistory.test.ts", "quizState.test.ts"]),
        ("授業の進行", "Lesson flow", ["lessonFlow.test.ts", "lessonSession.test.ts", "hooks.test.tsx"]),
        ("API との通信", "API calls", ["api.test.ts", "adminApi.test.ts", "speechApi.test.ts"]),
        ("設定・環境・資料ファイル", "Settings, environment, files", ["settings.test.ts", "environment.test.ts", "curriculum.test.ts", "scenarioFile.test.ts"]),
        ("画面の部品", "Screens", ["App.test.tsx", "components.test.tsx"]),
        ("声の入出力", "Voice in and out", ["speech.test.ts", "speechInput.test.ts"]),
    ],
}


def fig_tests(en: bool) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"wspace": 0.6})
    for ax, (side, color) in zip(axes, [("backend", BLUE), ("frontend", ORANGE)]):
        data = FACTS["tests"][side]
        used = [f for _, _, files in AREAS[side] for f in files]
        assert sorted(used) == sorted(data["files"]), "テストのファイルが増減した。AREAS を直す"
        rows = [((e if en else ja), sum(data["files"][f] for f in files)) for ja, e, files in AREAS[side]]
        rows.sort(key=lambda r: -r[1])
        ax.barh(range(len(rows)), [n for _, n in rows], height=0.55, color=color)
        for i, (_, n) in enumerate(rows):
            ax.text(n + 0.6, i, str(n), va="center")
        ax.set_yticks(range(len(rows)), [n for n, _ in rows]); ax.invert_yaxis(); ax.set_xlim(0, 58)
        ax.grid(axis="x", color=GRID, lw=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)
        total = f"{data['passed']} / {data['total']} passed, {len(data['files'])} files" if en else f"{data['total']} 件中 {data['passed']} 件が成功・{len(data['files'])} ファイル"
        ax.set_title(f"{side}: {total}", fontsize=11, loc="left", weight="bold")
    fig.text(0.0, -0.02, "Counted by actually running the tests. Real Gemini, Omni and HeyGen are not covered (fakes and mocks only)." if en
             else "実際に走らせて数えた件数。本物の Gemini・Omni・HeyGen は含まない(偽物とモックだけ)。", fontsize=9, color=INK2)
    save(fig, "impl_tests", en)


# ---- 5. 状態遷移の表 ----
def fig_flow(en: bool) -> None:
    flow = FACTS["flow"]
    phases = ["idle", "planning", "intro", "waiting_video", "watching", "explaining", "qa", "quiz", "finished", "refused", "failed"]
    label = {"snapshot:planning": "設計中", "snapshot:script": "台本あり", "snapshot:video_ready": "映像あり", "snapshot:no_video": "映像なし",
             "snapshot:refused": "扱えない", "snapshot:failed": "失敗", "speechEnded:intro": "導入", "speechEnded:explanation": "解説", "speechEnded:other": "その他"}
    events = flow["events"]
    fig, ax = plt.subplots(figsize=(15.5, 8.2))
    for i, ph in enumerate(phases):
        for j, ev in enumerate(events):
            to = flow["table"][ph].get(ev)
            moved = to and to != [ph]
            fc = "#ffffff" if to is None else (PALE if moved else GRAY)
            ax.add_patch(plt.Rectangle((j + 0.03, i + 0.05), 0.94, 0.9, fc=fc, ec=GRID if to is None else "none"))
            if moved:
                ax.text(j + 0.5, i + 0.5, "\n".join(to), ha="center", va="center", fontsize=7.6)
    ax.set_xlim(0, len(events)); ax.set_ylim(len(phases), 0)
    names = [e.replace(":", "\n") if en else e.split(":")[0] + ("\n" + label[e] if e in label else "") for e in events]
    ax.set_xticks([k + 0.5 for k in range(len(events))], names, fontsize=7.8); ax.xaxis.tick_top()
    ax.set_yticks([k + 0.5 for k in range(len(phases))], phases, fontsize=9.5)
    ax.tick_params(length=0); [s.set_visible(False) for s in ax.spines.values()]
    ax.set_title("Where each phase goes on each event (rows: current phase, columns: event)" if en
                 else "いまの段階(行)で、出来事(列)が起きたときの行き先", fontsize=13, loc="left", weight="bold", pad=14)
    fig.text(0.125, 0.06, "Observed by running step() in lessonFlow.ts. Blue = moves, gray = ignored, white = cannot arrive (polling stopped or the server never goes back)." if en
             else "lessonFlow.ts の step() を実際に動かした結果。水色 = 移る / 灰 = 何も起きない / 白 = 届かない(ポーリングが止まっている、またはサーバーが後戻りしない)", fontsize=9, color=INK2)
    save(fig, "impl_flow_table", en)


if __name__ == "__main__":
    for lang_en in (False, True):
        for draw in (fig_layers, fig_limits, fig_polling, fig_tests, fig_flow):
            draw(lang_en)
