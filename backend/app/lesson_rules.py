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
PURPOSES = ("lesson", "weakness", "practice", "unit_test")  # unit_test = 教材 DB の単元のテスト（自己学習）
QUIZ_LIMIT = {"lesson": 3, "weakness": 5, "practice": 8, "unit_test": 8}  # 目的ごとのクイズの上限（テストは問題数が多い）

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
    # 空の選択肢を落とすと番号がずれるので、元の番号を持ったまま選び、正解の番号を付け直す
    kept = [(i, _clip(c, 80)) for i, c in enumerate(item.choices) if c.strip()][:4]
    answer = next((new for new, (old, _) in enumerate(kept) if old == item.answer_index), None)
    if len(kept) < 2 or answer is None or not item.question.strip():
        return None
    return QuizItem(
        question=_clip(item.question, 200),
        choices=[c for _, c in kept],
        answer_index=answer,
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
            "refusal_reason": None,  # 扱える授業では使わない（長さの検査を通らない文章を、画面へ出さない）
            "title": _clip(lesson.title, 60),
            "intro": _clip(lesson.intro, 400),
            "explanation": _clip(explanation, 800),
            "key_points": [_clip(p, 120) for p in lesson.key_points if p.strip()][:5],
            "quiz": quiz,
            "video_prompt_en": _clip(lesson.video_prompt_en, 800) if media == "video" else "",
            "video_prompt_2_en": _clip(lesson.video_prompt_2_en, 800) if media == "video" else "",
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


# 先生の参照画像（運営者が置いた、本人の同意のある写真）を渡すときの指定。
# 通常の指定にある「実在の人物を出さない」「声を出さない」を、この 2 文に置き換える。
VIDEO_PROMPT_SUFFIX_WITH_TEACHER = (
    " Educational and age-appropriate. Single continuous shot with smooth, steady motion and clean, undistorted shapes."
    " Do not show any on-screen text, logos or brand names."
    " The teacher from the reference image appears on screen as the lesson's instructor, and keeps the same face, hair and suit."
    " The teacher looks at the camera and says one short, friendly sentence in Japanese about the topic,"
    " with a clear natural voice and natural lip movement, then continues the demonstration."
)


def build_video_prompt(lesson: Lesson, with_teacher: bool = False, part: int = 1) -> str:
    """part=1 が前半、part=2 が後半（つづき）。"""
    suffix = VIDEO_PROMPT_SUFFIX_WITH_TEACHER if with_teacher else VIDEO_PROMPT_SUFFIX
    body = lesson.video_prompt_2_en if part == 2 else lesson.video_prompt_en
    return body.strip() + suffix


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
        if re.search(r"[぀-ヿ一-鿿]", lesson.video_prompt_en + lesson.video_prompt_2_en):  # ひらがな・カタカナ・漢字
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


# 教材 1 件の上限。DB の教材（1,000 字まで）も MCP の教材（mcp_sources.MAX_TEXT_CHARS = 3,000 字まで）も入口で切ってあり、
# 間違いノートは 5 問を 1 件にまとめる（各項目の上限まで書くと約 8,000 字）。ここは、途中で切れないための最後の歯止め
MAX_MATERIAL_CHARS = 10_000

_DATA_TAG = re.compile(r"<(?=\s*/?\s*(?:topic|materials|scenario)\b)", re.IGNORECASE)


def as_data(text: str) -> str:
    """外部の文章に、こちらの囲みタグ（</materials> など）が書かれていても、囲みを抜け出せないようにする。

    「<」だけを全角にする。数式の「a < b」など、タグではないものは変えない。
    """
    return _DATA_TAG.sub("＜", text)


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
    message = json.dumps(header, ensure_ascii=False) + f"\n<topic>{as_data(topic)}</topic>"
    if materials:
        numbered = "\n".join(f"{i}. {_clip(as_data(text), MAX_MATERIAL_CHARS)}" for i, text in enumerate(materials, 1))
        message += f"\n<materials>\n{numbered}\n</materials>"
    if scenario is not None and scenario.text:
        message += f"\n<scenario>\n{_clip(as_data(scenario.text), 20_000)}\n</scenario>"
    return message


# ---- 管理画面の「事前に作る」ためのもの ----
TEACHER_PROMPT = (
    "The person in the reference image, a Japanese teacher, sits exactly as in the reference image,"
    " with the same face, hair, suit and the same background as the reference image."
    " He is explaining a lesson to students, speaking continuously and naturally in Japanese while looking at the camera."
    " Natural, clear lip movement while speaking, a calm friendly expression, soft blinks, small nods and a few gentle hand gestures."
    " Static camera and steady framing for the whole clip. The first and last moments are in the same relaxed pose, so the clip can loop smoothly."
    " Do not show any on-screen text, subtitles, logos or brand names."
)


def build_teacher_prompt() -> str:
    """先生の映像の英語プロンプト。自然に話している動きにする（台詞は指定できない。再生は無音で、声は音声合成。話している間だけ流す）。"""
    return TEACHER_PROMPT


SPEECH_SENTENCE_END = re.compile(r"(?<=[。！？!?\n])")
GREETING_TEXT = "こんにちは。"


def split_for_speech(text: str, max_length: int = 120) -> list[str]:
    """画面（frontend/src/speech.ts の splitForSpeech）と同じ分け方。同じ文を同じ区切りで合成して、キャッシュを共有する。"""
    sentences = [s.strip() for s in SPEECH_SENTENCE_END.split(text) if s.strip()]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        pieces = [sentence] if len(sentence) <= max_length else [sentence[i : i + max_length] for i in range(0, len(sentence), max_length)]
        for piece in pieces:
            if current and len(current) + len(piece) > max_length:
                chunks.append(current)
                current = ""
            current += piece
    if current:
        chunks.append(current)
    return chunks


def spoken_chunks(lesson: Lesson, media: str) -> list[str]:
    """授業の中で先生が声に出す文を、画面が合成を頼む区切りで返す（重複なし・順番どおり）。"""
    texts = [GREETING_TEXT, lesson.intro]
    texts += [s.narration for s in lesson.slides] if media == "slides" else [lesson.explanation]
    out: list[str] = []
    for text in texts:
        for chunk in split_for_speech(text):
            if chunk not in out:
                out.append(chunk)
    return out
