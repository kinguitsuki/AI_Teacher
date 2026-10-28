"""docs/security-baseline.md の設計ルールを、テストで固定する。"""

from fastapi.testclient import TestClient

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
        body = {"topic": "光合成"}
        assert c.post("/api/lessons", json=body).status_code == 401
        assert c.post("/api/lessons", json=body, headers={"X-Demo-Code": "wrong"}).status_code == 401
        assert c.post("/api/avatar/session").status_code == 401
        assert c.post("/api/lessons", json=body, headers={"X-Demo-Code": "s3cret"}).status_code == 202
        assert c.get("/api/health").status_code == 200  # 読み取りだけの軽いエンドポイントは対象外


def test_rate_limit_returns_429():
    with TestClient(create_app(make_settings(rate_limit_per_minute=3))) as c:
        statuses = [c.post("/api/lessons", json={"topic": "光合成"}).status_code for _ in range(5)]
    assert statuses == [202, 202, 202, 429, 429]


def test_topic_validation(client):
    assert client.post("/api/lessons", json={"topic": "a"}).status_code == 422
    assert client.post("/api/lessons", json={"topic": "あ" * 201}).status_code == 422
    assert client.post("/api/lessons", json={"topic": "光合成", "grade": "大学生"}).status_code == 422
    assert client.post("/api/lessons", json={}).status_code == 422
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": "あ" * 301}).status_code == 422


def test_control_characters_and_newlines_are_normalized(client):
    created = client.post("/api/lessons", json={"topic": "光合成\x00\n\n\nを教えて"})
    assert created.status_code == 202
    body = wait_for_lesson(client, created.json()["id"])
    assert body["topic"] == "光合成 を教えて"


def test_planner_errors_are_not_leaked_to_the_client():
    class Boom:
        async def plan(self, **_):
            raise RuntimeError("secret-api-key-123 leaked in upstream error")

    with TestClient(create_app(make_settings(), planner=Boom())) as c:
        lesson_id = c.post("/api/lessons", json={"topic": "光合成"}).json()["id"]
        body = wait_for_lesson(c, lesson_id)

    assert body["status"] == "failed"
    assert "secret-api-key-123" not in str(body)
