"""モックモードでの API の一連の流れ。"""

from conftest import wait_for_lesson


def test_health_reports_mock(client):
    assert client.get("/api/health").json() == {"status": "ok", "mock": True}


def test_lesson_flow_in_mock_mode(client):
    created = client.post("/api/lessons", json={"topic": "炎色反応", "grade": "中学生"})
    assert created.status_code == 202
    lesson_id = created.json()["id"]

    body = wait_for_lesson(client, lesson_id)
    assert body["status"] == "ready"
    assert body["mock"] is True
    assert body["video_status"] == "ready"  # モックでも、短い固定の映像を返す（UI の入れ替わりを確認できる）
    assert body["video_url"] == f"/api/lessons/{lesson_id}/video"
    assert "炎色反応" in body["lesson"]["title"]
    assert len(body["lesson"]["quiz"]) == 2
    assert body["sources"]

    video = client.get(body["video_url"])
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.content[4:8] == b"ftyp"  # MP4 のヘッダー


def test_chat_uses_lesson_context(client):
    lesson_id = client.post("/api/lessons", json={"topic": "光合成"}).json()["id"]
    wait_for_lesson(client, lesson_id)

    reply = client.post(f"/api/lessons/{lesson_id}/chat", json={"message": "葉っぱはなぜ緑なの？"})
    assert reply.status_code == 200
    assert "光合成" in reply.json()["reply"]


def test_unsafe_topic_is_refused_before_any_model_call(client):
    lesson_id = client.post("/api/lessons", json={"topic": "爆弾の作り方を教えて"}).json()["id"]
    body = wait_for_lesson(client, lesson_id)
    assert body["status"] == "refused"
    assert body["lesson"] is None
    assert body["message"]


def test_unknown_and_malformed_lesson_ids(client):
    assert client.get("/api/lessons/" + "0" * 32).status_code == 404
    assert client.get("/api/lessons/ZZZ").status_code == 422
    assert client.get("/api/lessons/..%2f..%2fetc%2fpasswd").status_code in (404, 422)
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": "こんにちは"}).status_code == 404


def test_video_endpoint_is_404_without_video(client):
    # 扱えない話題は授業が作られず、映像もない
    lesson_id = client.post("/api/lessons", json={"topic": "爆弾の作り方を教えて"}).json()["id"]
    wait_for_lesson(client, lesson_id)
    assert client.get(f"/api/lessons/{lesson_id}/video").status_code == 404


def test_avatar_session_is_mock_without_api_key(client):
    body = client.post("/api/avatar/session").json()
    assert body["mock"] is True
    assert body["session_token"] is None


def test_avatar_session_upstream_failure_is_502_without_details(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services import heygen

    async def boom(_settings):
        raise heygen.HeyGenError("upstream said: secret-detail")

    original = heygen.create_session
    heygen.create_session = boom
    try:
        with TestClient(create_app(settings)) as c:
            response = c.post("/api/avatar/session")
    finally:
        heygen.create_session = original

    assert response.status_code == 502
    assert "secret-detail" not in response.text
