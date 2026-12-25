"""API とエージェントの入出力スキーマ。

`Lesson` / `QuizItem` は Gemini の構造化出力（output_schema）にもなる。
Gemini が対応しない JSON Schema キーワード（minLength など）を避けるため、制約は付けず、
長さや整合性は `lesson_rules.sanitize_lesson` で後から検証する。
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .curriculum import UNIT_ID_PATTERN, Grade
from .guard import clean_text
from .mcp_sources import CONNECTOR_ID_PATTERN, ITEM_ID_PATTERN, MAX_QUERY_CHARS, clean_query


Purpose = Literal["lesson", "weakness", "practice"]  # lesson_rules.PURPOSES と同じ
UnitPurpose = Literal["lesson", "unit_test"]  # 教材 DB の単元から作れる目的。unit_test = その単元のテスト（自己学習）
ViewPurpose = Literal["lesson", "weakness", "practice", "unit_test"]  # 授業の表示・保存で扱う目的の全部
Env = Literal["local", "demo"]  # 授業を作る環境。local = この PC のモデル（無料）/ demo = 本番前のデモ（Gemini・Omni・HeyGen。キーなしならモック）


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
    video_prompt_en: str  # 動画生成用の英語プロンプト（Omni は英語が完全対応・他言語は未評価）。スライドの授業では空。映像の前半（15 秒）
    video_prompt_2_en: str = ""  # 映像の後半（15 秒）の英語プロンプト。前半のつづき。空なら、映像は 1 本だけ
    slides: list[Slide] = []  # スライドの授業（media = slides）だけ


class LessonRequest(BaseModel):
    """生徒が送れるのは、教材 DB にある単元の ID だけ（自由入力の文章は授業の入力に入らない）。"""

    unit_id: str = Field(pattern=UNIT_ID_PATTERN)
    purpose: UnitPurpose = "lesson"
    env: Env = "demo"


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


class McpConnectorView(BaseModel):
    """画面に見せる連携先。URL や認証情報は含めない。"""

    id: str
    name: str
    description: str


class McpSearchRequest(BaseModel):
    connector_id: str = Field(pattern=CONNECTOR_ID_PATTERN)
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)

    @field_validator("query")
    @classmethod
    def _clean_query(cls, value: str) -> str:
        cleaned = clean_query(value)
        if not cleaned:
            raise ValueError("query is empty")
        return cleaned


class McpItem(BaseModel):
    id: str  # サーバーが一時的に預かっている結果の ID。本文はここへ出さない
    title: str
    summary: str


class McpSearchResponse(BaseModel):
    items: list[McpItem]


class McpLessonRequest(BaseModel):
    """授業にできるのは、直前の検索で見つかった教材（結果の ID）だけ。教材の本文は画面から送れない。"""

    item_id: str = Field(pattern=ITEM_ID_PATTERN)
    media: Literal["video", "slides"] = "slides"
    purpose: Purpose = "lesson"
    env: Env = "demo"


NOTEBOOK_MAX_ITEMS = 5  # 1 回の補強授業に使う、間違えた問題の数（フロントの notebook.ts と同じ）


class NotebookItem(BaseModel):
    """間違いノートの 1 問。ブラウザに保存されたものが送られてくるので、外部のデータとして長さと形を検証する。"""

    question: str = Field(min_length=1, max_length=300)
    choices: list[str] = Field(min_length=2, max_length=6)
    answer_index: int = Field(ge=0, le=5)
    explanation: str = Field(default="", max_length=400)
    topic: str = Field(default="", max_length=80)

    @field_validator("question", "explanation", "topic")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean_text(value)

    @field_validator("choices")
    @classmethod
    def _clean_choices(cls, value: list[str]) -> list[str]:
        cleaned = [clean_text(c)[:120] for c in value]
        if any(not c for c in cleaned):
            raise ValueError("choice is empty")
        return cleaned

    @model_validator(mode="after")
    def _check(self) -> "NotebookItem":
        if not self.question:
            raise ValueError("question is empty")
        if self.answer_index >= len(self.choices):
            raise ValueError("answer_index is out of range")
        return self


class NotebookLessonRequest(BaseModel):
    """間違いノートから補強授業を作る。送れるのは、問題の文章だけ（授業の指示や出力形式は、サーバー側で決める）。"""

    items: list[NotebookItem] = Field(min_length=1, max_length=NOTEBOOK_MAX_ITEMS)
    media: Literal["video", "slides"] = "slides"
    env: Env = "demo"


class SavedLessonRequest(BaseModel):
    """お気に入りの授業を見返す。授業の内容はブラウザに保存されていたもので、外部のデータとして検証し直す（saved.prepare）。"""

    topic: str = Field(min_length=1, max_length=80)
    subject: str = Field(default="", max_length=40)
    grade: str = Field(default="", max_length=20)
    purpose: ViewPurpose = "lesson"
    media: Literal["video", "slides"] = "slides"
    references: list[str] = Field(default_factory=list, max_length=5)
    lesson: Lesson
    env: Env = "demo"

    @field_validator("topic", "subject", "grade")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean_text(value)

    @field_validator("references")
    @classmethod
    def _clean_references(cls, value: list[str]) -> list[str]:
        return [c for c in (clean_text(v)[:100] for v in value) if c]

    @model_validator(mode="after")
    def _check(self) -> "SavedLessonRequest":
        if not self.topic:
            raise ValueError("topic is empty")
        return self


class SpeechRequest(BaseModel):
    """先生の声にする文章。長い台本は、画面が 1 文ずつに分けて送る（費用と待ち時間を抑える）。"""

    text: str = Field(min_length=1, max_length=400)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("text is empty")
        return cleaned


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    mode: Literal["think", "direct"] = "direct"  # think: まず自分で考えてから教わる / direct: すぐ教えてもらう

    @field_validator("message")
    @classmethod
    def _clean_message(cls, value: str) -> str:
        cleaned = clean_text(value)
        if not cleaned:
            raise ValueError("message is empty")
        return cleaned


class ChatResponse(BaseModel):
    reply: str


class Clip(BaseModel):
    """事前に作った、口の同期つきの先生の動画。text と同じ台詞を読むときに、画面が再生する。"""

    text: str
    url: str


class LessonView(BaseModel):
    id: str
    topic: str
    subject: str = ""
    grade: str = ""
    purpose: ViewPurpose = "lesson"
    media: Literal["video", "slides"] = "video"  # 映像で見せるか、資料（スライド）で進めるか
    references: list[str] = []  # 授業づくりに使った教材（単元名）。どの教材をもとにしたかを見せる
    # planning: 設計中 / planned: 台本ができた（動画は生成中でもよい）/ ready: 完了 / refused: 扱えない話題 / failed: エラー
    status: Literal["planning", "planned", "ready", "refused", "failed"]
    video_status: Literal["pending", "generating", "ready", "skipped", "failed"]
    lesson: Lesson | None = None
    sources: list[Source] = []
    video_url: str | None = None
    video2_url: str | None = None  # 映像の後半。あれば、video_url のあとにつづけて再生する
    mock: bool = False
    demo_local_ai: bool = False
    message: str | None = None
    clips: list[Clip] = []  # ローカル環境で、動画ができている台詞


class EnvironmentView(BaseModel):
    """トップページの切り替えに出す環境。接続先の URL などは含めない。"""

    id: Env
    label: str
    description: str
    available: bool
    note: str | None = None  # 使えないときの理由


class AvatarSession(BaseModel):
    """フロントへ渡すアバターのセッション情報。API キーは含まない（短命のセッショントークンだけ）。"""

    mock: bool
    session_token: str | None = None
    session_id: str | None = None
    sandbox: bool = True
    max_session_seconds: int = 0


class AdminGenerateRequest(BaseModel):
    """管理画面から、単元の台本・映像・先生の映像・音声を、事前に作る。force なら作り直し、できてから、いまあるものと置き換える（失敗したら、いまあるものが残る）。"""

    targets: list[Literal["lesson", "video", "teacher_video", "speech"]] = Field(min_length=1, max_length=4)
    force: bool = False
    # 台本を作るときの授業の長さ（分）。資料の授業のスライドの枚数が決まる（5 分に 1 枚、3〜12 枚）。指定なしなら、単元の既定（3〜5 枚）
    minutes: int | None = Field(default=None, ge=5, le=60, multiple_of=5)
