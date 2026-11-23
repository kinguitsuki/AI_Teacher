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
from .services.library import KINDS, Library
from .services.speech import SpeechError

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
        problems: list[str] = []
        try:
            if force:
                for kind in targets:
                    self.delete(unit, kind)
            saved = self.library.load_lesson(unit.id)
            lesson = saved.lesson if saved else None
            if lesson is None:  # 他の対象にも台本が要るので、無ければ作る
                lesson = await self.store.build_unit_lesson(unit, minutes)
            if "video" in targets and unit.media == "video":
                parts = [1, 2] if lesson.video_prompt_2_en.strip() else [1]
                missing = [p for p in parts if self.library.file(VIDEO_KIND[p], unit.id) is None]
                results = await asyncio.gather(*(self.store.build_unit_video(unit, lesson, teacher=False, part=p) for p in missing))
                problems += [f"映像: {r}" for r in results if r]
            if "teacher_video" in targets and self.library.file("teacher_video", unit.id) is None:
                if problem := await self.store.build_unit_video(unit, lesson, teacher=True):
                    problems.append(f"先生の映像: {problem}")
            if "speech" in targets:
                if problem := await self._build_speech(unit, lesson):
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

    async def _build_speech(self, unit: Unit, lesson) -> str | None:
        if self.speech is None:
            return "音声合成は無効です。"
        for chunk in spoken_chunks(lesson, unit.media):
            for attempt in range(1, 5):
                try:
                    await self.speech.synthesize(clean_text(chunk))  # type: ignore[attr-defined]
                    break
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
