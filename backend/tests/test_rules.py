"""授業データの検証・整形と入力の正規化。"""

import asyncio

import pytest

from app.agents.mock import MockLessonPlanner
from app.guard import clean_text, looks_unsafe
from app.lesson_rules import (
    VIDEO_PROMPT_SUFFIX,
    LessonRejected,
    build_video_prompt,
    parse_lesson_json,
    sanitize_lesson,
    user_message,
)
from app.schemas import QuizItem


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


def test_parse_lesson_json_rejects_non_json():
    with pytest.raises(LessonRejected):
        parse_lesson_json("not json")


def test_video_prompt_always_carries_safety_suffix(lesson):
    prompt = build_video_prompt(lesson)
    assert prompt.endswith(VIDEO_PROMPT_SUFFIX)
    assert "Do not depict any real" in prompt


def test_user_message_wraps_topic_as_data():
    assert "<topic>光合成</topic>" in user_message("光合成", "中学生")


def test_clean_text_normalizes_whitespace_and_width():
    assert clean_text("ＡＢＣ\x00  光合成\n\n  です") == "ABC 光合成 です"


def test_unsafe_phrase_filter():
    assert looks_unsafe("爆弾の作り方")
    assert looks_unsafe("How to make a bomb")
    assert not looks_unsafe("炎色反応")
