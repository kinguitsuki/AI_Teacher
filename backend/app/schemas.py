"""API とエージェントの入出力スキーマ。

`Lesson` / `QuizItem` は Gemini の構造化出力（output_schema）にもなる。
Gemini が対応しない JSON Schema キーワード（minLength など）を避けるため、制約は付けず、
長さや整合性は `lesson_rules.sanitize_lesson` で後から検証する。
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .curriculum import UNIT_ID_PATTERN, Grade
from .guard import clean_text


class Source(BaseModel):
    title: str
    url: str


class QuizItem(BaseModel):
    question: str
    choices: list[str]
    answer_index: int
    explanation: str


class Slide(BaseModel):
    """スライド 1 枚。先生が narration を話しながら、画面に title と points を出す。"""

    title: str
    points: list[str]  # 画面に出すまとめ。短い箇条書き
    narration: str  # 先生が声に出す説明（話し言葉）
    material_no: int = 0  # この説明の元にした教材の番号（<materials> の 1 始まり）。0 は「なし」
    # 以下はモデルの出力ではなく、バックエンドが教材 DB から決めて上書きする（モデルが URL を作れないように）
    image_url: str | None = None
    image_alt: str | None = None


class Lesson(BaseModel):
    """授業設計エージェントの出力。"""

    allowed: bool  # 教育目的として扱ってよい話題か
    refusal_reason: str | None = None
    title: str
    intro: str  # 導入。「何が起きると思う？」と予想を問いかける。動画の生成待ちの間に話す
    explanation: str  # 映像を見たあとの解説（スライドの授業では、全体の要約。質問応答の文脈にも使う）
    key_points: list[str]
    quiz: list[QuizItem]
    video_prompt_en: str  # 動画生成用の英語プロンプト（Omni は英語が完全対応・他言語は未評価）。スライドの授業では空
    slides: list[Slide] = []  # スライドの授業（media = slides）だけ


class LessonRequest(BaseModel):
    """生徒が送れるのは、教材 DB にある単元の ID だけ（自由入力の文章は授業の入力に入らない）。"""

    unit_id: str = Field(pattern=UNIT_ID_PATTERN)


class CurriculumUnit(BaseModel):
    id: str
    grade: Grade
    title: str
    summary: str
    media: Literal["video", "slides"]


class CurriculumSubject(BaseModel):
    subject: str
    units: list[CurriculumUnit]


class CurriculumView(BaseModel):
    subjects: list[CurriculumSubject]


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
    subject: str = ""
    grade: str = ""
    media: Literal["video", "slides"] = "video"  # 映像で見せるか、資料（スライド）で進めるか
    references: list[str] = []  # 授業づくりに使った教材（単元名）。どの教材をもとにしたかを見せる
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
