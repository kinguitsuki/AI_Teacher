"""オリジナルの授業の長さ（5 分刻み・最大 60 分）のテスト。"""

import pytest
from conftest import make_settings, wait_for_lesson
from fastapi.testclient import TestClient

from app.agents.mock import MockLessonPlanner
from app.lesson_rules import slide_limit, user_message
from app.main import create_app
from app.schemas import Lesson, Slide
from app.lesson_rules import sanitize_lesson

TEN_SCENES = "\n\n".join(f"場面{i}\n{i}番目の場面の説明です。大切な点を話します。" for i in range(1, 11))


class _Capture(MockLessonPlanner):
    def __init__(self):
        self.calls = []

    async def plan(self, **kwargs):
        self.calls.append(kwargs)
        return await super().plan(**kwargs)


def _post(client, minutes=None, text=TEN_SCENES):
    data = {"media": "slides"}
    if minutes is not None:
        data["minutes"] = str(minutes)
    return client.post("/api/original-lessons", files={"file": ("plan.txt", text.encode(), "text/plain")}, data=data)


@pytest.mark.parametrize("minutes,expected", [(None, 6), (5, 3), (15, 3), (30, 6), (45, 9), (60, 12)])
def test_slide_limit_follows_minutes(minutes, expected):
    assert slide_limit(minutes) == expected


def test_user_message_carries_minutes_only_when_given():
    assert '"minutes": 45' in user_message("t", "指定なし", minutes=45)
    assert "minutes" not in user_message("t", "指定なし")


def test_sanitize_keeps_more_slides_for_longer_lessons():
    slides = [Slide(title=f"s{i}", points=["p"], narration="あ" * 600) for i in range(20)]
    lesson = Lesson(allowed=True, title="t", intro="i", explanation="e", key_points=[], quiz=[], video_prompt_en="", slides=slides)
    default = sanitize_lesson(lesson, "slides")
    long = sanitize_lesson(lesson, "slides", 60)
    assert len(default.slides) == 6 and len(long.slides) == 12
    assert len(default.slides[0].narration) <= 400 and len(long.slides[0].narration) > 400


def test_minutes_reach_the_planner_and_set_slide_count():
    planner = _Capture()
    with TestClient(create_app(make_settings(), planner=planner)) as c:
        short = wait_for_lesson(c, _post(c, 15).json()["id"])
        long = wait_for_lesson(c, _post(c, 60).json()["id"])
        unset = wait_for_lesson(c, _post(c).json()["id"])
    assert [call["minutes"] for call in planner.calls] == [15, 60, None]
    assert len(short["lesson"]["slides"]) == 3 and len(long["lesson"]["slides"]) == 10 and len(unset["lesson"]["slides"]) == 6


@pytest.mark.parametrize("bad", [0, 4, 7, 65, 120, -5])
def test_minutes_must_be_five_minute_steps_up_to_sixty(bad):
    with TestClient(create_app(make_settings())) as c:
        assert _post(c, bad).status_code == 422
    with TestClient(create_app(make_settings())) as c:
        assert _post(c, "abc").status_code == 422
