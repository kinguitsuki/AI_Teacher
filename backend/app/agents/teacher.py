"""ADK エージェントの定義と、アプリ側から使うためのアダプター。

構成:
  授業づくり: Workflow[ START -> researcher(google_search) -> lesson_writer(output_schema=Lesson) ]
  生徒との対話: chat_teacher(google_search)

調査と構造化出力を 2 段に分けているのは、組み込みツール（google_search）と output_schema を
同じエージェントに同居させると、ツールが無効になる制約を避けるため。
ADK 2.x では SequentialAgent が非推奨のため、後継の Workflow（グラフ型）を使う。
Workflow では前段の出力が後段へ「ユーザーメッセージ」として渡る（元の入力は渡らない）。
そのため researcher に題材と学年を書き写させ、検索結果由来のテキストがシステム指示に入らないようにしている。
"""

from collections.abc import Sequence
from typing import Protocol

from google.adk import Agent, Workflow
from google.adk.models import BaseLlm
from google.adk.tools import google_search

from pydantic import ValidationError

from ..lesson_rules import LessonRejected, build_lesson_context, parse_lesson_json, user_message
from ..scenario import Scenario
from ..schemas import Lesson, Source
from .prompts import ANSWER_MODES, CHAT_INSTRUCTION, LESSON_WRITER_INSTRUCTION, RESEARCH_INSTRUCTION
from .runtime import AgentRuntime

ModelLike = str | BaseLlm  # 本番はモデル名、テストでは偽モデルを渡す


class LessonPlanner(Protocol):
    async def plan(
        self,
        *,
        lesson_id: str,
        topic: str,
        grade: str,
        materials: Sequence[str] = (),
        media: str = "video",
        scenario: Scenario | None = None,
        minutes: int | None = None,
        purpose: str = "lesson",
    ) -> tuple[Lesson, list[Source]]: ...


class ChatResponder(Protocol):
    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson, mode: str = "direct") -> str: ...

    async def forget(self, lesson_id: str) -> None:
        """授業を捨てるときに、その会話の履歴も消す。"""


def build_lesson_pipeline(model: ModelLike) -> Workflow:
    researcher = Agent(
        name="researcher",
        model=model,
        description="題材を Google 検索で調べ、授業に必要な事実をまとめる",
        instruction=RESEARCH_INSTRUCTION,
        tools=[google_search],
    )
    writer = Agent(
        name="lesson_writer",
        model=model,
        description="調査メモから授業 1 回分を構造化して出力する",
        instruction=LESSON_WRITER_INSTRUCTION,
        output_schema=Lesson,
    )
    return Workflow(name="lesson_pipeline", edges=[("START", researcher, writer)])


def build_chat_agent(model: ModelLike) -> Agent:
    return Agent(
        name="chat_teacher",
        model=model,
        description="授業の内容をもとに生徒の質問へ答える",
        instruction=CHAT_INSTRUCTION,
        tools=[google_search],
    )


class AdkLessonPlanner:
    def __init__(self, model: ModelLike, timeout: float = 120) -> None:
        self._runtime = AgentRuntime(build_lesson_pipeline(model), app_name="ai_teacher_lessons")
        self._timeout = timeout

    async def plan(
        self,
        *,
        lesson_id: str,
        topic: str,
        grade: str,
        materials: Sequence[str] = (),
        media: str = "video",
        scenario: Scenario | None = None,
        minutes: int | None = None,
        purpose: str = "lesson",
    ) -> tuple[Lesson, list[Source]]:
        # PDF のシナリオは、解析せずに Gemini へそのまま添付する。授業設計のセッションは、終わったら消す
        # （教員の資料を、メモリに残さない）
        attachments = [(scenario.data, scenario.mime)] if scenario and scenario.data and scenario.mime else []
        try:
            result = await self._runtime.ask(
                session_id=lesson_id,
                text=user_message(topic, grade, materials, media, scenario, minutes, purpose),
                timeout=self._timeout,
                attachments=attachments,
                forget=True,
            )
        except ValidationError as exc:
            # Workflow が output_schema を検証して投げる。設定ミス（ValueError 全般）を隠さないよう、この型だけ変換する
            raise LessonRejected("授業データの形式が不正です") from exc
        return parse_lesson_json(result.text), result.sources


class AdkChatResponder:
    def __init__(self, model: ModelLike, timeout: float = 60, max_turns: int = 10) -> None:
        self._runtime = AgentRuntime(build_chat_agent(model), app_name="ai_teacher_chat", max_turns=max_turns)
        self._timeout = timeout

    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson, mode: str = "direct") -> str:
        result = await self._runtime.ask(
            session_id=lesson_id,
            text=message,
            state={"lesson_context": build_lesson_context(lesson), "answer_mode": ANSWER_MODES.get(mode, ANSWER_MODES["direct"])},
            timeout=self._timeout,
        )
        return result.text.strip()

    async def forget(self, lesson_id: str) -> None:
        await self._runtime.forget(lesson_id)
