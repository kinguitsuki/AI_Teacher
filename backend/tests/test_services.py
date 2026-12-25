"""動画生成・キャッシュ・HeyGen 連携。外部への通信はすべて偽物に差し替える。"""

import asyncio
import base64
import json
import time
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
    generator = OmniVideoGenerator(api_key="dummy", model="gemini-omni-1.2-flash", resolution="720p", timeout=timeout)
    generator._client = SimpleNamespace(aio=SimpleNamespace(interactions=fake))
    return generator


def test_omni_decodes_base64_video_and_sends_expected_request():
    fake = FakeInteractions(data=base64.b64encode(VIDEO_BYTES).decode())

    data = asyncio.run(omni_with(fake).generate("A marble rolls on a track."))

    assert data == VIDEO_BYTES
    call = fake.calls[0]
    assert call["model"] == "gemini-omni-1.2-flash"
    assert call["input"] == "A marble rolls on a track."
    assert call["response_format"] == {"type": "video", "aspect_ratio": "16:9", "resolution": "720p"}


def test_omni_sends_duration_only_when_set_and_keys_cache_by_it():
    fake = FakeInteractions(data=base64.b64encode(VIDEO_BYTES).decode())
    generator = omni_with(fake)
    generator._duration = 4

    asyncio.run(generator.generate("x"))

    assert fake.calls[0]["response_format"]["duration"] == "4s"
    assert generator.cache_key("x") != omni_with(fake).cache_key("x")


def test_omni_sends_teacher_reference_image_before_the_prompt():
    fake = FakeInteractions(data=base64.b64encode(VIDEO_BYTES).decode())
    plain = omni_with(fake)
    with_ref = OmniVideoGenerator(
        api_key="dummy", model="m", resolution="720p", timeout=5, reference_image=b"PNGDATA", reference_mime="image/png"
    )
    with_ref._client = SimpleNamespace(aio=SimpleNamespace(interactions=fake))

    asyncio.run(with_ref.generate("A lesson.", teacher=True))

    sent = fake.calls[0]["input"]
    assert [part["type"] for part in sent] == ["image", "text"]
    assert base64.b64decode(sent[0]["data"]) == b"PNGDATA" and sent[0]["mime_type"] == "image/png"
    assert sent[1]["text"] == "A lesson."
    assert with_ref.uses_teacher_reference and not plain.uses_teacher_reference
    assert plain.cache_key("A lesson.") != with_ref.cache_key("A lesson.")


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


def test_video_save_error_does_not_fail_the_lesson(tmp_path, monkeypatch, caplog):
    """映像は作れたのに保存で失敗（ディスクの空き不足など）しても、授業は映像なしで続く。"""

    def disk_full(self, key, data):
        raise OSError("disk full")

    monkeypatch.setattr(VideoCache, "put", disk_full)
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator()) as c:
        body = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
    assert body["status"] == "ready" and body["video_status"] == "failed"
    assert body["lesson"] is not None and body["video_url"] is None
    assert "disk full" in caplog.text and "disk full" not in body["message"]  # 詳細はログだけに残す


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


# --- 先生の声（音声合成） ---------------------------------------------------------------------------------------


class FakeModels:
    def __init__(self, data: bytes = b"RIFF....WAVEfmt ", error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._data, self._error = data, error

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        part = SimpleNamespace(inline_data=SimpleNamespace(data=self._data))
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


def speech_with(fake: FakeModels, tmp_path):
    from app.services.speech import GeminiSpeech

    speech = GeminiSpeech(api_key="dummy", model="tts-model", voice="Charon", cache_dir=tmp_path / "speech", timeout=5)
    speech._client = SimpleNamespace(aio=SimpleNamespace(models=fake))
    return speech


def test_speech_synthesizes_once_and_reuses_the_cached_wav(tmp_path):
    fake = FakeModels()
    speech = speech_with(fake, tmp_path)

    first = asyncio.run(speech.synthesize("こんにちは。"))
    second = asyncio.run(speech.synthesize("こんにちは。"))

    assert first == second and first.read_bytes().startswith(b"RIFF")
    assert len(fake.calls) == 1  # 2 回目はキャッシュ（課金なし）
    assert fake.calls[0]["model"] == "tts-model" and fake.calls[0]["contents"] == "こんにちは。"
    assert fake.calls[0]["config"].speech_config.voice_config.prebuilt_voice_config.voice_name == "Charon"


def test_speech_rejects_non_wav_and_hides_sdk_errors(tmp_path):
    from app.services.speech import SpeechError

    with pytest.raises(SpeechError, match="音声データ"):
        asyncio.run(speech_with(FakeModels(data=b"not audio"), tmp_path).synthesize("x"))
    with pytest.raises(SpeechError, match="失敗") as info:
        asyncio.run(speech_with(FakeModels(error=RuntimeError("key=AIzaSECRET")), tmp_path).synthesize("y"))
    assert "AIzaSECRET" not in str(info.value)


def test_speech_endpoint_is_404_in_mock_and_serves_wav_when_configured(tmp_path, settings):
    with TestClient(create_app(settings)) as mock_client:
        assert mock_client.post("/api/speech", json={"text": "こんにちは"}).status_code == 404

    class StubSpeech:
        async def synthesize(self, text: str):
            path = tmp_path / "s.wav"
            path.write_bytes(b"RIFF....WAVE")
            return path

    app = create_app(settings)
    with TestClient(app) as c:
        app.state.services.speech = StubSpeech()
        ok = c.post("/api/speech", json={"text": "こんにちは"})
        assert ok.status_code == 200 and ok.headers["content-type"] == "audio/wav" and ok.content.startswith(b"RIFF")
        assert c.post("/api/speech", json={"text": ""}).status_code == 422
        assert c.post("/api/speech", json={"text": "あ" * 401}).status_code == 422


# ---------- 保管庫（台本・映像を作り直さない）と管理画面 ----------
class CountingPlanner(MockLessonPlanner):
    def __init__(self):
        self.calls = 0

    async def plan(self, **kwargs):
        self.calls += 1
        return await super().plan(**kwargs)


def test_unit_lesson_and_video_are_reused_after_restart(tmp_path, monkeypatch):
    library = str(tmp_path / "lib")
    generator, planner = FakeGenerator(), CountingPlanner()
    for _ in range(2):  # 2 回目は、アプリを作り直した（再起動）あと
        with real_mode_client(tmp_path, monkeypatch, generator, planner, library_dir=library) as c:
            body = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
            assert body["video_status"] == "ready" and body["lesson"] is not None
    assert planner.calls == 1 and generator.calls == 1  # 台本も映像も、作り直さない


def test_admin_is_disabled_without_token_and_checks_the_token(tmp_path, monkeypatch):
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(tmp_path / "lib")) as c:
        assert c.get("/api/admin/units").status_code == 404  # ADMIN_TOKEN 未設定

    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(tmp_path / "lib"), admin_token="s3cret") as c:
        assert c.get("/api/admin/units").status_code == 401
        assert c.get("/api/admin/units", headers={"Authorization": "Bearer wrong"}).status_code == 401
        ok = c.get("/api/admin/units", headers={"Authorization": "Bearer s3cret"})
        assert ok.status_code == 200 and any(u["id"] == "sci-flame-reaction" for u in ok.json())


def test_admin_builds_and_deletes_unit_assets(tmp_path, monkeypatch):
    auth = {"Authorization": "Bearer s3cret"}
    generator = FakeGenerator()
    with real_mode_client(tmp_path, monkeypatch, generator, library_dir=str(tmp_path / "lib"), admin_token="s3cret") as c:
        started = c.post("/api/admin/units/sci-flame-reaction/generate", json={"targets": ["lesson", "video"], "force": False}, headers=auth)
        assert started.status_code == 202
        for _ in range(100):
            row = next(u for u in c.get("/api/admin/units", headers=auth).json() if u["id"] == "sci-flame-reaction")
            if not row["busy"]:
                break
            time.sleep(0.05)
        assert row["lesson"] and row["video"] and not row["message"]
        assert c.get("/api/admin/units/sci-flame-reaction/lesson", headers=auth).json()["title"]
        assert c.get("/api/admin/units/sci-flame-reaction/video", headers=auth).content == VIDEO_BYTES

        assert c.delete("/api/admin/units/sci-flame-reaction/video", headers=auth).status_code == 204
        assert c.get("/api/admin/units/sci-flame-reaction/video", headers=auth).status_code == 404
        assert c.post("/api/admin/units/x_bad/generate", json={"targets": ["lesson"]}, headers=auth).status_code == 422
    assert generator.calls == 1


def test_teacher_video_needs_reference_image(tmp_path, monkeypatch):
    auth = {"Authorization": "Bearer s3cret"}
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(tmp_path / "lib"), admin_token="s3cret") as c:
        c.post("/api/admin/units/sci-flame-reaction/generate", json={"targets": ["teacher_video"]}, headers=auth)
        for _ in range(100):
            row = next(u for u in c.get("/api/admin/units", headers=auth).json() if u["id"] == "sci-flame-reaction")
            if not row["busy"]:
                break
            time.sleep(0.05)
    assert not row["teacher_video"] and "参照画像" in row["message"]


def test_empty_admin_token_means_disabled(tmp_path, monkeypatch):
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(tmp_path / "lib"), admin_token="") as c:
        assert c.get("/api/admin/units").status_code == 404
        assert c.get("/api/admin/units", headers={"Authorization": "Bearer "}).status_code == 404


class TwoPartPlanner(MockLessonPlanner):
    async def plan(self, **kwargs):
        lesson, sources = await super().plan(**kwargs)
        return lesson.model_copy(update={"video_prompt_2_en": "The same scene continues and reaches its result."}), sources


def test_video_is_two_parts_saved_separately_and_served(tmp_path, monkeypatch):
    generator = FakeGenerator()
    library = tmp_path / "lib"
    with real_mode_client(tmp_path, monkeypatch, generator, TwoPartPlanner(), library_dir=str(library)) as c:
        body = wait_for_lesson(c, c.post("/api/lessons", json={"unit_id": "sci-flame-reaction"}).json()["id"])
        assert body["video_status"] == "ready" and body["video_url"] and body["video2_url"]
        assert c.get(body["video2_url"]).content == VIDEO_BYTES
    assert generator.calls == 2
    assert (library / "videos" / "sci-flame-reaction.mp4").is_file() and (library / "videos" / "sci-flame-reaction-2.mp4").is_file()


def _upload(c, text: bytes, media="video", purpose="lesson"):
    return c.post(
        "/api/original-lessons",
        files={"file": ("シナリオ.md", text, "application/octet-stream")},
        data={"media": media, "purpose": purpose},
    )


def test_original_lesson_video_is_generated_once_and_reused(tmp_path, monkeypatch):
    scenario = "# 授業シナリオ\n\n- 導入\n- 展開\n- まとめ\n".encode()
    generator, planner = FakeGenerator(), CountingPlanner()
    for round_ in range(2):  # 2 回目は、アプリを作り直した（再起動）あとに、同じ資料をもう一度送る
        with real_mode_client(
            tmp_path, monkeypatch, generator, planner,
            library_dir=str(tmp_path / "lib"), original_lesson_library=True,
        ) as c:
            created = _upload(c, scenario)
            assert created.status_code == 202
            if round_ == 1:
                assert created.json()["status"] == "ready"  # 作成の返答で、すぐ完成（待たせない）
            body = wait_for_lesson(c, created.json()["id"])
            assert body["video_status"] == "ready" and body["video_url"]
            assert c.get(body["video_url"]).content == VIDEO_BYTES
    assert planner.calls == 1 and generator.calls == 1  # 台本も映像も、1 度だけ作る

    # 別の資料、または、答案の分析（目的が lesson 以外）は、保管庫を使わない
    with real_mode_client(tmp_path, monkeypatch, generator, planner, library_dir=str(tmp_path / "lib"), original_lesson_library=True) as c:
        wait_for_lesson(c, _upload(c, "# 別の資料\n- 内容\n".encode()).json()["id"])
        assert generator.calls == 2
        wait_for_lesson(c, _upload(c, scenario, purpose="weakness").json()["id"])
        assert generator.calls == 3


def test_original_lesson_library_is_off_by_default(tmp_path, monkeypatch):
    library = tmp_path / "lib"
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(library)) as c:
        body = wait_for_lesson(c, _upload(c, "# 授業シナリオ\n- 導入\n".encode()).json()["id"])
        assert body["status"] == "ready"
    # 許可していなければ、資料から作った授業（台本・映像）を、ディスクに残さない
    assert list((library / "lessons").glob("orig-*")) == [] and list((library / "videos").glob("orig-*")) == []


def test_library_videos_are_listed_and_served_but_original_lessons_are_hidden(tmp_path, monkeypatch):
    library = tmp_path / "lib"
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), library_dir=str(library), original_lesson_library=True) as c:
        videos = library / "videos"
        (videos / "showcase-demo.mp4").write_bytes(VIDEO_BYTES)
        (videos / "showcase-demo-2.mp4").write_bytes(VIDEO_BYTES + b"2")
        (videos / "showcase-demo.title.txt").write_text("デモの映像", encoding="utf-8")
        (videos / "orig-abc123.mp4").write_bytes(VIDEO_BYTES)  # 「自分の教材」の授業の映像。一覧にも出さず、配信もしない

        listed = c.get("/api/library/videos").json()
        assert listed == [{"id": "showcase-demo", "title": "デモの映像", "has_video2": True}]
        assert c.get("/api/library/videos/showcase-demo/1").content == VIDEO_BYTES
        assert c.get("/api/library/videos/showcase-demo/2").content == VIDEO_BYTES + b"2"
        assert c.get("/api/library/videos/orig-abc123/1").status_code == 404
        assert c.get("/api/library/videos/showcase-demo/3").status_code == 422
        assert c.get("/api/library/videos/no-such/1").status_code == 404
