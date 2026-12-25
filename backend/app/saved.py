"""保存した授業（お気に入り）を、もう一度見られるように登録する。

お気に入りの授業は、学習者のブラウザ（IndexedDB）にだけ保存されている。サーバーは何も保存せず、見返すときに
ブラウザから授業の内容を受け取り、質問応答などが使えるよう、できあがった授業としてメモリに置くだけ。
受け取った内容は「外部から来たデータ」なので、モデルの出力と同じく最終関門（sanitize_lesson）を通し、
安全フィルターに通し、画像の URL は決まった場所のものだけ残す。映像は、ブラウザが自分で持っているものを再生する。
"""

import re

from .curriculum import IMAGE_NAME_PATTERN, IMAGES_DIR
from .guard import looks_unsafe
from .lesson_rules import LessonRejected, sanitize_lesson
from .schemas import Lesson

MAX_SAVED_CHARS = 60_000  # 授業 1 本の文字数の上限（スライド 12 枚・クイズ 8 問でも十分収まる）
_IMAGE_PREFIX = "/api/images/"
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _known_image(url: str | None) -> str | None:
    """教材 DB の画像（決まった形の名前で、実際にあるもの）だけ残す。それ以外の URL は捨てる。"""
    if not url or not url.startswith(_IMAGE_PREFIX):
        return None
    name = url.removeprefix(_IMAGE_PREFIX)
    return url if re.fullmatch(IMAGE_NAME_PATTERN, name) and (IMAGES_DIR / name).is_file() else None


class SavedLessonError(Exception):
    """保存された授業として受け付けられない（扱えない話題・形が不正など）。"""


def _all_text(lesson: Lesson) -> list[str]:
    texts = [lesson.title, lesson.intro, lesson.explanation, *lesson.key_points]
    # 画面には出さない項目も、長さの検査から漏らさない
    texts += [lesson.refusal_reason or "", lesson.video_prompt_en, lesson.video_prompt_2_en]
    for q in lesson.quiz:
        texts += [q.question, q.explanation, *q.choices]
    for s in lesson.slides:
        texts += [s.title, s.narration, *s.points, s.image_alt or "", s.image_url or ""]
    return texts


def prepare(lesson: Lesson, media: str, purpose: str) -> Lesson:
    """保存された授業を検証し、整えて返す。映像のプロンプトは使わない（映像は作り直さない）。"""
    if not lesson.allowed:
        raise SavedLessonError("この授業は保存できません。")
    texts = _all_text(lesson)
    if sum(len(t) for t in texts) > MAX_SAVED_CHARS or len(lesson.slides) > 12 or len(lesson.quiz) > 8:
        raise SavedLessonError("授業が大きすぎます。")
    if any(looks_unsafe(t) for t in texts):
        raise SavedLessonError("この授業は扱えません。")
    # 長さは、一番ゆるい授業時間（60 分: スライド 12 枚・説明 700 字）にそろえる。長い授業が、保存で削られないように
    try:
        lesson = sanitize_lesson(lesson, media, 60 if media == "slides" else None, purpose)
    except LessonRejected as exc:
        raise SavedLessonError("授業のデータが不正です。") from exc

    def strip(text: str) -> str:
        return _CONTROL_CHARS.sub("", text)

    slides = []
    for s in lesson.slides:
        url = _known_image(s.image_url)
        slides.append(
            s.model_copy(
                update={
                    "title": strip(s.title),
                    "points": [strip(p) for p in s.points],
                    "narration": strip(s.narration),
                    "image_url": url,
                    "image_alt": strip(s.image_alt or "")[:120] if url else None,
                }
            )
        )
    return lesson.model_copy(
        update={
            "title": strip(lesson.title),
            "intro": strip(lesson.intro),
            "explanation": strip(lesson.explanation),
            "key_points": [strip(p) for p in lesson.key_points],
            "slides": slides,
            "video_prompt_en": "",
            "video_prompt_2_en": "",
        }
    )
