"""授業の目的（ふつうの授業 / 弱点の補強授業 / 対策テスト）のテスト。"""

import pytest
from conftest import make_settings, wait_for_lesson
from fastapi.testclient import TestClient

from app.agents.mock import MockLessonPlanner
from app.lesson_rules import sanitize_lesson, user_message
from app.main import create_app
from app.schemas import Lesson, QuizItem, Slide

ANSWER_SHEET = "第1問 分数のたし算\n× 1/2 + 1/3 = 2/5 と答えた\n\n第2問 約分\n○ 正解"


class _Capture(MockLessonPlanner):
    def __init__(self):
        self.calls = []

    async def plan(self, **kwargs):
        self.calls.append(kwargs)
        return await super().plan(**kwargs)


def _original(client, purpose=None):
    data = {"media": "slides"}
    if purpose:
        data["purpose"] = purpose
    return client.post("/api/original-lessons", files={"file": ("答案.txt", ANSWER_SHEET.encode(), "text/plain")}, data=data)


def test_user_message_marks_the_purpose_only_when_not_a_plain_lesson():
    assert '"purpose": "weakness"' in user_message("t", "指定なし", purpose="weakness")
    assert "purpose" not in user_message("t", "指定なし")
    assert "purpose" not in user_message("t", "指定なし", purpose="lesson")


def test_quiz_limit_depends_on_purpose():
    quiz = [QuizItem(question=f"q{i}", choices=["a", "b"], answer_index=0, explanation="e") for i in range(12)]
    slides = [Slide(title="t", points=["p"], narration="n")]
    lesson = Lesson(allowed=True, title="t", intro="i", explanation="e", key_points=[], quiz=quiz, video_prompt_en="", slides=slides)
    counts = {p: len(sanitize_lesson(lesson, "slides", None, p).quiz) for p in ("lesson", "weakness", "practice")}
    assert counts == {"lesson": 3, "weakness": 5, "practice": 8}


@pytest.mark.parametrize("purpose,quiz_count", [(None, 2), ("lesson", 2), ("weakness", 4), ("practice", 8)])
def test_original_lesson_passes_purpose_to_planner_and_view(purpose, quiz_count):
    planner = _Capture()
    with TestClient(create_app(make_settings(), planner=planner)) as c:
        view = wait_for_lesson(c, _original(c, purpose).json()["id"])
    assert planner.calls[0]["purpose"] == (purpose or "lesson")
    assert view["purpose"] == (purpose or "lesson") and len(view["lesson"]["quiz"]) == quiz_count


def test_unknown_purpose_is_rejected():
    with TestClient(create_app(make_settings())) as c:
        assert _original(c, "hack").status_code == 422
        item = c.post("/api/mcp/search", json={"connector_id": "demo-library", "query": "雇用"}).json()["items"][0]
        assert c.post("/api/mcp-lessons", json={"item_id": item["id"], "purpose": "hack"}).status_code == 422


def test_mcp_lesson_can_be_a_practice_test():
    planner = _Capture()
    with TestClient(create_app(make_settings(), planner=planner)) as c:
        item = c.post("/api/mcp/search", json={"connector_id": "demo-library", "query": "雇用"}).json()["items"][0]
        body = c.post("/api/mcp-lessons", json={"item_id": item["id"], "purpose": "practice"}).json()
        view = wait_for_lesson(c, body["id"])
    assert planner.calls[0]["purpose"] == "practice" and len(view["lesson"]["quiz"]) == 8
