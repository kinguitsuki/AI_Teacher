"""docs/security-baseline.md の設計ルールを、テストで固定する。"""

from fastapi.testclient import TestClient

from app import security
from app.config import Settings
from app.main import create_app
from conftest import make_settings, wait_for_lesson


def test_unexpected_host_header_is_rejected():
    """BadHost（Starlette CVE-2026-48710）対策: 許可していない Host は 400。"""
    with TestClient(create_app(make_settings())) as c:
        assert c.get("/api/health", headers={"host": "evil.example"}).status_code == 400
        assert c.get("/api/health").status_code == 200


def test_cors_allows_only_configured_origin(client):
    ok = client.options(
        "/api/lessons",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-credentials" not in ok.headers

    bad = client.options(
        "/api/lessons",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_security_headers_are_set(client):
    headers = client.get("/api/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"


def test_api_docs_are_disabled_by_default(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_access_code_protects_expensive_endpoints():
    settings = make_settings(demo_access_code="s3cret")
    with TestClient(create_app(settings)) as c:
        body = {"unit_id": "sci-photosynthesis"}
        assert c.post("/api/lessons", json=body).status_code == 401
        assert c.post("/api/lessons", json=body, headers={"X-Demo-Code": "wrong"}).status_code == 401
        assert c.post("/api/avatar/session").status_code == 401
        assert c.post("/api/lessons", json=body, headers={"X-Demo-Code": "s3cret"}).status_code == 202
        assert c.get("/api/health").status_code == 200  # 読み取りだけの軽いエンドポイントは対象外


def test_rate_limit_returns_429():
    with TestClient(create_app(make_settings(rate_limit_per_minute=3))) as c:
        statuses = [c.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}).status_code for _ in range(5)]
    assert statuses == [202, 202, 202, 429, 429]


DEFAULT_RATE_LIMIT = Settings.model_fields["rate_limit_per_minute"].default


def test_default_rate_limit_lets_two_students_poll_from_one_address(monkeypatch):
    """同じ接続元の 2 人が 2 秒ごとに確認し、ほかのリクエストが 1 分に 24 件あっても、既定値では断られない。"""
    now = [0.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    limiter = security.RateLimiter(DEFAULT_RATE_LIMIT)
    for tick in range(150):  # 5 分
        now[0] = tick * 2.0
        limiter.check("same")
        limiter.check("same")
        if tick % 5 < 4:
            limiter.check("same")


def test_default_rate_limit_keeps_the_brute_force_limit():
    """レート制限の既定値を上げても、アクセスコードの間違いは 1 分に 10 回まで。"""
    with TestClient(create_app(make_settings(demo_access_code="s3cret", rate_limit_per_minute=DEFAULT_RATE_LIMIT))) as c:
        codes = [c.post("/api/avatar/session", headers={"X-Demo-Code": f"guess{i}"}).status_code for i in range(12)]
    assert codes == [401] * 10 + [429, 429]


def test_unit_id_validation(client):
    """単元 ID は決まった形（小文字・数字・ハイフン）だけ。SQL や自由な文章は、検索に届く前に弾く。"""
    for bad in ["", "A", "x" * 61, "sci photosynthesis", "x'; DROP TABLE units;--", "../etc/passwd", "光合成"]:
        assert client.post("/api/lessons", json={"unit_id": bad}).status_code == 422, bad
    assert client.post("/api/lessons", json={}).status_code == 422
    assert client.post("/api/lessons", json={"topic": "光合成"}).status_code == 422  # 自由入力の題材は受け付けない
    assert client.get("/api/curriculum").status_code == 200  # DB が壊れていないこと
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": "あ" * 501}).status_code == 422


def test_chat_message_is_normalized(client):
    lesson_id = client.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}).json()["id"]
    wait_for_lesson(client, lesson_id)
    reply = client.post(f"/api/lessons/{lesson_id}/chat", json={"message": "葉は\x00\n\n\nなぜ緑？"})
    assert reply.status_code == 200
    assert "葉は なぜ緑?" in reply.json()["reply"]  # 制御文字は除かれ、改行は空白 1 つになり、全角記号は NFKC で正規化される


def test_planner_errors_are_not_leaked_to_the_client():
    class Boom:
        async def plan(self, **_):
            raise RuntimeError("secret-api-key-123 leaked in upstream error")

    with TestClient(create_app(make_settings(), planner=Boom())) as c:
        lesson_id = c.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}).json()["id"]
        body = wait_for_lesson(c, lesson_id)

    assert body["status"] == "failed"
    assert "secret-api-key-123" not in str(body)
