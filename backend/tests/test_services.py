"""動画生成・キャッシュ・HeyGen 連携。外部への通信はすべて偽物に差し替える。"""

import asyncio
import base64
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.mock import MockChatResponder, MockLessonPlanner
from app.config import SANDBOX_AVATAR_ID
from app.main import create_app
from app.services import heygen
from app.services.video import OmniVideoGenerator, VideoCache, VideoGenerationError
from conftest import make_settings, wait_for_lesson

VIDEO_BYTES = b"\x00\x00\x00\x18ftypmp42-fake-video"


# ---------- Omni 動画生成 ----------
class FakeInteractions:
    def __init__(self, data=None, error: Exception | None = None, delay: float = 0):
        self.calls: list[dict] = []
        self._data, self._error, self._delay = data, error, delay

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise self._error
        return SimpleNamespace(output_video=SimpleNamespace(data=self._data) if self._data else None)


def omni_with(fake: FakeInteractions, timeout: float = 5) -> OmniVideoGenerator:
    generator = OmniVideoGenerator(api_key="dummy", model="gemini-omni-1.1-flash", resolution="720p", timeout=timeout)
    generator._client = SimpleNamespace(aio=SimpleNamespace(interactions=fake))
    return generator


def test_omni_decodes_base64_video_and_sends_expected_request():
    fake = FakeInteractions(data=base64.b64encode(VIDEO_BYTES).decode())

    data = asyncio.run(omni_with(fake).generate("A marble rolls on a track."))

    assert data == VIDEO_BYTES
    call = fake.calls[0]
    assert call["model"] == "gemini-omni-1.1-flash"
    assert call["input"] == "A marble rolls on a track."
    assert call["response_format"] == {"type": "video", "aspect_ratio": "16:9", "resolution": "720p"}


def test_omni_missing_video_raises():
    with pytest.raises(VideoGenerationError):
        asyncio.run(omni_with(FakeInteractions(data=None)).generate("x"))


def test_omni_timeout_raises():
    with pytest.raises(VideoGenerationError, match="タイムアウト"):
        asyncio.run(omni_with(FakeInteractions(data="AAAA", delay=1), timeout=0.01).generate("x"))


def test_omni_errors_do_not_leak_upstream_details():
    fake = FakeInteractions(error=RuntimeError("secret-api-key-123 in upstream message"))
    with pytest.raises(VideoGenerationError) as info:
        asyncio.run(omni_with(fake).generate("x"))
    assert "secret-api-key-123" not in str(info.value)


# ---------- キャッシュ ----------
def test_cache_roundtrip_and_paths_stay_inside_directory(tmp_path):
    cache = VideoCache(tmp_path / "videos")
    assert cache.get("k") is None
    stored = cache.put("k", VIDEO_BYTES)
    assert cache.get("k") == stored and stored.read_bytes() == VIDEO_BYTES

    hostile = cache.path_for("../../../etc/passwd")
    assert hostile.parent == (tmp_path / "videos")  # キーがハッシュ化され、外へ出られない
    assert not list((tmp_path / "videos").glob("*.tmp"))  # 一時ファイルが残らない


# ---------- 授業 + 動画（本物に近い構成） ----------
class FakeGenerator:
    def __init__(self, fail: bool = False):
        self.calls = 0
        self._fail = fail

    def cache_key(self, prompt: str) -> str:
        return f"fake|{prompt}"

    async def generate(self, prompt: str) -> bytes:
        self.calls += 1
        if self._fail:
            raise VideoGenerationError("boom")
        return VIDEO_BYTES


class FakeEmbedder:
    """文字の出現数をそのままベクトルにする偽物。決まった結果が返り、ネットワークも使わない。"""

    async def embed(self, texts):
        return [[float(t.count(ch)) for ch in "あいうえおかきくけこ"] for t in texts]


class UniquePromptPlanner(MockLessonPlanner):
    """題材ごとに動画プロンプトが変わる（= キャッシュにヒットしない）プランナー。"""

    async def plan(self, *, lesson_id, topic, grade, materials=(), media="video", scenario=None, minutes=None, purpose="lesson"):
        lesson, sources = await super().plan(lesson_id=lesson_id, topic=topic, grade=grade, materials=materials, media=media, scenario=scenario, minutes=minutes, purpose=purpose)
        return lesson.model_copy(update={"video_prompt_en": f"A scene about {topic}."}), sources


def real_mode_client(tmp_path, monkeypatch, generator, planner=None, **settings_overrides):
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")  # export_google_credentials が環境を汚さないように
    settings = make_settings(mock_mode=False, google_api_key="dummy", **settings_overrides)
    app = create_app(
        settings,
        planner=planner or MockLessonPlanner(),
        responder=MockChatResponder(),
        video_generator=generator,
        cache=VideoCache(tmp_path / "videos"),
        embedder=FakeEmbedder(),  # 本物の埋め込み API（ネットワーク）を呼ばない
    )
    return TestClient(app)


def test_video_is_generated_cached_and_served(tmp_path, monkeypatch):
    generator = FakeGenerator()
    with real_mode_client(tmp_path, monkeypatch, generator) as c:
        first = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
        assert first["video_status"] == "ready" and first["video_url"]

        served = c.get(first["video_url"])
        assert served.status_code == 200 and served.content == VIDEO_BYTES
        assert served.headers["content-type"] == "video/mp4"

        second = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
        assert second["video_status"] == "ready"
    assert generator.calls == 1  # 2 回目はキャッシュで、再生成（= 課金）されない


def test_daily_video_budget_degrades_gracefully(tmp_path, monkeypatch):
    generator = FakeGenerator()
    with real_mode_client(tmp_path, monkeypatch, generator, UniquePromptPlanner(), max_videos_per_day=1) as c:
        first = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
        second = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-photosynthesis"}).json()["id"])

    assert first["video_status"] == "ready"
    assert second["status"] == "ready" and second["video_status"] == "skipped"  # 授業そのものは続けられる
    assert "上限" in second["message"]
    assert generator.calls == 1


def test_video_failure_does_not_fail_the_lesson(tmp_path, monkeypatch):
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(fail=True)) as c:
        body = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
    assert body["status"] == "ready" and body["video_status"] == "failed"
    assert body["lesson"] is not None


# ---------- HeyGen ----------
def _captured_session(settings, status=200, payload=None):
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(status, json=payload if payload is not None else {})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return seen, lambda: asyncio.run(heygen.create_session(settings, client))


OK_PAYLOAD = {"code": 100, "data": {"session_id": "sid-1", "session_token": "stok-1"}}


def test_heygen_without_key_returns_mock():
    session = asyncio.run(heygen.create_session(make_settings()))
    assert session.mock is True and session.session_token is None


def test_heygen_sandbox_request_is_restricted_mode():
    settings = make_settings(heygen_api_key="key-1", heygen_sandbox=True, heygen_avatar_id="ignored-in-sandbox")
    seen, run = _captured_session(settings, payload=OK_PAYLOAD)

    session = run()

    assert seen["url"] == "https://api.liveavatar.com/v1/sessions/token"
    assert seen["headers"]["x-api-key"] == "key-1"
    body = seen["body"]
    assert body["mode"] == "FULL" and body["is_sandbox"] is True
    assert body["avatar_id"] == SANDBOX_AVATAR_ID  # サンドボックスは Wayne 固定
    assert body["avatar_persona"]["language"] == "ja"
    assert "context_id" not in body["avatar_persona"]  # 制限モード: 内蔵 LLM は応答させない
    assert session.session_token == "stok-1" and session.session_id == "sid-1"
    assert "key-1" not in session.model_dump_json()  # API キーはフロントへ渡さない


def test_heygen_production_uses_configured_avatar_and_voice_agent():
    settings = make_settings(
        heygen_api_key="key-1", heygen_sandbox=False, heygen_avatar_id="avatar-9", heygen_voice_agent_id="agent-7"
    )
    seen, run = _captured_session(settings, payload=OK_PAYLOAD)
    run()
    assert seen["body"]["avatar_id"] == "avatar-9" and seen["body"]["is_sandbox"] is False
    assert seen["body"]["voice_agent"] == {"id": "agent-7", "language": "ja"}
    assert "avatar_persona" not in seen["body"]  # voice_agent と avatar_persona は併用不可


def test_heygen_production_requires_avatar_id():
    settings = make_settings(heygen_api_key="key-1", heygen_sandbox=False)
    _seen, run = _captured_session(settings, payload=OK_PAYLOAD)
    with pytest.raises(heygen.HeyGenError):
        run()


def test_heygen_upstream_errors_do_not_leak_response_body():
    settings = make_settings(heygen_api_key="key-1")
    _seen, run = _captured_session(settings, status=500, payload={"message": "secret-account-detail"})
    with pytest.raises(heygen.HeyGenError) as info:
        run()
    assert "secret-account-detail" not in str(info.value)


def test_heygen_malformed_response_is_an_error():
    settings = make_settings(heygen_api_key="key-1")
    _seen, run = _captured_session(settings, payload={"data": {}})
    with pytest.raises(heygen.HeyGenError):
        run()
