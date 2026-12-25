"""トップページで選ぶ環境（local = この PC のモデル / demo = 本番前のデモ）の切り替え。"""

import asyncio
import functools
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.mock import MockChatResponder, MockLessonPlanner
from app.agents.openai_compat import LOCAL_CHAT_INSTRUCTION, LocalLessonPlanner, OpenAiCompatClient, build_memo, probe
from app.lesson_rules import LessonRejected
from app.main import create_app
from tests.conftest import make_settings, wait_for_lesson


def sync(fn):
    """pytest-asyncio を使わず、非同期のテストを asyncio.run で動かす（既存のテストと同じ流儀）。"""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))

    return wrapper


class TaggedPlanner(MockLessonPlanner):
    """どちらの環境で作られたかが、授業の題名で分かる偽のプランナー。"""

    def __init__(self, tag: str) -> None:
        self.tag = tag

    async def plan(self, **kwargs):
        lesson, sources = await super().plan(**kwargs)
        return lesson.model_copy(update={"title": f"{self.tag}:{lesson.title}"}), sources


class TaggedResponder(MockChatResponder):
    def __init__(self, tag: str) -> None:
        self.tag = tag

    async def reply(self, **kwargs) -> str:
        return f"{self.tag}の返事"


@pytest.fixture
def two_env_client():
    app = create_app(
        make_settings(),
        planner=TaggedPlanner("demo"),
        responder=TaggedResponder("demo"),
        local_planner=TaggedPlanner("local"),
        local_responder=TaggedResponder("local"),
    )
    with TestClient(app) as c:
        yield c


def _start(c, env=None) -> dict:
    body = {"unit_id": "math-pythagoras", **({"env": env} if env else {})}
    response = c.post("/api/lessons", json=body)
    assert response.status_code == 202
    return wait_for_lesson(c, response.json()["id"])


def test_lessons_use_the_chosen_environment(two_env_client):
    assert _start(two_env_client)["lesson"]["title"].startswith("demo:")  # 指定がなければ demo
    assert _start(two_env_client, "demo")["lesson"]["title"].startswith("demo:")
    local = _start(two_env_client, "local")
    assert local["lesson"]["title"].startswith("local:")
    assert local["mock"] is False  # ローカルの授業は、モックではない


def test_chat_follows_the_environment_of_the_lesson(two_env_client):
    for env in ("local", "demo"):
        lesson = _start(two_env_client, env)
        reply = two_env_client.post(f"/api/lessons/{lesson['id']}/chat", json={"message": "なぜ？"})
        assert reply.json()["reply"] == f"{env}の返事"


def test_unknown_environment_is_rejected(two_env_client):
    assert two_env_client.post("/api/lessons", json={"unit_id": "math-pythagoras", "env": "prod"}).status_code == 422


def test_local_environment_can_be_turned_off_by_the_operator():
    with TestClient(create_app(make_settings(local_enabled=False))) as c:
        assert c.post("/api/lessons", json={"unit_id": "math-pythagoras", "env": "local"}).status_code == 400
        assert [e["id"] for e in c.get("/api/environments").json()] == ["demo"]


def test_local_avatar_session_never_calls_heygen(two_env_client):
    body = two_env_client.post("/api/avatar/session?env=local").json()
    assert body["mock"] is True and body["session_token"] is None


def test_local_environment_rejects_pdf_scenarios(two_env_client):
    pdf = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    files = {"file": ("plan.pdf", pdf, "application/pdf")}
    response = two_env_client.post("/api/original-lessons", files=files, data={"env": "local"})
    assert response.status_code == 400 and "PDF" in response.json()["detail"]


def test_environments_report_whether_local_is_reachable(two_env_client, monkeypatch):
    async def down(*args, **kwargs):
        return "ローカルのモデルに接続できません（Ollama が起動していません）"

    monkeypatch.setattr("app.routes.openai_compat.probe", down)
    envs = {e["id"]: e for e in two_env_client.get("/api/environments").json()}
    assert envs["local"]["available"] is False and "Ollama" in envs["local"]["note"]
    assert envs["demo"]["available"] is True
    assert "11434" not in str(envs)  # 接続先の URL は画面へ出さない


# ---- OpenAI 互換の部品 ----
def _client(handler) -> OpenAiCompatClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAiCompatClient("http://llm.test/v1", "m", "k", 5, http=http)


@sync
async def test_planner_parses_the_model_json_and_sends_a_schema(two_env_client):
    sent = {}
    lesson = (await MockLessonPlanner().plan(lesson_id="x", topic="三平方の定理", grade="中学生", materials=["教材"], media="slides"))[0]

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>考え中</think>" + lesson.model_dump_json()}}]})

    planner = LocalLessonPlanner(_client(handler))
    result, sources = await planner.plan(lesson_id="x", topic="三平方の定理", grade="中学生", materials=["教材A"], media="slides")
    assert result.title == lesson.title and sources == []
    assert sent["response_format"]["type"] == "json_schema" and sent["reasoning_effort"] == "none"
    assert "（教材1）" in sent["messages"][1]["content"]  # 教材が、番号つきの調査メモになる


@sync
async def test_planner_asks_once_more_when_json_is_broken():
    calls = []
    lesson = (await MockLessonPlanner().plan(lesson_id="x", topic="t", grade="g", materials=["教材"], media="slides"))[0]

    def handler(request):
        calls.append(1)
        text = "not json" if len(calls) == 1 else lesson.model_dump_json()
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    await LocalLessonPlanner(_client(handler)).plan(lesson_id="x", topic="t", grade="g", media="slides")
    assert len(calls) == 2


@sync
async def test_planner_failures_become_lesson_rejected():
    with pytest.raises(LessonRejected):
        await LocalLessonPlanner(_client(lambda r: httpx.Response(500))).plan(lesson_id="x", topic="t", grade="g")


@sync
async def test_probe_explains_why_local_is_not_usable():
    down = httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    assert "Ollama" in (await _probe(down))
    other_model = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": "other"}]}))
    assert "見つかりません" in (await _probe(other_model))
    ok = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": "m"}]}))
    assert await _probe(ok) is None


async def _probe(transport) -> str | None:
    real = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: real(transport=transport, **kw)  # type: ignore[assignment]
    try:
        return await probe("http://llm.test/v1", "m")
    finally:
        httpx.AsyncClient = real  # type: ignore[assignment]


def test_local_chat_instruction_no_longer_mentions_search_and_keeps_the_context_slot():
    assert "Google" not in LOCAL_CHAT_INSTRUCTION and "{lesson_context}" in LOCAL_CHAT_INSTRUCTION


def test_memo_marks_scenario_as_data_and_asks_for_japanese():
    memo = build_memo("t", "中学生", "slides", scenario_text="場面1", minutes=20, purpose="weakness")
    assert "<scenario>" in memo and "授業時間: 20分" in memo and "目的: weakness" in memo and "日本語" in memo


def test_balance_answers_spreads_the_correct_position_without_changing_choices():
    from app.agents.openai_compat import balance_answers
    from app.schemas import Lesson, QuizItem

    quiz = [QuizItem(question=f"q{i}", choices=["正", "誤1", "誤2"], answer_index=0, explanation="e") for i in range(3)]
    base = Lesson(allowed=True, title="t", intro="i", explanation="e", key_points=[], quiz=quiz, video_prompt_en="")
    result = balance_answers(base)
    assert [q.answer_index for q in result.quiz] == [0, 1, 2]
    for q in result.quiz:
        assert q.choices[q.answer_index] == "正"  # 正解の中身は、動いた先でも同じ
        assert sorted(q.choices) == sorted(["正", "誤1", "誤2"])


@sync
async def test_probe_accepts_ollama_latest_tag():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": "m:latest"}]}))
    assert await _probe(transport) is None


# ---- 先生の動画（クリップ）とローカルの授業の保管 ----
from app.services.clips import ClipStore, narration_texts  # noqa: E402


def _lesson_with_slides():
    from app.schemas import Lesson, Slide

    slides = [Slide(title=f"s{i}", points=["p"], narration=f"説明{i}") for i in range(2)]
    return Lesson(allowed=True, title="t", intro="導入です", explanation="解説です", key_points=[], quiz=[], video_prompt_en="", slides=slides)


def test_narration_texts_follow_what_the_teacher_reads():
    lesson = _lesson_with_slides()
    assert narration_texts(lesson, "slides") == ["導入です", "説明0", "説明1"]
    assert narration_texts(lesson, "video") == ["導入です", "解説です"]


def test_clip_key_changes_with_face_voice_and_text(tmp_path):
    face_a, face_b = tmp_path / "a.png", tmp_path / "b.png"
    face_a.write_bytes(b"A")
    face_b.write_bytes(b"B")
    base = ClipStore(tmp_path / "c", str(face_a), "v1").key("こんにちは")
    assert base == ClipStore(tmp_path / "c", str(face_a), "v1").key("こんにちは")
    assert base != ClipStore(tmp_path / "c", str(face_b), "v1").key("こんにちは")
    assert base != ClipStore(tmp_path / "c", str(face_a), "v2").key("こんにちは")
    assert base != ClipStore(tmp_path / "c", str(face_a), "v1").key("さようなら")


def _clip_client(tmp_path, face: bytes | None = b"\x89PNG"):
    face_path = tmp_path / "face.png"
    if face is not None:
        face_path.write_bytes(face)
    settings = make_settings(lipsync_face_path=str(face_path), clip_dir=str(tmp_path / "clips"))
    return TestClient(create_app(settings, local_planner=TaggedPlanner("local"), local_responder=TaggedResponder("local")))


def test_ready_clips_are_listed_and_served_only_for_the_local_lesson(tmp_path):
    with _clip_client(tmp_path) as c:
        first = _start(c, "local")
        assert first["clips"] == []  # まだ作っていない
        store = c.app.state.services.clips
        text = first["lesson"]["intro"]
        store.put(store.key(text), b"mp4-bytes")

        again = c.get(f"/api/lessons/{first['id']}").json()
        assert [x["text"] for x in again["clips"]] == [text]
        served = c.get(again["clips"][0]["url"])
        assert served.status_code == 200 and served.content == b"mp4-bytes" and served.headers["content-type"] == "video/mp4"

        demo = _start(c, "demo")
        assert demo["clips"] == []  # デモ環境には、ローカルの動画を付けない


def test_clip_route_rejects_names_that_are_not_hashes(tmp_path):
    with _clip_client(tmp_path) as c:
        assert c.get("/api/clips/..%2F..%2Fsecret").status_code in (404, 422)
        assert c.get("/api/clips/" + "g" * 64).status_code == 422
        assert c.get("/api/clips/" + "0" * 64).status_code == 404


def test_portrait_is_served_only_when_configured(tmp_path):
    with _clip_client(tmp_path) as c:
        response = c.get("/api/avatar/portrait")
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    with _clip_client(tmp_path / "none", face=None) as c:  # 画像が無いパス
        (tmp_path / "none").mkdir(exist_ok=True)
        assert c.get("/api/avatar/portrait").status_code == 404


def test_portrait_rejects_unexpected_file_types(tmp_path):
    secret = tmp_path / "secret.env"
    secret.write_text("KEY=1")
    settings = make_settings(lipsync_face_path=str(secret), clip_dir=str(tmp_path / "clips"))
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/avatar/portrait").status_code == 404  # 画像の拡張子だけを配信する


@sync
async def test_local_planner_reuses_the_same_lesson_for_the_same_input(tmp_path):
    calls = []
    lesson = (await MockLessonPlanner().plan(lesson_id="x", topic="t", grade="g", materials=["教材"], media="slides"))[0]

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"choices": [{"message": {"content": lesson.model_dump_json()}}]})

    planner = LocalLessonPlanner(_client(handler), cache_dir=tmp_path)
    first = (await planner.plan(lesson_id="a", topic="t", grade="g", media="slides"))[0]
    second = (await planner.plan(lesson_id="b", topic="t", grade="g", media="slides"))[0]
    assert first == second and len(calls) == 1
    await planner.plan(lesson_id="c", topic="別の題材", grade="g", media="slides")
    assert len(calls) == 2  # 入力が変われば、作り直す
