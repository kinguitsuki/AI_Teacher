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
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from .agents.teacher import LessonPlanner
from .budget import DailyBudget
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
LESSON_LIMIT_MESSAGE = "本日の授業の作成の上限に達しました。明日、もう一度お試しください。"


class LessonLimitReached(LessonRejected):
    """授業の設計が 1 日の上限に達した。授業を作る API では 429 になる（main.py）。"""

    def __init__(self) -> None:
        super().__init__(LESSON_LIMIT_MESSAGE)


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
    design_reserved: date | None = None  # 授業の設計の枠を押さえた日。設計を始めるか、枠を戻したら None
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
        mock: bool,
        video_concurrency: int = 2,
        library: Library | None = None,
        original_library: bool = False,
        local: Engine | None = None,
        clips: ClipStore | None = None,
        demo_local_ai: bool = False,
        max_restored: int = 200,
        lesson_budget: DailyBudget | None = None,
        video_budget: DailyBudget | None = None,
        on_discard: Callable[[LessonRecord], Awaitable[None]] | None = None,
    ) -> None:
        self._clips = clips
        self._engines: dict[str, Engine] = {"demo": Engine(planner, video_generator, cache)}
        if local is not None:
            self._engines["local"] = local
        self._retriever = retriever
        self._library = library
        self._original_library = original_library
        self._max_stored = max_stored
        self._max_restored = max_restored
        self._on_discard = on_discard  # 授業を捨てるときの後始末（会話の履歴を消す）
        self._mock = mock
        self._demo_local_ai = demo_local_ai
        self._records: OrderedDict[str, LessonRecord] = OrderedDict()
        # お気に入りから見返す授業。アクセスコードなしで増やせるので、枠を分けて、作成中・受講中の授業を追い出せないようにする
        self._restored: OrderedDict[str, LessonRecord] = OrderedDict()
        self._tasks: set[asyncio.Task] = set()  # タスクが GC されないよう参照を保持する
        self._video_slots = asyncio.Semaphore(video_concurrency)
        self._video_budget = video_budget  # 映像の生成（課金される API）の 1 日の上限。None なら数えない（モック）
        self._lesson_budget = lesson_budget  # 授業の設計（課金される API）の 1 日の上限。None なら数えない（モック）
        self._unit_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()  # 使い終わったロックは自動で消える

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
        ready = self._ready_from_library(record)
        if not ready:
            self._reserve_design(record)  # 上限なら、ここで断る（ほかの授業を追い出す前に）
        self._keep(self._records, record, self._max_stored)
        if not ready:
            self._spawn(self._run(record))
        return record

    def _reserve_design(self, record: LessonRecord) -> None:
        """授業の設計の枠を 1 つ押さえる。上限なら LessonLimitReached。課金されない設計と、保管済みの台本は数えない。"""
        if self._lesson_budget is None or record.env == "local":
            return
        lib_id = self._lib_id(record)
        if lib_id is not None and self._library is not None and self._library.load_lesson(lib_id) is not None:
            return
        record.design_reserved = self._lesson_budget.reserve()
        if record.design_reserved is None:
            raise LessonLimitReached()

    def _release_design(self, record: LessonRecord) -> None:
        """設計を始めずに済んだ（ほかの人の台本に相乗りした・題材を断った）なら、押さえた枠を戻す。"""
        if self._lesson_budget is not None and record.design_reserved is not None:
            self._lesson_budget.refund(record.design_reserved)
        record.design_reserved = None

    def _use_design(self, record: LessonRecord) -> None:
        """設計を始める直前に呼ぶ。押さえた枠を使う。まだ押さえていなければ、ここで押さえる（管理画面・台本が途中で消えたとき）。"""
        if self._lesson_budget is not None and record.env != "local" and record.design_reserved is None:
            if not self._lesson_budget.take():
                raise LessonLimitReached()
        record.design_reserved = None  # 失敗しても API は呼んでいるので、戻さない

    def _keep(self, shelf: OrderedDict[str, LessonRecord], record: LessonRecord, limit: int) -> None:
        shelf[record.id] = record
        while len(shelf) > limit:
            _, old = shelf.popitem(last=False)
            if self._on_discard is not None:
                self._spawn(self._discard(old))

    async def _discard(self, record: LessonRecord) -> None:
        assert self._on_discard is not None
        await self._on_discard(record)

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def unit_lock(self, lib_id: str) -> asyncio.Lock:
        """保管庫の 1 件（台本と映像の組）を作るときのロック。同時に始めても、作るのは 1 回だけにする。"""
        return self._unit_locks.setdefault(lib_id, asyncio.Lock())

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
            library_key=self._original_key(scenario, media, minutes, purpose),  # 題材（topic）は scenario.name
        )
        return self._start(record)

    def _original_key(self, scenario: Scenario, media: str, minutes: int | None, purpose: str) -> str | None:
        """「自分の教材」の授業を、保管庫に入れる名前。運営者が許可したときだけ。資料の中身・題材・形式・長さが同じなら、同じ名前になる。

        題材（今回学ぶ単元）も含める。同じカリキュラム表から、別の単元の授業を作るため。

        保存するのは、できあがった授業（台本・映像）だけで、資料のファイルは保存しない。
        答案や弱点の分析（purpose が lesson 以外）は、個人の情報が入りうるので、保管庫には入れない。"""
        if not self._original_library or self._library is None or self._mock or purpose != "lesson":
            return None
        digest = hashlib.sha256()
        digest.update(b"original-v2|")
        digest.update(scenario.data or b"")
        digest.update(b"|")
        digest.update((scenario.text or "").encode())
        digest.update(b"|")
        digest.update(scenario.name.encode())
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
        self._keep(self._restored, record, self._max_restored)
        return record

    def get(self, lesson_id: str) -> LessonRecord | None:
        return self._records.get(lesson_id) or self._restored.get(lesson_id)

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
            lesson, sources = await self._plan(record, engine)
            self._release_design(record)
            if not lesson.allowed:
                return self._refuse(record, lesson.refusal_reason or REFUSAL_MESSAGE)

            record.lesson, record.sources, record.status = lesson, sources, "planned"
            if record.media == "slides":
                record.video_status = "skipped"  # 資料で進める授業は、動画を作らない（費用もかからない）
            else:
                await self._make_video(record, lesson, engine)
            record.status = "ready"
        except LessonLimitReached as exc:
            record.status, record.message = "failed", str(exc)
        except LessonRejected as exc:
            log.warning("lesson rejected: %s", exc)
            record.status, record.message = "failed", FAILURE_MESSAGE
        except Exception:
            log.exception("lesson pipeline failed")  # 詳細はサーバーログだけに残す
            record.status, record.message = "failed", FAILURE_MESSAGE
        finally:
            self._release_design(record)
            record.scenario = None  # 教員の資料（PDF・テキスト）は、授業を作り終えたら、メモリから捨てる

    def _lib_id(self, record: LessonRecord) -> str | None:
        """保管庫での名前。教材 DB の単元は単元の ID、「自分の教材」は資料の中身から決めた名前。使わない授業は None。"""
        if self._library is None or record.purpose != "lesson" or record.env != "demo" or self._mock:
            return None
        return record.unit.id if record.unit is not None else record.library_key

    def _reusable(self, record: LessonRecord) -> bool:
        """保管庫を使う授業か。教材 DB の単元か、許可された「自分の教材」の、ふつうの授業だけ（本物のモード）。"""
        return self._lib_id(record) is not None

    async def _plan(self, record: LessonRecord, engine: Engine) -> tuple[Lesson, list[Source]]:
        """授業（台本）を、保管庫にあればそれを、無ければ新しく作る。"""
        lib_id = self._lib_id(record)
        if lib_id is None:
            return await self._design(record, engine)
        assert self._library is not None
        saved = self._library.load_lesson(lib_id)  # あれば、ほかの人の映像づくりを待たずに使う
        if saved is None:
            async with self.unit_lock(lib_id):
                saved = self._library.load_lesson(lib_id)  # 待っている間に、ほかの人が作っていた
                if saved is None:
                    lesson, sources = await self._design(record, engine)
                    if lesson.allowed:
                        try:
                            self._library.save_lesson(lib_id, SavedLesson(lesson, sources, record.references))
                        except OSError:
                            # 保管は使いまわしのため。できた台本は手元にあるので、授業は続ける（次の人の分は作り直しになる）
                            log.exception("lesson could not be saved")
                    return lesson, sources
        record.references = saved.references
        return saved.lesson, saved.sources

    async def _design(self, record: LessonRecord, engine: Engine) -> tuple[Lesson, list[Source]]:
        """授業（台本）を新しく作り、検証して返す。保管はしない。"""
        self._use_design(record)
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
        return lesson, sources

    # ---- 管理画面から（単元ごとの事前生成） ----
    # 保管はしない。いつ置き換えるかは、呼び出す側（UnitAdmin）が unit_lock を取って決める
    async def design_unit_lesson(self, unit: Unit, minutes: int | None = None) -> SavedLesson:
        """単元の台本を新しく作る。拒否されたら LessonRejected、1 日の上限なら LessonLimitReached。"""
        record = LessonRecord(id=uuid.uuid4().hex, topic=unit.title, grade=unit.grade, subject=unit.subject, media=unit.media, unit=unit, minutes=minutes)
        lesson, sources = await self._design(record, self._engines["demo"])
        if not lesson.allowed:
            raise LessonRejected(lesson.refusal_reason or REFUSAL_MESSAGE)
        return SavedLesson(lesson, sources, record.references)

    async def render_unit_videos(self, lesson: Lesson, parts: list[int]) -> dict[int, bytes | VideoGenerationError]:
        """単元の映像を作る。1 本ずつ、できた中身か、失敗の理由を返す。"""
        video = self._engines["demo"].video
        if video is None:
            return {p: VideoGenerationError("動画の生成は無効です。") for p in parts}
        if not self._take_videos(len(parts)):
            return {p: VideoGenerationError("本日の動画生成の上限に達しました。") for p in parts}

        async def one(part: int) -> bytes | VideoGenerationError:
            try:
                async with self._video_slots:
                    return await video.generate(build_video_prompt(lesson, part=part))
            except VideoGenerationError as exc:
                return exc

        return dict(zip(parts, await asyncio.gather(*(one(p) for p in parts)), strict=True))

    async def render_teacher_video(self) -> bytes:
        """先生の映像を作る。作れないときは VideoGenerationError。"""
        video = self._engines["demo"].video
        if video is None:
            raise VideoGenerationError("動画の生成は無効です。")
        if not getattr(video, "uses_teacher_reference", False):
            raise VideoGenerationError("先生の参照画像（VIDEO_REFERENCE_IMAGE_PATH）が設定されていません。")
        if not self._take_videos(1):
            raise VideoGenerationError("本日の動画生成の上限に達しました。")
        async with self._video_slots:
            return await video.generate(build_teacher_prompt(), teacher=True)  # type: ignore[call-arg]

    def _take_videos(self, count: int) -> bool:
        """映像 count 本分の枠を使う。上限なら False。"""
        return self._video_budget is None or self._video_budget.take(count)

    @staticmethod
    def _refuse(record: LessonRecord, message: str) -> None:
        record.status, record.message = "refused", message

    async def _make_video(self, record: LessonRecord, lesson: Lesson, engine: Engine) -> None:
        lib_id = self._lib_id(record)
        if lib_id is None:
            return await self._build_video(record, lesson, engine, None)
        assert self._library is not None
        lock = self.unit_lock(lib_id)
        if lock.locked():
            record.video_status = "generating"  # 同じ単元の映像を、ほかの人の授業で作っている。できるのを待つ
        async with lock:
            # 待っている間に、管理画面で台本が作り直された（消された）なら、保管庫の映像はこの授業の台本と合わない。
            # 保管庫は読み書きせず、この授業の台本に合う映像を使う
            saved = self._library.load_lesson(lib_id)
            if saved is None or saved.lesson.model_dump() != lesson.model_dump():
                lib_id = None
            await self._build_video(record, lesson, engine, lib_id)

    async def _build_video(self, record: LessonRecord, lesson: Lesson, engine: Engine, lib_id: str | None) -> None:
        """映像をそろえる。lib_id があれば保管庫、なければプロンプトごとのキャッシュを使う。"""
        video, cache = engine.video, engine.cache
        if video is None or cache is None:
            record.video_status = "skipped"  # モック時・ローカル環境など
            return

        # 映像は、15 秒を 2 本（前半・後半）。授業の映像は、人物が出ない無音の映像（先生は、先生の映像と音声合成で話す）
        parts = [1, 2] if lesson.video_prompt_2_en.strip() else [1]
        found: dict[int, Path] = {}
        todo: list[tuple[int, str, str]] = []  # (何本目か, プロンプト, キャッシュのキー)
        for part in parts:
            prompt = build_video_prompt(lesson, part=part)
            key = video.cache_key(prompt)
            if lib_id is not None:
                # 単元の映像は、一度作ったら使いまわす（作り直すのは、管理画面で消したときだけ）
                assert self._library is not None
                saved = self._library.file(VIDEO_KIND[part], lib_id)
            else:
                saved = cache.get(key)
            if saved is not None:
                found[part] = saved
            else:
                todo.append((part, prompt, key))

        if todo:
            if not self._take_videos(len(todo)):
                record.video_status, record.message = "skipped", "本日の動画生成の上限に達したため、映像なしで進めます。"
                return
            record.video_status = "generating"

            async def one(part: int, prompt: str, key: str) -> tuple[int, Path]:
                async with self._video_slots:
                    data = await video.generate(prompt)
                if lib_id is not None:
                    assert self._library is not None
                    return part, self._library.put_video(VIDEO_KIND[part], lib_id, data)
                return part, cache.put(key, data)

            # 1 本が失敗しても、もう 1 本が終わるまで待つ（ロックを放したあとに、保管庫へ書き込ませない）
            results = await asyncio.gather(*(one(*t) for t in todo), return_exceptions=True)
            try:
                for result in results:
                    if isinstance(result, BaseException):
                        raise result
                    found[result[0]] = result[1]
            except VideoGenerationError as exc:
                # 動画が作れなくても授業は続けられる（台本とクイズは使える）。できた分は保管庫に残り、次は足りない分だけ作る
                log.warning("video skipped: %s", exc)
                record.video_status, record.message = "failed", "映像の生成に失敗したため、映像なしで進めます。"
                return
            except OSError:
                # 保存の失敗（ディスクの空き不足・権限など）も同じ扱い。運用で直す必要があるので、詳細をサーバーログに残す
                log.exception("video could not be saved")
                record.video_status, record.message = "failed", "映像を保存できなかったため、映像なしで進めます。"
                return
        record.video_path, record.video_path2 = found[1], found.get(2)
        record.video_status = "ready"
