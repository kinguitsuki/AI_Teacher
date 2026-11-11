from fastapi.testclient import TestClient
from app.main import create_app
from conftest import make_settings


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
