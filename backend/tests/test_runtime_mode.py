from fastapi.testclient import TestClient
from app.main import create_app
from conftest import make_settings, wait_for_lesson


def test_demo_never_calls_heygen_with_configured_key(monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("HeyGen must not be called in demo mode")
    monkeypatch.setattr("app.routes.heygen.create_session", forbidden)
    with TestClient(create_app(make_settings(heygen_api_key="test-key")), headers={"X-Runtime-Mode": "demo"}) as client:
        response = client.post("/api/avatar/session")
        assert response.status_code == 200
        assert response.json()["mock"] is True
        services = client.app.state.demo_services
        assert services.settings.google_api_key is None
        assert services.settings.heygen_api_key is None
        assert services.settings.use_mock
        client.headers.pop("X-Runtime-Mode")
        assert client.post("/api/avatar/session").json()["mock"] is True


def test_unknown_runtime_rejected(client):
    assert client.get("/api/curriculum", headers={"X-Runtime-Mode": "invalid"}).status_code == 400


def test_demo_uses_local_ai_when_available(monkeypatch):
    async def ready(*args, **kwargs):
        return None

    monkeypatch.setattr("app.routes.openai_compat.probe", ready)
    with TestClient(create_app(make_settings(demo_llm_enabled=True))) as client:
        response = client.get("/api/environments", headers={"X-Runtime-Mode": "demo"})
        assert response.status_code == 200
        assert "ローカルAI" in response.json()[0]["description"]
        services = client.app.state.demo_services
        assert services.demo_local_ai
        assert services.settings.use_mock
        assert services.settings.google_api_key is None


def test_demo_serves_configured_teacher_photo(tmp_path):
    photo = tmp_path / "teacher.png"
    photo.write_bytes(b"\x89PNG\r\n\x1a\nphoto")
    with TestClient(create_app(make_settings(teacher_photo_path=str(photo))), headers={"X-Runtime-Mode": "demo"}) as client:
        response = client.get("/api/avatar/portrait?runtime=demo")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.content == photo.read_bytes()


def test_demo_falls_back_to_sample_when_local_ai_is_unavailable(monkeypatch):
    async def missing(*args, **kwargs):
        return "Ollama が起動していません"

    monkeypatch.setattr("app.routes.openai_compat.probe", missing)
    with TestClient(create_app(make_settings(demo_llm_enabled=True))) as client:
        response = client.get("/api/environments", headers={"X-Runtime-Mode": "demo"})
        assert "サンプル授業" in response.json()[0]["description"]
        assert not client.app.state.demo_services.demo_local_ai


def test_demo_does_not_use_production_local_model_if_4b_is_missing(monkeypatch):
    probed = []

    async def only_existing(base_url, model, *args, **kwargs):
        probed.append(model)
        return None if model == "qwen3.5-9b-ja" else "モデルがありません"

    monkeypatch.setattr("app.routes.openai_compat.probe", only_existing)
    with TestClient(create_app(make_settings(demo_llm_enabled=True))) as client:
        response = client.get("/api/environments", headers={"X-Runtime-Mode": "demo"})
        assert "サンプル授業" in response.json()[0]["description"]
        assert client.app.state.demo_services.demo_model is None
        assert probed == ["qwen3.5-4b-ja"]


def test_demo_lesson_and_wall_chat_use_local_ai_without_external_api(monkeypatch):
    from test_agents import _lesson_json
    lesson_json = _lesson_json()

    async def ready(*args, **kwargs):
        return None

    async def local_answer(self, messages, *, schema=None, temperature=0.4):
        return lesson_json if schema is not None else "その考えの理由を、一緒に確かめましょう。"

    monkeypatch.setattr("app.routes.openai_compat.probe", ready)
    monkeypatch.setattr("app.agents.openai_compat.OpenAiCompatClient.complete", local_answer)
    with TestClient(create_app(make_settings(demo_llm_enabled=True)), headers={"X-Runtime-Mode": "demo"}) as client:
        created = client.post("/api/lessons", json={"unit_id": "sci-photosynthesis"})
        assert created.status_code == 202
        lesson = wait_for_lesson(client, created.json()["id"])
        assert lesson["status"] == "ready" and lesson["demo_local_ai"] is True
        assert lesson["mock"] is False
        assert lesson["video_status"] == "ready" and lesson["video_url"]
        reply = client.post(f"/api/lessons/{lesson['id']}/chat", json={"message": "葉の役割は光を集めることだと思います"})
        assert reply.status_code == 200
        assert "一緒に確かめ" in reply.json()["reply"]
