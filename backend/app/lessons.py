"""授業の進行管理。授業の設計と動画生成をバックグラウンドで進め、状況を保持する。

状態は「プロセス内メモリ」のみ（再起動で消える）。雛形としては十分で、
複数インスタンスに広げる場合は Firestore などへ置き換える。
"""

import asyncio
import hashlib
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
from .lesson_rules import LessonRejected, attach_slide_images, build_teacher_prompt, build_video_prompt, sanitize_lesson
from .mcp_sources import Material
from .scenario import Scenario
from .schemas import Clip, Lesson, LessonView, Source
from .services.clips import ClipStore
from .services.library import Library, SavedLesson
from .services.video import VideoCache, VideoGenerationError, VideoGenerator

log = logging.getLogger("ai_teacher.lessons")

VIDEO_KIND = {1: "video", 2: "video2"}  # 映像の前半・後半の、保管庫での種類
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
    library_key: str | None = None  # 「自分の教材」の授業を、保管庫に入れて使いまわすときの名前（資料の中身から決める。単元の ID と同じ形）
    scenario: Scenario | None = None  # オリジナルの授業のシナリオ。授業を作り終えたら、メモリから捨てる
    external: list[str] = field(default_factory=list)  # MCP 連携で見つけた教材の本文（外部のデータ。授業づくりの材料）
    references: list[str] = field(default_factory=list)
    status: str = "planning"
    video_status: str = "pending"
    lesson: Lesson | None = None
    sources: list[Source] = field(default_factory=list)
    video_path: Path | None = None
    video_path2: Path | None = None  # 映像の後半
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
        library: Library | None = None,
        original_library: bool = False,
        local: Engine | None = None,
        clips: ClipStore | None = None,
        demo_local_ai: bool = False,
    ) -> None:
        self._clips = clips
        self._engines: dict[str, Engine] = {"demo": Engine(planner, video_generator, cache)}
        if local is not None:
            self._engines["local"] = local
        self._retriever = retriever
        self._library = library
        self._original_library = original_library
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
    @property
    def library(self) -> Library | None:
        return self._library

    def has_env(self, env: str) -> bool:
        return env in self._engines

    def create(self, unit: Unit, env: str = "demo", purpose: str = "lesson") -> LessonRecord:
        record = LessonRecord(
            env=env,
            id=uuid.uuid4().hex,
            topic=unit.title,
            grade=unit.grade,
            subject=unit.subject,
            # 単元テストは問題が中心。映像（費用と時間がかかる）は作らず、資料で進める
            media="slides" if purpose == "unit_test" else unit.media,
            purpose=purpose,
            unit=unit,
        )
        return self._start(record)

    def _ready_from_library(self, record: LessonRecord) -> bool:
        """台本も映像も保管庫にそろっていれば、その場で「完成」にする（待たせない・考える画面を出さない）。"""
        if not self._reusable(record):
            return False
        lib_id = self._lib_id(record)
        assert self._library is not None and lib_id is not None
        saved = self._library.load_lesson(lib_id)
        if saved is None:
            return False
        video = video2 = None
        if record.media == "video":
            video = self._library.file("video", lib_id)
            video2 = self._library.file("video2", lib_id) if saved.lesson.video_prompt_2_en.strip() else None
            if video is None or (saved.lesson.video_prompt_2_en.strip() and video2 is None):
                return False
        record.lesson, record.sources, record.references = saved.lesson, saved.sources, saved.references
        record.video_path, record.video_path2 = video, video2
        record.video_status = "ready" if video is not None else "skipped"
        record.status = "ready"
        return True

    def _start(self, record: LessonRecord) -> LessonRecord:
        self._records[record.id] = record
        while len(self._records) > self._max_stored:
            self._records.popitem(last=False)
        if self._ready_from_library(record):
            return record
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
            library_key=self._original_key(scenario, media, minutes, purpose),
        )
        return self._start(record)

    def _original_key(self, scenario: Scenario, media: str, minutes: int | None, purpose: str) -> str | None:
        """「自分の教材」の授業を、保管庫に入れる名前。運営者が許可したときだけ。資料の中身・形式・長さが同じなら、同じ名前になる。

        保存するのは、できあがった授業（台本・映像）だけで、資料のファイルは保存しない。
        答案や弱点の分析（purpose が lesson 以外）は、個人の情報が入りうるので、保管庫には入れない。"""
        if not self._original_library or self._library is None or self._mock or purpose != "lesson":
            return None
        digest = hashlib.sha256()
        digest.update(b"original-v1|")
        digest.update(scenario.data or b"")
        digest.update(b"|")
        digest.update((scenario.text or "").encode())
        digest.update(f"|{media}|{minutes}|{int(scenario.curriculum)}".encode())
        return "orig-" + digest.hexdigest()[:40]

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
            video2_url=f"/api/lessons/{record.id}/video2" if record.video_path and record.video_path2 else None,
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

            engine = self._engines[record.env]
            # 単元の授業（台本）は、一度作ったら使いまわす。作り直すのは、管理画面で消したときだけ
            reuse = self._reusable(record)
            lesson, sources = await self._plan(record, engine, reuse=reuse)
            if not lesson.allowed:
                return self._refuse(record, lesson.refusal_reason or REFUSAL_MESSAGE)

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

    def _lib_id(self, record: LessonRecord) -> str | None:
        """保管庫での名前。教材 DB の単元は単元の ID、「自分の教材」は資料の中身から決めた名前。使わない授業は None。"""
        if self._library is None or record.purpose != "lesson" or record.env != "demo" or self._mock:
            return None
        return record.unit.id if record.unit is not None else record.library_key

    def _reusable(self, record: LessonRecord) -> bool:
        """保管庫を使う授業か。教材 DB の単元か、許可された「自分の教材」の、ふつうの授業だけ（本物のモード）。"""
        return self._lib_id(record) is not None

    async def _plan(self, record: LessonRecord, engine: Engine, reuse: bool) -> tuple[Lesson, list[Source]]:
        """授業（台本）を、保管庫にあればそれを、無ければ新しく作る。"""
        lib_id = self._lib_id(record)
        if reuse:
            assert self._library is not None and lib_id is not None
            saved = self._library.load_lesson(lib_id)
            if saved is not None:
                record.references = saved.references
                return saved.lesson, saved.sources

        # RAG: 選んだ単元に関係する教材を検索し、授業づくりの入力に添える（オリジナルの授業は、シナリオが設計図）
        chunks = await self._retriever.retrieve(record.unit) if record.unit else []
        if record.unit:
            record.references = list(dict.fromkeys(c.unit_title for c in chunks))
        scenario = record.scenario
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
        if lesson.allowed:
            lesson = attach_slide_images(lesson, chunks)  # スライドの画像は、教材 DB のものだけを付ける
            if reuse:
                assert self._library is not None and lib_id is not None
                self._library.save_lesson(lib_id, SavedLesson(lesson, sources, record.references))
        return lesson, sources

    # ---- 管理画面から（単元ごとの事前生成） ----
    async def build_unit_lesson(self, unit: Unit, minutes: int | None = None) -> Lesson:
        """単元の台本を作って保管庫に入れる（すでにあれば、それを返す）。拒否されたら LessonRejected。"""
        record = LessonRecord(id=uuid.uuid4().hex, topic=unit.title, grade=unit.grade, subject=unit.subject, media=unit.media, unit=unit, minutes=minutes)
        lesson, _ = await self._plan(record, self._engines["demo"], reuse=self._library is not None)
        if not lesson.allowed:
            raise LessonRejected(lesson.refusal_reason or REFUSAL_MESSAGE)
        return lesson

    async def build_unit_video(self, unit: Unit, lesson: Lesson, *, teacher: bool, part: int = 1) -> str | None:
        """単元の映像（teacher=True なら先生の映像）を作って保管庫に入れる。失敗したら、理由の文を返す。"""
        video = self._engines["demo"].video
        if video is None or self._library is None:
            return "動画の生成は無効です。"
        if teacher and not getattr(video, "uses_teacher_reference", False):
            return "先生の参照画像（VIDEO_REFERENCE_IMAGE_PATH）が設定されていません。"
        if not self._take_video_budget():
            return "本日の動画生成の上限に達しました。"
        try:
            async with self._video_slots:
                if teacher:
                    data = await video.generate(build_teacher_prompt(), teacher=True)  # type: ignore[call-arg]
                else:
                    data = await video.generate(build_video_prompt(lesson, part=part))
        except VideoGenerationError as exc:
            return str(exc)
        self._library.put_video("teacher_video" if teacher else VIDEO_KIND[part], unit.id, data)
        return None

    @staticmethod
    def _refuse(record: LessonRecord, message: str) -> None:
        record.status, record.message = "refused", message

    def _take_video_budget(self, count: int = 1) -> bool:
        today = date.today()
        if today != self._budget_day:
            self._budget_day, self._videos_today = today, 0
        if self._videos_today + count > self._max_videos_per_day:
            return False
        self._videos_today += count
        return True

    async def _make_video(self, record: LessonRecord, lesson: Lesson, engine: Engine) -> None:
        video, cache = engine.video, engine.cache
        if video is None or cache is None:
            record.video_status = "skipped"  # モック時・ローカル環境など
            return

        # 映像は、15 秒を 2 本（前半・後半）。授業の映像は、人物が出ない無音の映像（先生は、先生の映像と音声合成で話す）
        parts = [1, 2] if lesson.video_prompt_2_en.strip() else [1]
        reuse = self._reusable(record)
        found: dict[int, Path] = {}
        todo: list[tuple[int, str, str]] = []  # (何本目か, プロンプト, キャッシュのキー)
        for part in parts:
            prompt = build_video_prompt(lesson, part=part)
            key = video.cache_key(prompt)
            if reuse:
                # 単元の映像は、一度作ったら使いまわす（作り直すのは、管理画面で消したときだけ）
                lib_id = self._lib_id(record)
                assert self._library is not None and lib_id is not None
                saved = self._library.file(VIDEO_KIND[part], lib_id)
            else:
                saved = cache.get(key)
            if saved is not None:
                found[part] = saved
            else:
                todo.append((part, prompt, key))

        if todo:
            if not self._take_video_budget(len(todo)):
                record.video_status, record.message = "skipped", "本日の動画生成の上限に達したため、映像なしで進めます。"
                return
            record.video_status = "generating"

            async def one(part: int, prompt: str, key: str) -> tuple[int, Path]:
                async with self._video_slots:
                    data = await video.generate(prompt)
                if reuse:
                    lib_id = self._lib_id(record)
                    assert self._library is not None and lib_id is not None
                    return part, self._library.put_video(VIDEO_KIND[part], lib_id, data)
                return part, cache.put(key, data)

            try:
                found.update(await asyncio.gather(*(one(*t) for t in todo)))
            except VideoGenerationError as exc:
                # 動画が作れなくても授業は続けられる（台本とクイズは使える）。できた分は保管庫に残り、次は足りない分だけ作る
                log.warning("video skipped: %s", exc)
                record.video_status, record.message = "failed", "映像の生成に失敗したため、映像なしで進めます。"
                return
        record.video_path, record.video_path2 = found[1], found.get(2)
        record.video_status = "ready"
