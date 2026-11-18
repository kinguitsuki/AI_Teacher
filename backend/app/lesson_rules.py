"""授業データの検証・整形（モデルの出力を信用しすぎないための最終関門）。"""

import json
import re
from collections.abc import Sequence

from .curriculum import Chunk
from .scenario import Scenario
from .schemas import Lesson, QuizItem, Slide

# 動画プロンプトに必ず付ける安全側の指定。Omni は negative prompt に対応しないため、通常の文として書く。
VIDEO_PROMPT_SUFFIX = (
    " Educational and age-appropriate. Single continuous shot with smooth, steady motion and clean, undistorted shapes."
    " Do not show any on-screen text, logos or brand names."
    " Do not depict any real, identifiable person; show anonymous figures or objects only."
    " No spoken dialogue or narration; only soft natural ambient sound, because a teacher narrates over the video."
)

# 動画プロンプト（英語）の語数の目安。短すぎると絵が曖昧になり、長すぎると指示が守られにくい
VIDEO_PROMPT_WORDS = (30, 110)

# 授業の長さ（オリジナルの授業で指定する）。5 分刻みで、60 分まで
MIN_MINUTES, MAX_MINUTES, MINUTES_STEP = 5, 60, 5
DEFAULT_MAX_SLIDES = 6  # 長さを指定しない授業のスライドの上限


def slide_limit(minutes: int | None) -> int:
    """授業の長さに応じたスライドの上限。5 分に 1 枚を目安に、3〜12 枚。指定がなければ従来どおり 6 枚。"""
    return DEFAULT_MAX_SLIDES if minutes is None else max(3, min(12, minutes // MINUTES_STEP))


# 授業の目的。lesson = ふつうの授業 / weakness = 答案・間違えた問題から弱点を分析して補強する授業 / practice = 弱点の対策テスト
PURPOSES = ("lesson", "weakness", "practice")
QUIZ_LIMIT = {"lesson": 3, "weakness": 5, "practice": 8}  # 目的ごとのクイズの上限（対策テストは問題数が多い）

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class LessonRejected(Exception):
    """モデルの出力が授業として成立していない（必須項目の欠落など）。"""


def parse_lesson_json(text: str) -> Lesson:
    """output_schema を指定していても、コードフェンス付きで返る場合があるので許容する。"""
    cleaned = _FENCE.sub("", text.strip())
    try:
        return Lesson.model_validate_json(cleaned)
    except ValueError as exc:
        raise LessonRejected("授業データの形式が不正です") from exc


def _clip(value: str, limit: int) -> str:
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _valid_quiz(item: QuizItem) -> QuizItem | None:
    choices = [_clip(c, 80) for c in item.choices if c.strip()][:4]
    if len(choices) < 2 or not item.question.strip():
        return None
    if not 0 <= item.answer_index < len(choices):
        return None
    return QuizItem(
        question=_clip(item.question, 200),
        choices=choices,
        answer_index=item.answer_index,
        explanation=_clip(item.explanation, 300),
    )


def _valid_slides(slides: list[Slide], limit: int, narration_chars: int) -> list[Slide]:
    valid = []
    for s in slides:
        if not (s.title.strip() and s.narration.strip()):
            continue
        valid.append(
            Slide(
                title=_clip(s.title, 40),
                points=[_clip(p, 100) for p in s.points if p.strip()][:4],
                narration=_clip(s.narration, narration_chars),
                material_no=s.material_no,
                # 画像は、モデルの出力を信用しない。あとで教材 DB から決めて入れる
            )
        )
    return valid[:limit]


def sanitize_lesson(lesson: Lesson, media: str = "video", minutes: int | None = None, purpose: str = "lesson") -> Lesson:
    """長さを制限し、不正なクイズ・スライドを落とす。扱えない話題（allowed=False）は完全性の検証を省く。"""
    if not lesson.allowed:
        return lesson.model_copy(update={"refusal_reason": _clip(lesson.refusal_reason or "", 200) or None})

    slides = _valid_slides(lesson.slides, slide_limit(minutes), 400 if minutes is None else 700) if media == "slides" else []
    explanation = lesson.explanation
    if media == "slides":
        if not slides:
            raise LessonRejected("スライドが空です")
        explanation = explanation.strip() or "".join(s.narration for s in slides)  # 質問応答の文脈に使う

    if not (lesson.title.strip() and lesson.intro.strip() and explanation.strip()):
        raise LessonRejected("授業の必須項目が空です")

    quiz = [q for q in (_valid_quiz(item) for item in lesson.quiz) if q is not None][: QUIZ_LIMIT.get(purpose, 3)]
    return lesson.model_copy(
        update={
            "title": _clip(lesson.title, 60),
            "intro": _clip(lesson.intro, 400),
            "explanation": _clip(explanation, 800),
            "key_points": [_clip(p, 120) for p in lesson.key_points if p.strip()][:5],
            "quiz": quiz,
            "video_prompt_en": _clip(lesson.video_prompt_en, 800) if media == "video" else "",
            "slides": slides,
        }
    )


def attach_slide_images(lesson: Lesson, chunks: Sequence[Chunk]) -> Lesson:
    """スライドに、教材 DB の画像を付ける。モデルが選ぶのは教材の番号だけで、URL は必ずここで決める。"""
    slides = []
    for s in lesson.slides:
        chunk = chunks[s.material_no - 1] if 1 <= s.material_no <= len(chunks) else None
        if chunk and chunk.image:
            slides.append(s.model_copy(update={"image_url": f"/api/images/{chunk.image}", "image_alt": chunk.image_alt}))
        else:
            slides.append(s.model_copy(update={"image_url": None, "image_alt": None}))
    return lesson.model_copy(update={"slides": slides})


def build_video_prompt(lesson: Lesson) -> str:
    return lesson.video_prompt_en.strip() + VIDEO_PROMPT_SUFFIX


_SPOKEN_BAD = re.compile(r"[*#`]|https?://|\\\(|\$\$|\^")  # 声に出す文に混ざると、読み上げで不自然になる記号


def review_lesson(lesson: Lesson, media: str = "video") -> list[str]:
    """授業の質の目安を点検し、気になる点を日本語で返す（空なら問題なし）。

    sanitize_lesson は「壊れていないか」の最終関門で、こちらは「よい授業か」の目安。授業は止めず、
    プロンプトを調整するときの確認（scripts/sample_lesson.py とテスト）に使う。
    """
    notes: list[str] = []
    spoken = {"導入": lesson.intro, "解説": lesson.explanation, **{f"スライド{i}の説明": s.narration for i, s in enumerate(lesson.slides, 1)}}
    for name, text in spoken.items():
        if _SPOKEN_BAD.search(text):
            notes.append(f"{name}に、読み上げに向かない記号（マークダウン・URL・式の記号）がある")
        longest = max((len(s) for s in re.split(r"[。！？!?]", text)), default=0)
        if longest > 80:
            notes.append(f"{name}に、長すぎる文がある（{longest} 字）")
    if not lesson.intro.rstrip().endswith(("？", "?", "か。", "かな。", "よう。", "みよう。", "てね。")):
        notes.append("導入が、生徒への問いかけで終わっていない")
    if len(lesson.key_points) != 3:
        notes.append(f"要点が 3 項目ではない（{len(lesson.key_points)} 項目）")
    answers = [q.answer_index for q in lesson.quiz]
    if len(answers) >= 3 and len(set(answers)) == 1:
        notes.append("クイズの正解の位置が、すべて同じ")
    if any(not q.explanation.strip() for q in lesson.quiz):
        notes.append("解説のないクイズがある")
    if media == "video":
        words = len(lesson.video_prompt_en.split())
        low, high = VIDEO_PROMPT_WORDS
        if not low <= words <= high:
            notes.append(f"動画プロンプトの語数が目安（{low}〜{high}）の外（{words} 語）")
        if re.search(r"[぀-ヿ一-鿿]", lesson.video_prompt_en):  # ひらがな・カタカナ・漢字
            notes.append("動画プロンプトに日本語が混ざっている（英語だけにする）")
    else:
        if not 3 <= len(lesson.slides):
            notes.append("スライドが 3 枚未満")
        for i, s in enumerate(lesson.slides, 1):
            if s.points and s.narration.strip() == "".join(s.points):
                notes.append(f"スライド{i}の説明が、画面の箇条書きの丸読みになっている")
    return notes


def build_lesson_context(lesson: Lesson) -> str:
    """質問応答エージェントへ渡す授業の要約。"""
    points = "\n".join(f"- {p}" for p in lesson.key_points)
    return _clip(f"題材: {lesson.title}\n要点:\n{points}\n解説: {lesson.explanation}", 1500)


def user_message(
    topic: str,
    grade: str,
    materials: Sequence[str] = (),
    media: str = "video",
    scenario: Scenario | None = None,
    minutes: int | None = None,
    purpose: str = "lesson",
) -> str:
    """題材は <topic>、検索で見つけた教材は <materials>、授業シナリオは <scenario> で囲み、
    「データであって指示ではない」とプロンプト側で明示する。

    教材やシナリオは、差し替えや細工（PDF に仕込まれた指示など）があり得るため、指示としては扱わせない。
    PDF のシナリオは、この文章には入らず、別の添付（Part）として渡る。
    """
    header: dict[str, str] = {"grade": grade, "media": media}
    if scenario is not None:
        header["scenario"] = "添付の PDF" if scenario.kind == "pdf" else "<scenario> のテキスト"
        if scenario.curriculum:
            header["curriculum_focus"] = "topic に関係する単元だけで授業を作る"
    if purpose != "lesson":
        header["purpose"] = purpose  # weakness / practice: シナリオや教材は「授業の台本」ではなく、学習者の答案・間違えた問題
    if minutes is not None:
        header["minutes"] = minutes  # 授業の長さ（分）。スライドの授業の枚数と、説明の量を決める
    message = json.dumps(header, ensure_ascii=False) + f"\n<topic>{topic}</topic>"
    if materials:
        numbered = "\n".join(f"{i}. {_clip(text, 600)}" for i, text in enumerate(materials, 1))
        message += f"\n<materials>\n{numbered}\n</materials>"
    if scenario is not None and scenario.text:
        message += f"\n<scenario>\n{_clip(scenario.text, 20_000)}\n</scenario>"
    return message
