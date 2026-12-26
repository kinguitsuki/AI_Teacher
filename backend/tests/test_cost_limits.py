"""課金される外部 API（授業の設計・HeyGen）の 1 日の上限と、台本を保存できないときの続行。外部へは出ない。"""

import asyncio
from datetime import date, timedelta

import pytest
from conftest import make_settings, wait_for_lesson
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_services import CountingPlanner, FakeGenerator, real_mode_client

from app import budget as budget_module
from app.agents.mock import MockChatResponder, MockLessonPlanner
from app.budget import DailyBudget
from app.config import Settings
from app.main import create_app
from app.schemas import AvatarSession
from app.services.heygen import HeyGenError
from app.services.library import Library

VIDEO_UNIT = "sci-flame-reaction"
AUTH = {"Authorization": "Bearer s3cret"}


def slide_units(c) -> list[str]:
    return [u.id for u in c.app.state.services.curriculum.units() if u.media == "slides"]


def create(c, unit_id: str, **body):
    return c.post("/api/lessons", json={"unit_id": unit_id, **body})


def finish(c, unit_id: str, **body) -> dict:
    return wait_for_lesson(c, create(c, unit_id, **body).json()["id"])


# ---------- 台本の保存の失敗 ----------
def test_lesson_save_error_does_not_fail_the_lesson(tmp_path, monkeypatch, caplog):
    """台本は作れたのに保管庫へ保存できない（ディスクの空き不足など）とき、授業は映像も含めて続く。"""

    def disk_full(self, unit_id, saved):
        raise OSError("disk full")

    monkeypatch.setattr(Library, "save_lesson", disk_full)
    planner = CountingPlanner()
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), planner, library_dir=str(tmp_path / "lib")) as c:
        body = finish(c, VIDEO_UNIT)
        assert c.app.state.services.store.library.file("video", VIDEO_UNIT) is None  # 台本の無い映像を、保管庫に残さない
        again = finish(c, VIDEO_UNIT)
    assert body["status"] == "ready" and body["video_status"] == "ready" and body["lesson"] is not None
    assert "disk full" in caplog.text and not body["message"]  # 詳細はログだけに残す
    assert again["status"] == "ready" and planner.calls == 2  # 保管できていないので、次は作り直す


# ---------- 授業の設計の上限 ----------
def test_daily_lesson_limit_returns_429(tmp_path, monkeypatch):
    planner = CountingPlanner()
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), planner, max_lessons_per_day=1) as c:
        first, second = slide_units(c)[:2]
        lesson = finish(c, first)
        refused = create(c, second)
        assert lesson["status"] == "ready"
        assert refused.status_code == 429 and "授業の作成の上限" in refused.json()["detail"]
        assert c.get(f"/api/lessons/{lesson['id']}").status_code == 200  # 作ってある授業は、そのまま受けられる
    assert planner.calls == 1


def test_lesson_limit_covers_every_way_to_create_a_lesson(tmp_path, monkeypatch):
    item = {"question": "1/2 + 1/3 は？", "choices": ["2/5", "5/6"], "answer_index": 1, "chosen_index": 0, "topic": "分数"}
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), max_lessons_per_day=0) as c:
        notebook = c.post("/api/notebook-lessons", json={"items": [item], "media": "slides"})
        original = c.post("/api/original-lessons", files={"file": ("plan.md", "# 光合成\n\n葉で起きること".encode())})
    assert [notebook.status_code, original.status_code] == [429, 429]


def test_refused_request_does_not_push_out_an_existing_lesson(tmp_path, monkeypatch):
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), max_lessons_per_day=1, max_stored_lessons=1) as c:
        first, second = slide_units(c)[:2]
        lesson = finish(c, first)
        assert create(c, second).status_code == 429
        assert c.get(f"/api/lessons/{lesson['id']}").status_code == 200


def test_stored_script_does_not_use_the_lesson_limit(tmp_path, monkeypatch):
    planner = CountingPlanner()
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), planner, library_dir=str(tmp_path / "lib"), max_lessons_per_day=1) as c:
        library = c.app.state.services.store.library
        finish(c, VIDEO_UNIT)
        assert finish(c, VIDEO_UNIT)["status"] == "ready"  # 台本も映像も保管済み
        library.delete("video", VIDEO_UNIT)
        assert finish(c, VIDEO_UNIT)["status"] == "ready"  # 台本だけ保管済み（映像は作り直す）
    assert planner.calls == 1


def test_lessons_sharing_one_design_use_the_limit_once(tmp_path, monkeypatch):
    class Slow(CountingPlanner):
        async def plan(self, **kwargs):
            await asyncio.sleep(0.05)
            return await super().plan(**kwargs)

    planner = Slow()
    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), planner, library_dir=str(tmp_path / "lib"), max_lessons_per_day=3) as c:
        ids = [create(c, VIDEO_UNIT).json()["id"] for _ in range(3)]
        assert all(wait_for_lesson(c, i)["status"] == "ready" for i in ids)
        others = [create(c, u).status_code for u in slide_units(c)[:3]]
    assert others == [202, 202, 429]  # 相乗りした 2 件の枠は戻る


def test_failed_design_still_uses_the_lesson_limit(tmp_path, monkeypatch):
    """失敗しても API は呼んでいるので、枠は戻さない（失敗の繰り返しで費用が増えない）。"""

    class Broken(MockLessonPlanner):
        async def plan(self, **kwargs):
            raise RuntimeError("boom")

    with real_mode_client(tmp_path, monkeypatch, FakeGenerator(), Broken(), max_lessons_per_day=1) as c:
        first, second = slide_units(c)[:2]
        assert finish(c, first)["status"] == "failed"
        assert create(c, second).status_code == 429


def test_admin_generation_uses_the_lesson_limit(tmp_path, monkeypatch):
    planner = CountingPlanner()
    with real_mode_client(
        tmp_path, monkeypatch, FakeGenerator(), planner, library_dir=str(tmp_path / "lib"), admin_token="s3cret", max_lessons_per_day=0
    ) as c:
        url = f"/api/admin/units/{VIDEO_UNIT}/generate"
        assert c.post(url, json={"targets": ["lesson"], "force": True}, headers=AUTH).status_code == 202

        async def settled():
            await asyncio.gather(*c.app.state.services.admin._tasks)

        c.portal.call(settled)
        row = next(u for u in c.get("/api/admin/units", headers=AUTH).json() if u["id"] == VIDEO_UNIT)
    assert planner.calls == 0 and "授業の作成の上限" in row["message"]


def test_mock_and_local_lessons_are_not_limited(tmp_path, monkeypatch):
    with TestClient(create_app(make_settings(max_lessons_per_day=0))) as c:
        assert finish(c, slide_units(c)[0])["status"] == "ready"
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")
    settings = make_settings(mock_mode=False, google_api_key="dummy", max_lessons_per_day=0)
    parts = dict(planner=MockLessonPlanner(), responder=MockChatResponder(), video_generator=FakeGenerator())
    with TestClient(create_app(settings, **parts, local_planner=MockLessonPlanner(), local_responder=MockChatResponder())) as c:
        assert finish(c, slide_units(c)[0], env="local")["status"] == "ready"


# ---------- 映像の上限 ----------
@pytest.mark.parametrize("mode", ["demo", "production"])
def test_mock_videos_do_not_use_the_daily_limit(tmp_path, mode):
    """モックの映像は同梱のサンプルで、費用がかからない。上限が 0 でも出る（デモと、キーの無い本番の両方）。"""
    settings = make_settings(max_videos_per_day=0, video_cache_dir=str(tmp_path / "videos"))
    with TestClient(create_app(settings), headers={"X-Runtime-Mode": mode}) as c:
        lesson = finish(c, VIDEO_UNIT)
    assert lesson["status"] == "ready" and lesson["video_status"] == "ready"


# ---------- HeyGen の上限 ----------
def test_daily_avatar_limit_returns_429(monkeypatch):
    calls = 0

    async def fake_session(settings):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise HeyGenError("boom")  # 失敗も 1 回に数える
        return AvatarSession(mock=False, session_token="t", session_id="s")

    monkeypatch.setattr("app.routes.heygen.create_session", fake_session)
    with TestClient(create_app(make_settings(heygen_api_key="dummy", max_avatar_sessions_per_day=2))) as c:
        # ローカル環境とデモは HeyGen へ接続しないので、数えない
        assert c.post("/api/avatar/session?env=local").json()["mock"] is True
        assert c.post("/api/avatar/session", headers={"X-Runtime-Mode": "demo"}).json()["mock"] is True
        responses = [c.post("/api/avatar/session") for _ in range(3)]
    assert [r.status_code for r in responses] == [200, 502, 429]
    assert "アバターの接続の上限" in responses[2].json()["detail"] and calls == 2


def test_avatar_limit_ignores_unconfigured_heygen():
    with TestClient(create_app(make_settings(max_avatar_sessions_per_day=0))) as c:
        response = c.post("/api/avatar/session")
    assert response.status_code == 200 and response.json()["mock"] is True


# ---------- 数え方と既定値 ----------
def test_budget_resets_next_day_and_ignores_yesterdays_refund(monkeypatch):
    class Clock(date):
        now = date(2026, 1, 1)

        @classmethod
        def today(cls):
            return cls.now

    monkeypatch.setattr(budget_module, "date", Clock)
    budget = DailyBudget(1)
    day = budget.reserve()
    assert day is not None and budget.reserve() is None
    budget.refund(day)
    assert budget.reserve() == day
    Clock.now += timedelta(days=1)
    assert budget.take()
    budget.refund(day)  # きのうの枠は、きょうの枠に足さない
    assert not budget.take()


def test_limits_are_on_by_default_and_reject_negative_values():
    fields = Settings.model_fields
    assert fields["max_lessons_per_day"].default == 50
    assert fields["max_avatar_sessions_per_day"].default == 20
    for name in ("max_lessons_per_day", "max_avatar_sessions_per_day"):
        with pytest.raises(ValidationError):
            make_settings(**{name: -1})
