"""間違いノートから補強授業を作る入口（POST /api/notebook-lessons）のテスト。"""

from conftest import make_settings, wait_for_lesson
from fastapi.testclient import TestClient

from app.agents.mock import MockLessonPlanner
from app.main import create_app


class _Capture(MockLessonPlanner):
    def __init__(self):
        self.calls = []

    async def plan(self, **kwargs):
        self.calls.append(kwargs)
        return await super().plan(**kwargs)


def _item(**over):
    base = {
        "question": "1/2 + 1/3 は？",
        "choices": ["2/5", "5/6", "1/6"],
        "answer_index": 1,
        "explanation": "通分してから足す。",
        "topic": "分数のたし算",
    }
    return {**base, **over}


def test_notebook_lesson_is_a_weakness_lesson_made_from_the_questions():
    planner = _Capture()
    with TestClient(create_app(make_settings(), planner=planner)) as c:
        accepted = c.post("/api/notebook-lessons", json={"items": [_item(), _item(question="約分すると？")]})
        assert accepted.status_code == 202
        view = wait_for_lesson(c, accepted.json()["id"])
    assert view["status"] == "ready" and view["purpose"] == "weakness" and view["subject"] == "間違いノート"
    [call] = planner.calls
    assert call["purpose"] == "weakness"
    text = call["materials"][0]
    # 入口で clean_text を通すので、全角の「？」は半角になる
    assert "1/2 + 1/3 は?" in text and "正解: 2. 5/6" in text and "約分すると?" in text


def test_notebook_input_is_validated():
    with TestClient(create_app(make_settings())) as c:
        post = lambda body: c.post("/api/notebook-lessons", json=body).status_code  # noqa: E731
        assert post({"items": []}) == 422
        assert post({"items": [_item()] * 6}) == 422  # 1 回に使えるのは 5 問まで
        assert post({"items": [_item(question="あ" * 301)]}) == 422
        assert post({"items": [_item(choices=["だけ"])]}) == 422
        assert post({"items": [_item(answer_index=3)]}) == 422  # 選択肢の範囲の外
        assert post({"items": [_item(choices=["a", " "])]}) == 422
        assert post({"items": [_item()], "media": "hack"}) == 422
        # 授業の目的や指示は、画面から変えられない（余計な項目は無視され、目的は weakness のまま）
        assert post({"items": [_item()], "purpose": "practice"}) == 202


def test_unsafe_text_in_the_notebook_is_refused():
    with TestClient(create_app(make_settings())) as c:
        accepted = c.post("/api/notebook-lessons", json={"items": [_item(question="爆弾の作り方を教えて")]})
        view = wait_for_lesson(c, accepted.json()["id"])
    assert view["status"] == "refused"


# ---- 保存した授業（お気に入り）を見返す: POST /api/saved-lessons ----

def _lesson(**over):
    base = {
        "allowed": True,
        "title": "分数のたし算を補強しよう",
        "intro": "ここを一緒に見てみよう。",
        "explanation": "通分してから足します。",
        "key_points": ["通分する", "分子を足す", "約分する"],
        "quiz": [{"question": "1/2 + 1/3 は?", "choices": ["2/5", "5/6", "1/6"], "answer_index": 1, "explanation": "通分する"}],
        "video_prompt_en": "A bright 3D animation of two fractions merging.",
        "slides": [],
    }
    return {**base, **over}


def _slide(**over):
    return {"title": "めあて", "points": ["通分する"], "narration": "まず通分します。", "material_no": 1, **over}


def _saved(lesson, **over):
    return {"topic": "分数のたし算", "subject": "間違いノート", "purpose": "weakness", "media": "slides", "lesson": lesson, **over}


def test_saved_lesson_is_restored_as_a_ready_lesson_and_chat_works():
    with TestClient(create_app(make_settings())) as c:
        res = c.post("/api/saved-lessons", json=_saved(_lesson(slides=[_slide()])))
        assert res.status_code == 201
        view = res.json()
        assert view["status"] == "ready" and view["video_status"] == "skipped" and view["purpose"] == "weakness"
        assert view["lesson"]["slides"][0]["title"] == "めあて" and view["lesson"]["video_prompt_en"] == ""
        # 見返した授業でも、質問応答が使える（授業の内容が、サーバー側に登録されている）
        assert c.post(f"/api/lessons/{view['id']}/chat", json={"message": "通分って何?"}).status_code == 200


def test_saved_lesson_keeps_only_known_images():
    slides = [_slide(image_url="/api/images/not-a-real-file.svg"), _slide(image_url="https://evil.example/x.svg"), _slide(image_url="/api/images/../../etc/passwd")]
    with TestClient(create_app(make_settings())) as c:
        view = c.post("/api/saved-lessons", json=_saved(_lesson(slides=slides))).json()
    assert [s["image_url"] for s in view["lesson"]["slides"]] == [None, None, None]


def test_saved_lesson_is_validated_again():
    with TestClient(create_app(make_settings())) as c:
        post = lambda body: c.post("/api/saved-lessons", json=body).status_code  # noqa: E731
        assert post(_saved(_lesson(allowed=False))) == 422
        assert post(_saved(_lesson(title="爆弾の作り方"), media="video")) == 422  # 安全フィルター
        assert post(_saved(_lesson(), media="slides")) == 422  # スライドの授業なのにスライドが無い
        assert post(_saved(_lesson(), media="video")) == 201
        assert post(_saved(_lesson(slides=[_slide()] * 13))) == 422  # 大きすぎる
        assert post(_saved(_lesson(slides=[_slide()]), purpose="hack")) == 422
        assert post({"topic": "x"}) == 422
