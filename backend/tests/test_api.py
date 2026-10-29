"""モックモードでの API の一連の流れ。"""

from conftest import wait_for_lesson


def test_health_reports_mock(client):
    assert client.get("/api/health").json() == {"status": "ok", "mock": True}


def test_curriculum_lists_five_subjects_with_units(client):
    body = client.get("/api/curriculum").json()
    assert [s["subject"] for s in body["subjects"]] == ["国語", "数学", "理科", "社会", "英語"]
    for subject in body["subjects"]:
        assert subject["units"], subject["subject"]
        for unit in subject["units"]:
            assert unit["grade"] in ("小学生", "中学生", "高校生")
            assert unit["title"] and unit["summary"]
    science = next(s for s in body["subjects"] if s["subject"] == "理科")
    assert "炎色反応" in [u["title"] for u in science["units"]]


def test_lesson_flow_in_mock_mode(client):
    created = client.post("/api/lessons", json={"unit_id": "sci-flame-reaction"})
    assert created.status_code == 202
    lesson_id = created.json()["id"]

    body = wait_for_lesson(client, lesson_id)
    assert body["status"] == "ready"
    assert body["mock"] is True
    assert (body["subject"], body["grade"], body["topic"]) == ("理科", "中学生", "炎色反応")
    assert body["video_status"] == "ready"  # モックでも、短い固定の映像を返す（UI の入れ替わりを確認できる）
    assert body["video_url"] == f"/api/lessons/{lesson_id}/video"
    assert "炎色反応" in body["lesson"]["title"]
    assert len(body["lesson"]["quiz"]) == 2
    assert body["sources"]

    video = client.get(body["video_url"])
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.content[4:8] == b"ftyp"  # MP4 のヘッダー


def test_lesson_is_built_from_retrieved_materials(client):
    """RAG: 教材 DB から検索した内容が、授業の解説に反映され、参照元として返る。"""
    body = wait_for_lesson(client, client.post("/api/lessons", json={"unit_id": "math-pythagoras"}).json()["id"])
    assert body["references"][0] == "三平方の定理"  # 選んだ単元の教材が最優先
    assert "教材によると" in body["lesson"]["explanation"]
    assert "斜辺" in body["lesson"]["explanation"] or "三平方" in body["lesson"]["explanation"]


def test_media_is_decided_per_unit_by_the_database(client):
    """動画にするか資料で進めるかは、単元ごとに DB が決める（理科・社会は映像、国語・数学・英語は資料）。"""
    subjects = client.get("/api/curriculum").json()["subjects"]
    media = {s["subject"]: {u["media"] for u in s["units"]} for s in subjects}
    assert media == {"国語": {"slides"}, "数学": {"slides"}, "理科": {"video"}, "社会": {"video"}, "英語": {"slides"}}


def test_slides_lesson_has_no_video_and_uses_resource_images(client):
    lesson_id = client.post("/api/lessons", json={"unit_id": "math-pythagoras"}).json()["id"]
    body = wait_for_lesson(client, lesson_id)

    assert body["status"] == "ready" and body["media"] == "slides"
    assert body["video_status"] == "skipped" and body["video_url"] is None  # 動画は作らない
    assert client.get(f"/api/lessons/{lesson_id}/video").status_code == 404

    slides = body["lesson"]["slides"]
    assert 1 <= len(slides) <= 6
    assert all(s["title"] and s["narration"] for s in slides)
    images = [s["image_url"] for s in slides if s["image_url"]]
    assert images == ["/api/images/pythagoras-triangle.svg"]  # 教材 DB にある資料の画像が、該当のスライドに付く

    image = client.get(images[0])
    assert image.status_code == 200 and image.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in image.headers["content-security-policy"]


def test_video_lesson_has_no_slides(client):
    body = wait_for_lesson(client, client.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
    assert body["media"] == "video" and body["lesson"]["slides"] == []
    assert body["video_status"] == "ready"


def test_image_endpoint_rejects_unsafe_names(client):
    for bad in ["../curriculum.json", "..%2fcurriculum.json", "a.png", "A.svg", "x.svg%00.png", "pythagoras-triangle.SVG"]:
        assert client.get(f"/api/images/{bad}").status_code in (404, 422), bad
    assert client.get("/api/images/no-such-image.svg").status_code == 404


def test_chat_uses_lesson_context(client):
    lesson_id = client.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}).json()["id"]
    wait_for_lesson(client, lesson_id)

    reply = client.post(f"/api/lessons/{lesson_id}/chat", json={"message": "葉っぱはなぜ緑なの？"})
    assert reply.status_code == 200
    assert "光合成" in reply.json()["reply"]


def test_unknown_unit_is_404(client):
    assert client.post("/api/lessons", json={"unit_id": "no-such-unit"}).status_code == 404


def test_unknown_and_malformed_lesson_ids(client):
    assert client.get("/api/lessons/" + "0" * 32).status_code == 404
    assert client.get("/api/lessons/ZZZ").status_code == 422
    assert client.get("/api/lessons/..%2f..%2fetc%2fpasswd").status_code in (404, 422)
    assert client.post("/api/lessons/" + "0" * 32 + "/chat", json={"message": "こんにちは"}).status_code == 404


def test_video_endpoint_is_404_for_unknown_lesson(client):
    assert client.get("/api/lessons/" + "0" * 32 + "/video").status_code == 404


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
