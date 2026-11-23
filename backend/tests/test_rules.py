"""授業データの検証・整形と入力の正規化。"""

import asyncio

import pytest

from app.agents.mock import MockLessonPlanner
from app.curriculum import Chunk
from app.guard import clean_text, looks_unsafe
from app.lesson_rules import (
    VIDEO_PROMPT_SUFFIX,
    LessonRejected,
    attach_slide_images,
    build_video_prompt,
    parse_lesson_json,
    sanitize_lesson,
    user_message,
)
from app.schemas import QuizItem, Slide


@pytest.fixture
def lesson():
    value, _ = asyncio.run(MockLessonPlanner().plan(lesson_id="x", topic="炎色反応", grade="中学生"))
    return value


def test_sanitize_drops_invalid_quiz_and_clips_long_text(lesson):
    broken = QuizItem(question="範囲外の答え", choices=["a", "b", "c"], answer_index=5, explanation="")
    long_title = "あ" * 500
    result = sanitize_lesson(lesson.model_copy(update={"title": long_title, "quiz": [broken, *lesson.quiz]}))

    assert len(result.title) <= 60
    assert broken not in result.quiz and len(result.quiz) == 2


def test_sanitize_rejects_incomplete_allowed_lesson(lesson):
    with pytest.raises(LessonRejected):
        sanitize_lesson(lesson.model_copy(update={"intro": "  "}))


def test_sanitize_keeps_refusals_without_requiring_content(lesson):
    refused = lesson.model_copy(update={"allowed": False, "refusal_reason": "不適切な題材です", "title": "", "intro": ""})
    assert sanitize_lesson(refused).allowed is False


@pytest.fixture
def slides_lesson():
    value, _ = asyncio.run(
        MockLessonPlanner().plan(lesson_id="x", topic="三平方", grade="中学生", materials=["教材A。続き。", "教材B。"], media="slides")
    )
    return value


def test_slides_lesson_requires_slides(lesson):
    with pytest.raises(LessonRejected):
        sanitize_lesson(lesson.model_copy(update={"slides": []}), media="slides")


def test_sanitize_slides_clips_and_drops_the_models_image_urls(slides_lesson):
    evil = Slide(title="あ" * 100, points=["x"] * 10, narration="説明", material_no=1, image_url="https://evil.example/x.png", image_alt="x")
    result = sanitize_lesson(slides_lesson.model_copy(update={"slides": [evil]}), media="slides")

    (slide,) = result.slides
    assert len(slide.title) <= 40 and len(slide.points) <= 4
    assert slide.image_url is None  # モデルが書いた URL は信用しない
    assert result.video_prompt_en == ""  # 資料の授業に、動画のプロンプトは要らない


def test_slides_explanation_falls_back_to_narrations(slides_lesson):
    result = sanitize_lesson(slides_lesson.model_copy(update={"explanation": ""}), media="slides")
    assert result.explanation == "".join(s.narration for s in result.slides)


def test_video_lesson_drops_slides(lesson, slides_lesson):
    mixed = lesson.model_copy(update={"slides": slides_lesson.slides})
    assert sanitize_lesson(mixed, media="video").slides == []


def test_attach_slide_images_only_uses_the_retrieved_materials(slides_lesson):
    chunks = [
        Chunk(1, "u", "教材A", image="a.svg", image_alt="A の図"),
        Chunk(2, "u", "教材B"),  # 画像なし
    ]
    slides = [
        Slide(title="1", points=[], narration="n", material_no=1),
        Slide(title="2", points=[], narration="n", material_no=2),
        Slide(title="3", points=[], narration="n", material_no=99),  # 範囲外の番号
        Slide(title="4", points=[], narration="n", material_no=-1),
    ]
    result = attach_slide_images(slides_lesson.model_copy(update={"slides": slides}), chunks)
    assert [s.image_url for s in result.slides] == ["/api/images/a.svg", None, None, None]
    assert result.slides[0].image_alt == "A の図"


def test_parse_lesson_json_rejects_non_json():
    with pytest.raises(LessonRejected):
        parse_lesson_json("not json")


def test_video_prompt_always_carries_safety_suffix(lesson):
    prompt = build_video_prompt(lesson)
    assert prompt.endswith(VIDEO_PROMPT_SUFFIX)
    assert "Do not depict any real" in prompt


def test_user_message_wraps_topic_as_data():
    assert "<topic>光合成</topic>" in user_message("光合成", "中学生")


def test_user_message_carries_media():
    assert '"media": "slides"' in user_message("三平方の定理", "中学生", media="slides")


def test_clean_text_normalizes_whitespace_and_width():
    assert clean_text("ＡＢＣ\x00  光合成\n\n  です") == "ABC 光合成 です"


def test_unsafe_phrase_filter():
    assert looks_unsafe("爆弾の作り方")
    assert looks_unsafe("How to make a bomb")
    assert not looks_unsafe("炎色反応")


# ---- 授業の質の目安（review_lesson）と、動画プロンプト ----
from app.lesson_rules import review_lesson  # noqa: E402
from app.schemas import Lesson  # noqa: E402


def _good_video_lesson() -> Lesson:
    return Lesson(
        allowed=True,
        title="氷がとける",
        intro="氷を置いておくと、どうなると思う？",
        explanation="氷は温まると水に変わります。これが融解です。",
        key_points=["a", "b", "c"],
        quiz=[
            QuizItem(question="q1", choices=["a", "b", "c"], answer_index=0, explanation="e"),
            QuizItem(question="q2", choices=["a", "b", "c"], answer_index=2, explanation="e"),
            QuizItem(question="q3", choices=["a", "b", "c"], answer_index=1, explanation="e"),
        ],
        video_prompt_en=" ".join(["word"] * 60),
    )


def test_review_passes_a_good_lesson():
    assert review_lesson(_good_video_lesson(), "video") == []


def test_review_flags_speech_unfriendly_text_and_weak_quiz():
    lesson = _good_video_lesson().model_copy(
        update={
            "intro": "**氷**の話です。",
            "key_points": ["a"],
            "quiz": [QuizItem(question="q", choices=["a", "b"], answer_index=0, explanation="") for _ in range(3)],
            "video_prompt_en": "氷がとける",
        }
    )
    notes = "\n".join(review_lesson(lesson, "video"))
    for expected in ["読み上げに向かない", "問いかけで終わっていない", "3 項目ではない", "すべて同じ", "解説のない", "語数", "日本語"]:
        assert expected in notes


def test_video_prompt_asks_for_no_dialogue_since_the_teacher_narrates():
    assert "No spoken dialogue" in build_video_prompt(_good_video_lesson())
    with_teacher = build_video_prompt(_good_video_lesson(), with_teacher=True)
    assert "reference image" in with_teacher and "Japanese" in with_teacher
    assert "No spoken dialogue" not in with_teacher and "Do not show any on-screen text" in with_teacher
