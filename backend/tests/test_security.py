"""docs/security-baseline.md の設計ルールを、テストで固定する。"""

import pytest
from fastapi.testclient import TestClient

from app import security
from app.config import Settings
from app.main import MAX_JSON_BYTES, create_app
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


def assert_security_headers(response):
    for name, value in {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer", "cache-control": "no-store"}.items():
        assert response.headers.get_list(name) == [value], (response.status_code, name)  # 二重にも付かない


def test_security_headers_are_set_on_every_error(monkeypatch):
    """ルートに届く前に断る応答（400・413）と、想定外の例外（500）にも付く。"""
    settings = make_settings(demo_access_code="s3cret", rate_limit_per_minute=5)
    as_json = {"Content-Type": "application/json"}
    big = b"x" * (MAX_JSON_BYTES + 1)
    preflight = {"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"}
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        responses = [
            (400, c.get("/api/health", headers={"host": "evil.example"})),
            (400, c.options("/api/lessons", headers=preflight)),
            (413, c.post("/api/lessons", content=big, headers=as_json)),  # 宣言された大きさ
            (413, c.post("/api/lessons", content=iter([big]), headers=as_json)),  # 受け取った大きさ
            (404, c.get("/api/no-such-path")),
            (405, c.delete("/api/health")),
            (422, c.post("/api/lessons", content=b"{", headers=as_json)),
            (401, c.post("/api/lessons", json={"unit_id": "sci-photosynthesis"})),
        ]

        def boom(*_):
            raise RuntimeError("secret detail")

        monkeypatch.setattr(c.app.state.services.curriculum, "units", boom)
        responses.append((500, c.get("/api/curriculum")))
        c.app.state.limiter = security.RateLimiter(0)
        c.app.state.limiter.record("testclient")
        responses.append((429, c.get("/api/curriculum")))
    assert [r.status_code for _, r in responses] == [expected for expected, _ in responses]
    for _, response in responses:
        assert_security_headers(response)
    assert "secret detail" not in responses[-2][1].text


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


@pytest.mark.parametrize(
    ("path", "content_type", "body", "expected"),
    [
        ("/api/lessons", "application/json", b"{", 422),
        ("/api/lessons", "application/json", b'"\xff"', 400),  # UTF-8 として読めない
        ("/api/saved-lessons", "application/json", b"{", 422),  # アクセスコードの無いルート
        ("/api/original-lessons", "multipart/form-data", b"x", 400),  # 境界の指定が無い
        ("/api/admin/units/sci-photosynthesis/generate", "application/json", b"{", 422),
    ],
)
def test_unreadable_bodies_count_toward_the_rate_limit(path, content_type, body, expected):
    """本文が壊れていて、ルートの Depends に届かずに終わるリクエストも、レート制限に数える。"""
    with TestClient(create_app(make_settings(rate_limit_per_minute=2, admin_token="adm"))) as c:
        statuses = [c.post(path, content=body, headers={"Content-Type": content_type}).status_code for _ in range(3)]
        assert statuses == [expected, expected, 429]
        assert c.get("/api/curriculum").status_code == 429  # 正しいリクエストと同じ枠


def test_each_request_is_counted_once():
    """本文を読む前と Depends の両方で呼ばれても、1 回だけ数える。"""
    with TestClient(create_app(make_settings(rate_limit_per_minute=100, admin_token="adm"))) as c:
        hits = c.app.state.limiter._hits
        as_admin = {"Authorization": "Bearer adm"}
        calls = [
            lambda: c.get("/api/curriculum"),
            lambda: c.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}),
            lambda: c.post("/api/lessons", json={"unit_id": "!!"}),
            lambda: c.get("/api/admin/units", headers=as_admin),
        ]
        for count, call in enumerate(calls, start=1):
            call()
            assert len(hits["testclient"]) == count
        c.get("/api/health")  # レート制限の無いルートは数えない
        assert len(hits["testclient"]) == len(calls)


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
