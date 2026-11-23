"""ADK の配線を、ネットワークなしで検証する。

偽モデル（台本どおりに返すだけ）を差し込み、Runner・セッション状態の置換・構造化出力の
パースまでを本物の ADK で通す。Gemini 自体の品質はここでは検証できない（API キーが必要）。
"""

import asyncio

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types
from pydantic import Field

from app.agents.mock import MockLessonPlanner
from app.agents.teacher import AdkChatResponder, AdkLessonPlanner
from app.lesson_rules import LessonRejected


class ScriptedLlm(BaseLlm):
    # google_search ツールは Gemini 系のモデル名でないと拒否されるため、名前だけ合わせる
    model: str = "gemini-scripted"
    replies: list[str] = Field(default_factory=list)
    requests: list = Field(default_factory=list)

    async def generate_content_async(self, llm_request, stream=False):
        self.requests.append(llm_request)
        text = self.replies.pop(0)
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


def _system_instruction(request) -> str:
    return str(request.config.system_instruction)


def _lesson_json(**overrides) -> str:
    lesson, _ = asyncio.run(MockLessonPlanner().plan(lesson_id="x", topic="炎色反応", grade="中学生"))
    return lesson.model_copy(update=overrides).model_dump_json()


RESEARCH_MEMO = "題材: 炎色反応\n学年: 中学生\n- 事実A: ナトリウムは黄色\n- 事実B: 銅は青緑"


def test_pipeline_passes_research_to_writer_and_parses_lesson():
    llm = ScriptedLlm(replies=[RESEARCH_MEMO, _lesson_json()])
    planner = AdkLessonPlanner(llm)

    lesson, _sources = asyncio.run(planner.plan(lesson_id="a" * 32, topic="炎色反応", grade="中学生"))

    assert lesson.allowed and "炎色反応" in lesson.title
    researcher_req, writer_req = llm.requests
    # 生徒の入力は <topic> で囲まれ、データとして調査担当へ渡る
    assert "<topic>炎色反応</topic>" in str(researcher_req.contents)
    # 調査担当の出力が、執筆担当へ「ユーザーメッセージ」として渡る（学年もここ経由）
    assert "事実A" in str(writer_req.contents) and "学年: 中学生" in str(writer_req.contents)
    # 検索結果由来のテキストは、システム指示には入らない
    assert "事実A" not in _system_instruction(writer_req)


def test_pipeline_accepts_code_fenced_json():
    llm = ScriptedLlm(replies=[RESEARCH_MEMO, f"```json\n{_lesson_json()}\n```"])
    lesson, _ = asyncio.run(AdkLessonPlanner(llm).plan(lesson_id="b" * 32, topic="炎色反応", grade="中学生"))
    assert lesson.allowed


def test_pipeline_rejects_garbage_from_the_model():
    llm = ScriptedLlm(replies=[RESEARCH_MEMO, "これは JSON ではありません"])
    with pytest.raises(LessonRejected):
        asyncio.run(AdkLessonPlanner(llm).plan(lesson_id="c" * 32, topic="炎色反応", grade="中学生"))


def test_chat_agent_receives_lesson_context_in_instruction():
    lesson, _ = asyncio.run(MockLessonPlanner().plan(lesson_id="x", topic="光合成", grade="中学生"))
    llm = ScriptedLlm(replies=["葉の中の葉緑体で光を使っているんですよ。"])

    reply = asyncio.run(AdkChatResponder(llm).reply(lesson_id="d" * 32, message="どこで起きるの？", lesson=lesson))

    assert reply == "葉の中の葉緑体で光を使っているんですよ。"
    instruction = _system_instruction(llm.requests[0])
    assert lesson.title in instruction  # {lesson_context} が置換されている
    assert "{lesson_context}" not in instruction


def test_chat_session_keeps_history_across_turns():
    lesson, _ = asyncio.run(MockLessonPlanner().plan(lesson_id="x", topic="光合成", grade="中学生"))
    llm = ScriptedLlm(replies=["一つ目の答え。", "二つ目の答え。"])
    responder = AdkChatResponder(llm)

    async def two_turns():
        await responder.reply(lesson_id="e" * 32, message="最初の質問", lesson=lesson)
        return await responder.reply(lesson_id="e" * 32, message="次の質問", lesson=lesson)

    assert asyncio.run(two_turns()) == "二つ目の答え。"
    assert "最初の質問" in str(llm.requests[1].contents)  # 同じ授業の会話履歴が引き継がれる


def test_chat_answer_mode_changes_the_instruction():
    lesson, _ = asyncio.run(MockLessonPlanner().plan(lesson_id="x", topic="光合成", grade="中学生"))

    def instruction_for(mode: str, lesson_id: str) -> str:
        llm = ScriptedLlm(replies=["はい。"])
        asyncio.run(AdkChatResponder(llm).reply(lesson_id=lesson_id, message="なぜ？", lesson=lesson, mode=mode))
        return _system_instruction(llm.requests[0])

    think = instruction_for("think", "f" * 32)
    direct = instruction_for("direct", "g" * 32)
    assert "まず自分で考える" in think and "答えを先に言わない" in think
    assert "答えを先に言う" in direct and "まず自分で考える" not in direct
    assert "{answer_mode}" not in think + direct  # プレースホルダーが残らない
    assert "正確な答えをすぐに言う" in think  # 考えさせっぱなしにしない（家庭教師としての正確さ）
