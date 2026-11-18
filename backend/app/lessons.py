"""授業の進行管理。授業の設計と動画生成をバックグラウンドで進め、状況を保持する。

状態は「プロセス内メモリ」のみ（再起動で消える）。雛形としては十分で、
複数インスタンスに広げる場合は Firestore などへ置き換える。
"""

import asyncio
import logging
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .agents.teacher import LessonPlanner
from .curriculum import Retriever, Unit
from .guard import looks_unsafe
from .lesson_rules import LessonRejected, attach_slide_images, build_video_prompt, sanitize_lesson
from .mcp_sources import Material
from .scenario import Scenario
from .schemas import Clip, Lesson, LessonView, Source
from .services.clips import ClipStore
from .services.video import VideoCache, VideoGenerationError, VideoGenerator

log = logging.getLogger("ai_teacher.lessons")

ORIGINAL_SUBJECT = "オリジナル"  # 教材 DB の教科ではなく、授業シナリオから作った授業の印

REFUSAL_MESSAGE = "ごめんなさい、そのテーマは授業として扱えません。別のテーマを試してみてください。"
FAILURE_MESSAGE = "授業の準備中に問題が起きました。もう一度お試しください。"


@dataclass
class Engine:
    """授業を作る一式。環境（local / demo）ごとに 1 つ持つ。video が None なら、映像なしで進める。"""

    planner: LessonPlanner
    video: VideoGenerator | None
    cache: VideoCache | None


@dataclass
class LessonRecord:
    id: str
    topic: str
    grade: str
    subject: str = ""
    media: str = "video"
    unit: Unit | None = None
    purpose: str = "lesson"  # lesson / weakness / practice（lesson_rules.PURPOSES）
    env: str = "demo"  # local / demo（schemas.Env）。どの Engine で作るか
    minutes: int | None = None  # 授業の長さ（分）。オリジナルの授業で指定する
    scenario: Scenario | None = None  # オリジナルの授業のシナリオ。授業を作り終えたら、メモリから捨てる
    external: list[str] = field(default_factory=list)  # MCP 連携で見つけた教材の本文（外部のデータ。授業づくりの材料）
    references: list[str] = field(default_factory=list)
    status: str = "planning"
    video_status: str = "pending"
    lesson: Lesson | None = None
    sources: list[Source] = field(default_factory=list)
    video_path: Path | None = None
    message: str | None = None
    created_at: float = field(default_factory=time.time)


class LessonStore:
    def __init__(
        self,
        *,
        planner: LessonPlanner,
        retriever: Retriever,
        video_generator: VideoGenerator | None,
        cache: VideoCache | None,
        max_stored: int,
        max_videos_per_day: int,
        mock: bool,
        video_concurrency: int = 2,
        local: Engine | None = None,
        clips: ClipStore | None = None,
        demo_local_ai: bool = False,
    ) -> None:
        self._clips = clips
        self._engines: dict[str, Engine] = {"demo": Engine(planner, video_generator, cache)}
        if local is not None:
            self._engines["local"] = local
        self._retriever = retriever
        self._max_stored = max_stored
        self._max_videos_per_day = max_videos_per_day
        self._mock = mock
        self._demo_local_ai = demo_local_ai
        self._records: OrderedDict[str, LessonRecord] = OrderedDict()
        self._tasks: set[asyncio.Task] = set()  # タスクが GC されないよう参照を保持する
        self._video_slots = asyncio.Semaphore(video_concurrency)
        self._budget_day = date.today()
        self._videos_today = 0

    # ---- 公開 API ----
    def has_env(self, env: str) -> bool:
        return env in self._engines

    def create(self, unit: Unit, env: str = "demo") -> LessonRecord:
        record = LessonRecord(
            env=env,
            id=uuid.uuid4().hex,
            topic=unit.title,
            grade=unit.grade,
            subject=unit.subject,
            media=unit.media,
            unit=unit,
        )
        return self._start(record)

    def _start(self, record: LessonRecord) -> LessonRecord:
        self._records[record.id] = record
        while len(self._records) > self._max_stored:
            self._records.popitem(last=False)
        task = asyncio.create_task(self._run(record))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return record

    def create_original(self, scenario: Scenario, media: str, minutes: int | None = None, purpose: str = "lesson", env: str = "demo") -> LessonRecord:
        """オリジナルの授業。教材 DB の単元ではなく、学校や教育機関が作った授業シナリオ（PDF・テキスト）から作る。"""
        record = LessonRecord(
            env=env,
            id=uuid.uuid4().hex,
            topic=scenario.name,
            grade="",  # シナリオが決める。画面には出さない
            subject=ORIGINAL_SUBJECT,
            media=media,
            minutes=minutes,
            purpose=purpose,
            scenario=scenario,
        )
        return self._start(record)

    def create_from_material(self, source_name: str, material: Material, media: str, purpose: str = "lesson", env: str = "demo") -> LessonRecord:
        """MCP 連携の授業。外部の学習サービスで見つけた教材 1 件を材料にして、授業を作る。"""
        record = LessonRecord(
            env=env,
            id=uuid.uuid4().hex,
            topic=material.title,
            grade="",
            subject=source_name,  # 画面には、連携先の名前を出す
            media=media,
            purpose=purpose,
            external=[material.text],
            references=[f"{source_name}: {material.title}"],
        )
        return self._start(record)

    def restore(
        self,
        *,
        topic: str,
        subject: str,
        grade: str,
        media: str,
        purpose: str,
        references: list[str],
        lesson: Lesson,
        env: str = "demo",
    ) -> LessonRecord:
        """保存してあった授業を、できあがった授業として登録する（設計も動画の生成もしない）。映像は画面が自分で持っているものを使う。"""
        record = LessonRecord(
            env=env,
            id=uuid.uuid4().hex,
            topic=topic,
            grade=grade,
            subject=subject,
            media=media,
            purpose=purpose,
            references=references,
            status="ready",
            video_status="skipped",
            lesson=lesson,
        )
        self._records[record.id] = record
        while len(self._records) > self._max_stored:
            self._records.popitem(last=False)
        return record

    def get(self, lesson_id: str) -> LessonRecord | None:
        return self._records.get(lesson_id)

    def view(self, record: LessonRecord) -> LessonView:
        return LessonView(
            id=record.id,
            topic=record.topic,
            subject=record.subject,
            grade=record.grade,
            media=record.media,  # type: ignore[arg-type]
            purpose=record.purpose,  # type: ignore[arg-type]
            references=record.references,
            status=record.status,  # type: ignore[arg-type]
            video_status=record.video_status,  # type: ignore[arg-type]
            lesson=record.lesson,
            sources=record.sources,
            video_url=f"/api/lessons/{record.id}/video" if record.video_path else None,
            mock=self._mock and not self._demo_local_ai and record.env == "demo",
            demo_local_ai=self._demo_local_ai and record.env == "demo",
            message=record.message,
            clips=self._clips_for(record),
        )

    def _clips_for(self, record: LessonRecord) -> list[Clip]:
        if record.env != "local" or self._clips is None or record.lesson is None:
            return []
        return [Clip(text=t, url=f"/api/clips/{k}") for t, k in self._clips.ready_clips(record.lesson, record.media)]

    # ---- 内部処理 ----
    async def _run(self, record: LessonRecord) -> None:
        try:
            scenario = record.scenario
            texts = [record.topic, *record.external, *([scenario.text] if scenario is not None and scenario.text else [])]
            if any(looks_unsafe(t) for t in texts):
                return self._refuse(record, REFUSAL_MESSAGE)

            # RAG: 選んだ単元に関係する教材を検索し、授業づくりの入力に添える（オリジナルの授業は、シナリオが設計図）
            chunks = await self._retriever.retrieve(record.unit) if record.unit else []
            if record.unit:
                record.references = list(dict.fromkeys(c.unit_title for c in chunks))
            engine = self._engines[record.env]
            lesson, sources = await engine.planner.plan(
                lesson_id=record.id,
                topic=record.topic,
                grade=record.grade or "指定なし",
                materials=[*record.external, *(c.text for c in chunks)],
                media=record.media,
                scenario=scenario,
                minutes=record.minutes,
                purpose=record.purpose,
            )
            lesson = sanitize_lesson(lesson, record.media, record.minutes, record.purpose)
            if not lesson.allowed:
                return self._refuse(record, lesson.refusal_reason or REFUSAL_MESSAGE)
            lesson = attach_slide_images(lesson, chunks)  # スライドの画像は、教材 DB のものだけを付ける

            record.lesson, record.sources, record.status = lesson, sources, "planned"
            if record.media == "slides":
                record.video_status = "skipped"  # 資料で進める授業は、動画を作らない（費用もかからない）
            else:
                await self._make_video(record, lesson, engine)
            record.status = "ready"
        except LessonRejected as exc:
            log.warning("lesson rejected: %s", exc)
            record.status, record.message = "failed", FAILURE_MESSAGE
        except Exception:
            log.exception("lesson pipeline failed")  # 詳細はサーバーログだけに残す
            record.status, record.message = "failed", FAILURE_MESSAGE
        finally:
            record.scenario = None  # 教員の資料（PDF・テキスト）は、授業を作り終えたら、メモリから捨てる

    @staticmethod
    def _refuse(record: LessonRecord, message: str) -> None:
        record.status, record.message = "refused", message

    def _take_video_budget(self) -> bool:
        today = date.today()
        if today != self._budget_day:
            self._budget_day, self._videos_today = today, 0
        if self._videos_today >= self._max_videos_per_day:
            return False
        self._videos_today += 1
        return True

    async def _make_video(self, record: LessonRecord, lesson: Lesson, engine: Engine) -> None:
        video, cache = engine.video, engine.cache
        if video is None or cache is None:
            record.video_status = "skipped"  # モック時・ローカル環境など
            return

        prompt = build_video_prompt(lesson)
        key = video.cache_key(prompt)
        if (cached := cache.get(key)) is not None:
            record.video_path, record.video_status = cached, "ready"
            return
        if not self._take_video_budget():
            record.video_status, record.message = "skipped", "本日の動画生成の上限に達したため、映像なしで進めます。"
            return

        record.video_status = "generating"
        try:
            async with self._video_slots:
                data = await video.generate(prompt)
            record.video_path = cache.put(key, data)
            record.video_status = "ready"
        except VideoGenerationError as exc:
            # 動画が作れなくても授業は続けられる（台本とクイズは使える）
            log.warning("video skipped: %s", exc)
            record.video_status, record.message = "failed", "映像の生成に失敗したため、映像なしで進めます。"
