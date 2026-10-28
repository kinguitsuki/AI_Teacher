"""API とエージェントの入出力スキーマ。

`Lesson` / `QuizItem` は Gemini の構造化出力（output_schema）にもなる。
Gemini が対応しない JSON Schema キーワード（minLength など）を避けるため、制約は付けず、
長さや整合性は `lesson_rules.sanitize_lesson` で後から検証する。
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .guard import clean_text

Grade = Literal["小学生", "中学生", "高校生"]


class Source(BaseModel):
    title: str
    url: str


class QuizItem(BaseModel):
    question: str
    choices: list[str]
    answer_index: int
    explanation: str


class Lesson(BaseModel):
    """授業設計エージェントの出力。"""

    allowed: bool  # 教育目的として扱ってよい話題か
    refusal_reason: str | None = None
    title: str
    intro: str  # 導入。「何が起きると思う？」と予想を問いかける。動画の生成待ちの間に話す
    explanation: str  # 映像を見たあとの解説
    key_points: list[str]
    quiz: list[QuizItem]
    video_prompt_en: str  # 動画生成用の英語プロンプト（Omni は英語が完全対応・他言語は未評価）


class LessonRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=200)
    grade: Grade = "中学生"

    @field_validator("topic")
    @classmethod
    def _clean_topic(cls, value: str) -> str:
        cleaned = clean_text(value)
        if len(cleaned) < 2:
            raise ValueError("topic is too short")
        return cleaned


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=300)

    @field_validator("message")
    @classmethod
    def _clean_message(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("message is empty")
        return cleaned


class ChatResponse(BaseModel):
    reply: str


class LessonView(BaseModel):
    id: str
    topic: str
    # planning: 設計中 / planned: 台本ができた（動画は生成中でもよい）/ ready: 完了 / refused: 扱えない話題 / failed: エラー
    status: Literal["planning", "planned", "ready", "refused", "failed"]
    video_status: Literal["pending", "generating", "ready", "skipped", "failed"]
    lesson: Lesson | None = None
    sources: list[Source] = []
    video_url: str | None = None
    mock: bool = False
    message: str | None = None


class AvatarSession(BaseModel):
    """フロントへ渡すアバターのセッション情報。API キーは含まない（短命のセッショントークンだけ）。"""

    mock: bool
    session_token: str | None = None
    session_id: str | None = None
    sandbox: bool = True
    max_session_seconds: int = 0
