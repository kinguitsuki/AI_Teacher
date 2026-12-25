"""管理画面の裏側。単元ごとに、台本・映像・先生の映像・音声を「事前に」作り、できたものは消すまで使いまわす。

費用がかかる操作（映像・先生の映像・音声）は、運営者が管理画面で押したときだけ動く。授業のたびに自動では作り直さない。
"""

import asyncio
import logging
from dataclasses import dataclass, field

from .curriculum import CurriculumStore, Unit
from .guard import clean_text
from .lesson_rules import LessonRejected, spoken_chunks
from .lessons import VIDEO_KIND, LessonStore
from .services.library import KINDS, Library, SavedLesson
from .services.speech import SpeechError, SpeechLimitError
from .services.video import VideoGenerationError

log = logging.getLogger("ai_teacher.admin")

TARGETS = ("lesson", "video", "teacher_video", "speech")
ALL_KINDS = (*(k for k in KINDS if k != "video2"), "speech")


@dataclass
class UnitAdmin:
    store: LessonStore
    library: Library
    curriculum: CurriculumStore
    speech: object | None = None  # GeminiSpeech（is_cached / forget / synthesize）。None なら音声は対象外
    _busy: set[str] = field(default_factory=set)
    _messages: dict[str, str] = field(default_factory=dict)
    _tasks: set[asyncio.Task] = field(default_factory=set)

    def _speech_state(self, unit: Unit) -> tuple[int, int]:
        saved = self.library.load_lesson(unit.id)
        if saved is None or self.speech is None:
            return 0, 0
        texts = [clean_text(c) for c in spoken_chunks(saved.lesson, unit.media)]
        return sum(1 for t in texts if self.speech.is_cached(t)), len(texts)  # type: ignore[attr-defined]

    def _video_ready(self, unit: Unit) -> bool:
        saved = self.library.load_lesson(unit.id)
        two = saved is not None and bool(saved.lesson.video_prompt_2_en.strip())
        return self.library.file("video", unit.id) is not None and (not two or self.library.file("video2", unit.id) is not None)

    def overview(self) -> list[dict]:
        rows = []
        for unit in self.curriculum.units():
            done, total = self._speech_state(unit)
            rows.append(
                {
                    "id": unit.id,
                    "subject": unit.subject,
                    "grade": unit.grade,
                    "title": unit.title,
                    "media": unit.media,
                    "lesson": self.library.file("lesson", unit.id) is not None,
                    "video": self._video_ready(unit) if unit.media == "video" else None,
                    "teacher_video": self.library.file("teacher_video", unit.id) is not None,
                    "speech_done": done,
                    "speech_total": total,
                    "busy": unit.id in self._busy,
                    "message": self._messages.get(unit.id),
                }
            )
        return rows

    def start(self, unit: Unit, targets: list[str], force: bool, minutes: int | None = None) -> bool:
        """バックグラウンドで作り始める。同じ単元がすでに作成中なら False。"""
        if unit.id in self._busy:
            return False
        self._busy.add(unit.id)
        self._messages.pop(unit.id, None)
        task = asyncio.create_task(self._run(unit, [t for t in TARGETS if t in targets], force, minutes))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _run(self, unit: Unit, targets: list[str], force: bool, minutes: int | None = None) -> None:
        """force なら、いまあるものを作り直す。古いものは、新しいものができてから置き換える（失敗したら、古いものが残る）。"""
        problems: list[str] = []
        try:
            async with self.store.unit_lock(unit.id):  # 授業の側が、同じ単元の台本・映像を同時に作らないように
                saved = await self._build_lesson_and_video(unit, targets, force, minutes, problems)
            if "teacher_video" in targets and (force or self.library.file("teacher_video", unit.id) is None):
                try:
                    self.library.put_video("teacher_video", unit.id, await self.store.render_teacher_video())
                except VideoGenerationError as exc:
                    problems.append(f"先生の映像: {exc}")
            if "speech" in targets:
                if problem := await self._build_speech(unit, saved.lesson, force):
                    problems.append(f"音声: {problem}")
        except LessonRejected as exc:
            problems.append(f"台本: {exc}")
        except Exception:
            log.exception("admin build failed: %s", unit.id)
            problems.append("作成中に問題が起きました（サーバーのログを確認してください）。")
        finally:
            if problems:
                self._messages[unit.id] = " / ".join(problems)
            self._busy.discard(unit.id)

    async def _build_lesson_and_video(self, unit: Unit, targets: list[str], force: bool, minutes: int | None, problems: list[str]) -> SavedLesson:
        """台本と映像をそろえ、保管庫に入っている（入れた）台本を返す。unit_lock を取ってから呼ぶ。"""
        old = self.library.load_lesson(unit.id)
        current = old
        if old is None or (force and "lesson" in targets):  # 他の対象にも台本が要るので、無ければ作る
            current = await self.store.design_unit_lesson(unit, minutes)
        assert current is not None
        if "video" not in targets or unit.media != "video":
            if current is not old:
                self.library.save_lesson(unit.id, current)
            return current

        parts = [1, 2] if current.lesson.video_prompt_2_en.strip() else [1]
        todo = [p for p in parts if force or self.library.file(VIDEO_KIND[p], unit.id) is None]
        if old is None:
            self.library.save_lesson(unit.id, current)  # 守るべき前の台本がないので、すぐ入れる
        results = await self.store.render_unit_videos(current.lesson, todo) if todo else {}
        failed = [r for r in results.values() if isinstance(r, VideoGenerationError)]
        problems += [f"映像: {r}" for r in failed]
        if force and failed and old is not None:
            # 台本だけ・前半だけが新しくなると、台本と映像が食い違う。そろって作れるまで、前の組を残す
            problems.append("前の台本と映像を、そのまま残しました。")
            return old
        for part, data in results.items():
            if isinstance(data, bytes):
                self.library.put_video(VIDEO_KIND[part], unit.id, data)
        if force and 2 not in parts and not failed:
            self.library.delete("video2", unit.id)  # 新しい台本には後半がない
        if current is not old:
            self.library.save_lesson(unit.id, current)
        return current

    async def _build_speech(self, unit: Unit, lesson, force: bool = False) -> str | None:
        if self.speech is None:
            return "音声合成は無効です。"
        for chunk in spoken_chunks(lesson, unit.media):
            for attempt in range(1, 5):
                try:
                    await self.speech.synthesize(clean_text(chunk), refresh=force)  # type: ignore[attr-defined]
                    break
                except SpeechLimitError as exc:
                    return str(exc)  # 待っても直らない
                except SpeechError as exc:
                    if attempt == 4:
                        return str(exc)
                    await asyncio.sleep(10 * attempt)  # 音声 API には 1 分あたりの上限がある。待ってから、やり直す
        return None

    def delete(self, unit: Unit, kind: str) -> None:
        if kind not in ALL_KINDS:
            raise ValueError("invalid kind")
        if kind == "speech":
            saved = self.library.load_lesson(unit.id)
            if saved is not None and self.speech is not None:
                for chunk in spoken_chunks(saved.lesson, unit.media):
                    self.speech.forget(clean_text(chunk))  # type: ignore[attr-defined]
            return
        self.library.delete(kind, unit.id)
        if kind == "video":
            self.library.delete("video2", unit.id)  # 映像は前半・後半をいっしょに消す
