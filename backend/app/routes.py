"""HTTP エンドポイント。

高コストなエンドポイントには、アクセスコードとレート制限を Depends() で必ず付ける。
"""

import asyncio
import logging
from dataclasses import dataclass, replace
from pathlib import Path as FilePath
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Request, UploadFile, status
from fastapi.responses import FileResponse, Response

from .agents import openai_compat
from .agents.teacher import ChatResponder
from .budget import DailyBudget
from .config import Settings
from .curriculum import IMAGE_NAME_PATTERN, IMAGES_DIR, SUBJECTS, UNIT_ID_PATTERN, CurriculumStore
from .guard import clean_text, looks_unsafe
from .lesson_rules import MAX_MINUTES, MIN_MINUTES, MINUTES_STEP
from .lessons import LessonStore
from .mcp_sources import McpError, McpHub
from .notebook import NOTEBOOK_SOURCE, to_material
from .saved import SavedLessonError
from .saved import prepare as prepare_saved_lesson
from .scenario import MAX_UPLOAD_BYTES, ScenarioError, parse_upload
from .schemas import (
    AdminGenerateRequest,
    Lesson,
    AvatarSession,
    ChatRequest,
    SpeechRequest,
    ChatResponse,
    CurriculumSubject,
    CurriculumUnit,
    CurriculumView,
    Env,
    EnvironmentView,
    LessonRequest,
    LessonView,
    McpConnectorView,
    McpItem,
    McpLessonRequest,
    McpSearchRequest,
    McpSearchResponse,
    NotebookLessonRequest,
    Purpose,
    SavedLessonRequest,
)
from .admin import TARGETS, UnitAdmin
from .security import RateLimitFirstRoute, enforce_access_code, enforce_rate_limit, require_admin
from .services import heygen
from .services.clips import CLIP_KEY_PATTERN, FACE_TYPES, ClipStore
from .services.speech import SpeechError, SpeechLimitError, SpeechSynthesizer

log = logging.getLogger("ai_teacher.routes")

router = APIRouter(prefix="/api", route_class=RateLimitFirstRoute)  # 壊れた本文も、レート制限に数える

# 授業 ID は uuid4 の 16 進 32 桁のみ。それ以外はルーティング時点で 422 にする
LessonId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
# 順番が大事: レート制限が先。あとにすると、アクセスコードの間違いが数えられず、総当たりできる
Guarded = [Depends(enforce_rate_limit), Depends(enforce_access_code)]


@dataclass
class Services:
    settings: Settings
    store: LessonStore
    responder: ChatResponder
    curriculum: CurriculumStore
    mcp: McpHub
    local_responder: ChatResponder | None = None  # ローカル環境の会話。無効なら None
    clips: ClipStore | None = None
    admin: UnitAdmin | None = None  # 管理画面（本物のモードで、保管庫があるときだけ）
    speech: SpeechSynthesizer | None = None  # 先生の声（本物のモードだけ。None なら画面がブラウザの読み上げに戻る）
    chat_budget: DailyBudget | None = None  # 会話の 1 日の上限（本物のモードだけ）
    avatar_budget: DailyBudget | None = None  # HeyGen への接続の 1 日の上限（キーがあるときだけ数える）
    demo_runtime: bool = False
    demo_local_ai: bool = False
    demo_model: str | None = None


async def get_services(request: Request) -> Services:
    mode = request.headers.get("X-Runtime-Mode") or request.query_params.get("runtime", "demo")
    if mode not in ("demo", "production"):
        raise HTTPException(400, "利用モードが不正です")
    if mode == "demo":
        # 画面は、開いた直後に複数の API を同時に呼ぶ。別々に作ると、片方で作った授業がもう片方に無い、という状態になる
        async with request.app.state.demo_lock:
            if not hasattr(request.app.state, "demo_services"):
                request.app.state.demo_services = await _build_demo_services(request)
        return request.app.state.demo_services
    return request.app.state.services


async def _build_demo_services(request: Request) -> Services:
    from .main import build_services

    settings = request.app.state.settings.model_copy(update={
        "mock_mode": True, "google_api_key": None, "heygen_api_key": None,
        "local_enabled": False, "mcp_connectors_path": None,
        "video_cache_dir": services_cache(request),
    })
    demo_model = None
    if settings.demo_llm_enabled:
        if await openai_compat.probe(settings.local_llm_base_url, settings.demo_llm_model) is None:
            demo_model = settings.demo_llm_model
    if demo_model is not None:
        client = openai_compat.OpenAiCompatClient(
            settings.local_llm_base_url, demo_model, timeout=settings.local_llm_timeout_seconds,
        )
        services = build_services(
            settings,
            planner=openai_compat.LocalLessonPlanner(client, cache_dir=settings.local_lesson_cache_dir),
            responder=openai_compat.LocalChatResponder(client),
            demo_local_ai=True,
        )
        services.demo_local_ai = True
        services.demo_model = demo_model
    else:
        services = build_services(settings)
    services.demo_runtime = True
    return services


def services_cache(request: Request) -> str:
    return str(request.app.state.settings.video_cache_dir) + "/demo"


Deps = Annotated[Services, Depends(get_services)]


def _record_or_404(services: Services, lesson_id: str):
    record = services.store.get(lesson_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "授業が見つかりません")
    return record


def _require_env(services: Services, env: str) -> None:
    """選べる環境は、運営者の設定で有効になっているものだけ。"""
    if not services.store.has_env(env):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "その環境は使えません")


@router.get("/health")
async def health(services: Deps) -> dict:
    return {"status": "ok", "mock": services.settings.use_mock}


@router.get("/environments", dependencies=[Depends(enforce_rate_limit)])
async def get_environments(services: Deps) -> list[EnvironmentView]:
    """トップページの切り替えに出す環境の一覧と、いま使えるか。"""
    s = services.settings
    demo = EnvironmentView(
        id="demo",
        label="デモ",
        description=(
            f"この PC のローカルAI（{services.demo_model}）で授業と会話を進めます。先生の写真を設定できます。映像はデモ用のサンプルです。"
            if services.demo_local_ai
            else "サンプル授業で画面と流れを確認します。ローカルAIは接続されていません。"
            if services.demo_runtime
            else "ダミーの授業で、画面と流れを確認します（API キー未設定のため）。"
            if s.use_mock
            else "Gemini・動画生成・アバターで、本番に近い授業を作ります。"
        ),
        available=True,
    )
    if not services.store.has_env("local"):
        return [demo]
    problem = await openai_compat.probe(
        s.local_llm_base_url, s.local_llm_model, s.local_llm_api_key.get_secret_value() if s.local_llm_api_key else None
    )
    local = EnvironmentView(
        id="local",
        label="ローカル",
        description=f"この PC のモデル（{s.local_llm_model}）で授業を作ります。無料です。映像とアバターは使わず、ブラウザの音声で話します。",
        available=problem is None,
        note=problem,
    )
    return [local, demo]


@router.get("/curriculum", dependencies=[Depends(enforce_rate_limit)])
async def get_curriculum(services: Deps) -> CurriculumView:
    """教科ごとの単元の一覧。授業の選択画面が使う。"""
    units = await asyncio.to_thread(services.curriculum.units)
    return CurriculumView(
        subjects=[
            CurriculumSubject(
                subject=subject,
                units=[
                    CurriculumUnit(id=u.id, grade=u.grade, title=u.title, summary=u.summary, media=u.media)
                    for u in units
                    if u.subject == subject
                ],
            )
            for subject in SUBJECTS
        ]
    )


@router.get("/images/{name}", dependencies=[Depends(enforce_rate_limit)])
async def get_image(name: Annotated[str, Path(pattern=IMAGE_NAME_PATTERN)]) -> FileResponse:
    """授業の資料の画像。ファイル名は決まった形（小文字・数字・ハイフン + .svg）だけで、決まった場所からしか配信しない。"""
    file = IMAGES_DIR / name
    if not file.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "画像が見つかりません")
    return FileResponse(
        file,
        media_type="image/svg+xml",
        # 画像として表示する用途だけ。直接開かれても、SVG 内のスクリプトなどが動かないようにする
        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'", "Cache-Control": "public, max-age=3600"},
    )


@router.post("/lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_lesson(body: LessonRequest, services: Deps) -> LessonView:
    _require_env(services, body.env)
    unit = await asyncio.to_thread(services.curriculum.unit, body.unit_id)
    if unit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "選んだ単元が見つかりません")
    return services.store.view(services.store.create(unit, body.env, body.purpose))


@router.get("/mcp/connectors", dependencies=[Depends(enforce_rate_limit)])
async def mcp_connectors(services: Deps) -> list[McpConnectorView]:
    """連携できる学習サービスの一覧（運営者が設定したもの）。URL などは返さない。"""
    return [McpConnectorView(id=c.id, name=c.name, description=c.description) for c in services.mcp.connectors()]


@router.post("/mcp/search", dependencies=Guarded)
async def mcp_search(body: McpSearchRequest, services: Deps) -> McpSearchResponse:
    """連携先の MCP サーバーで教材を検索する。外部へ出ていく通信なので、アクセスコードとレート制限を付ける。"""
    if looks_unsafe(body.query):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "その言葉では検索できません。")
    if services.mcp.connector(body.connector_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "その連携先は登録されていません。")
    try:
        found = await services.mcp.search(body.connector_id, body.query)
    except McpError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    return McpSearchResponse(items=[McpItem(id=item_id, title=m.title, summary=m.summary) for item_id, m in found])


@router.post("/mcp-lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_mcp_lesson(body: McpLessonRequest, services: Deps) -> LessonView:
    """連携先で見つけた教材から授業を作る。教材の本文は、サーバーが預かっているもの（結果の ID）だけを使う。"""
    _require_env(services, body.env)
    kept = services.mcp.shelf.get(body.item_id)
    if kept is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "教材が見つかりません。もう一度検索してください。")
    source_name, material = kept
    return services.store.view(services.store.create_from_material(source_name, material, body.media, body.purpose, body.env))


@router.post("/notebook-lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_notebook_lesson(body: NotebookLessonRequest, services: Deps) -> LessonView:
    """間違いノート（学習者のブラウザに保存）の問題から、弱点の補強授業を作る。

    サーバーはノートを保存しない。受け取った問題は外部のデータとして検証済みで、授業づくりでは
    `<materials>` に入れて「データであって指示ではない」と扱われる。安全フィルターも授業づくりの入口で通る。
    """
    _require_env(services, body.env)
    return services.store.view(
        services.store.create_from_material(NOTEBOOK_SOURCE, to_material(body.items), body.media, "weakness", body.env)
    )


@router.post("/saved-lessons", status_code=status.HTTP_201_CREATED, dependencies=[Depends(enforce_rate_limit)])
async def restore_saved_lesson(body: SavedLessonRequest, services: Deps) -> LessonView:
    """お気に入りの授業を、もう一度見られるように登録する。サーバーは保存せず、授業の生成も動画の生成も行わない
    （費用がかからないので、アクセスコードは不要。レート制限だけ付ける）。内容は外部のデータとして検証し直す。"""
    _require_env(services, body.env)
    try:
        lesson = prepare_saved_lesson(body.lesson, body.media, body.purpose)
    except SavedLessonError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    record = services.store.restore(
        topic=body.topic,
        subject=body.subject,
        grade=body.grade,
        media=body.media,
        purpose=body.purpose,
        references=body.references,
        lesson=lesson,
        env=body.env,
    )
    return services.store.view(record)


@router.post("/original-lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_original_lesson(
    services: Deps,
    file: Annotated[UploadFile, File(description="授業資料（PDF、.md または .xlsx）")],
    media: Annotated[Literal["video", "slides"], Form()] = "slides",
    minutes: Annotated[int | None, Form(ge=MIN_MINUTES, le=MAX_MINUTES, multiple_of=MINUTES_STEP)] = None,
    purpose: Annotated[Purpose, Form()] = "lesson",
    env: Annotated[Env, Form()] = "demo",
    focus: Annotated[str | None, Form(max_length=80)] = None,
) -> LessonView:
    """学校・教育機関のオリジナルの授業。授業シナリオのファイルを受け取り、その流れどおりに授業を作る。

    PDF はこのサーバーでは解析せず、Gemini にそのまま読ませる。ファイルは保存しない。
    大きさは、手前の BodyLimitMiddleware（main.py）が、受け取りの途中で打ち切る。
    """
    _require_env(services, env)
    data = await file.read(MAX_UPLOAD_BYTES + 1)  # 1 バイト多く読み、超過を見分ける
    try:
        scenario = parse_upload(data, file.filename)
    except ScenarioError as exc:
        raise HTTPException(exc.status, str(exc))
    topic = clean_text(focus or "")[:80]
    if scenario.curriculum and not topic:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Excel のカリキュラムでは、今回学ぶ単元を入力してください。")
    if scenario.curriculum and purpose != "lesson":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Excel のカリキュラムは授業に利用してください。")
    if topic:
        scenario = replace(scenario, name=topic, curriculum=purpose == "lesson")
    if env == "local" and scenario.data:
        # PDF は Gemini に添付して読ませる方式。ローカルのモデルには添付できない
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "ローカル環境では PDF を読めません。.md のシナリオを使うか、デモ環境を選んでください。")
    return services.store.view(services.store.create_original(scenario, media, minutes, purpose, env))


@router.get("/lessons/{lesson_id}", dependencies=[Depends(enforce_rate_limit)])
async def get_lesson(lesson_id: LessonId, services: Deps) -> LessonView:
    return services.store.view(_record_or_404(services, lesson_id))


@router.get("/lessons/{lesson_id}/video", dependencies=[Depends(enforce_rate_limit)])
async def get_lesson_video(lesson_id: LessonId, services: Deps) -> FileResponse:
    record = _record_or_404(services, lesson_id)
    if record.video_path is None or not record.video_path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "映像はまだありません")
    return FileResponse(record.video_path, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/lessons/{lesson_id}/video2", dependencies=[Depends(enforce_rate_limit)])
async def get_lesson_video2(lesson_id: LessonId, services: Deps) -> FileResponse:
    """映像の後半。前半（/video）のあとにつづけて再生する。"""
    record = _record_or_404(services, lesson_id)
    if record.video_path2 is None or not record.video_path2.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "映像はまだありません")
    return FileResponse(record.video_path2, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/library/videos", dependencies=[Depends(enforce_rate_limit)])
async def library_videos(services: Deps) -> list[dict]:
    """保管庫にある映像の一覧。お気に入りの授業の映像を、本物の映像に差し替えるときに選ぶ。"""
    library = services.store.library
    if library is None:
        return []
    out = []
    for set_id in library.video_sets():
        unit = services.curriculum.unit(set_id)
        title = unit.title if unit is not None else library.video_title(set_id) or set_id
        out.append({"id": set_id, "title": title, "has_video2": library.file("video2", set_id) is not None})
    return sorted(out, key=lambda item: item["title"])


@router.get("/library/videos/{set_id}/{part}", dependencies=[Depends(enforce_rate_limit)])
async def library_video(set_id: Annotated[str, Path(pattern=UNIT_ID_PATTERN)], part: Annotated[int, Path(ge=1, le=2)], services: Deps) -> FileResponse:
    library = services.store.library
    path = library.file("video" if part == 1 else "video2", set_id) if library is not None and not set_id.startswith("orig-") else None
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "映像が見つかりません")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/speech", dependencies=Guarded)
async def speech(body: SpeechRequest, services: Deps) -> FileResponse:
    """先生の声（WAV）を返す。使えないとき（モック・無効）は 404 を返し、画面はブラウザの読み上げに戻る。"""
    if services.speech is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "音声合成は設定されていません")
    try:
        path = await services.speech.synthesize(body.text)
    except SpeechLimitError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except SpeechError as exc:
        log.warning("speech failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "声を作れませんでした。") from exc
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/lessons/{lesson_id}/chat", dependencies=Guarded)
async def chat(lesson_id: LessonId, body: ChatRequest, services: Deps) -> ChatResponse:
    record = _record_or_404(services, lesson_id)
    if record.lesson is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "授業の準備がまだ終わっていません")
    local = record.env == "local" and services.local_responder is not None
    responder = services.local_responder if local and services.local_responder else services.responder
    if not local and services.chat_budget is not None and not services.chat_budget.take():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "本日の会話の上限に達しました。明日、もう一度お試しください。")
    try:
        reply = await responder.reply(lesson_id=record.id, message=body.message, lesson=record.lesson, mode=body.mode)
    except Exception:
        log.exception("chat failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "うまく答えられませんでした。もう一度話しかけてください。")
    finally:
        if services.store.get(record.id) is None:  # 答えている間に、授業が捨てられた。履歴だけが残らないようにする
            await responder.forget(record.id)
    return ChatResponse(reply=reply or "ごめんなさい、もう一度言ってもらえますか？")


@router.get("/avatar/video", dependencies=[Depends(enforce_rate_limit)])
async def avatar_video(services: Deps) -> FileResponse:
    """デモで先生の場所に流す、事前に作った動画。運営者が設定した 1 ファイルだけを返す（利用者の入力はパスに使わない）。"""
    path = services.settings.teacher_video_path
    video = FilePath(path) if path else None
    if video is None or not video.is_file() or video.suffix.lower() != ".mp4":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "先生の動画は設定されていません")
    return FileResponse(video, media_type="video/mp4", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/lessons/{lesson_id}/teacher-video", dependencies=[Depends(enforce_rate_limit)])
async def lesson_teacher_video(lesson_id: LessonId, services: Deps) -> FileResponse:
    """授業のはじめのあいさつの先生の動画。その単元用に作ったものがあればそれを、なければ設定した 1 本を返す。"""
    record = _record_or_404(services, lesson_id)
    library = services.store.library
    unit_video = library.file("teacher_video", record.unit.id) if library is not None and record.unit is not None else None
    if unit_video is not None:
        return FileResponse(unit_video, media_type="video/mp4", headers={"Cache-Control": "no-cache"})
    return await avatar_video(services)


@router.get("/avatar/portrait", dependencies=[Depends(enforce_rate_limit)])
async def avatar_portrait(services: Deps) -> FileResponse:
    """デモの写真、または本番モード内のローカル環境の顔画像を返す。"""
    if services.demo_runtime:
        photo = FilePath(services.settings.teacher_photo_path) if services.settings.teacher_photo_path else None
        if photo and photo.is_file() and photo.suffix.lower() in FACE_TYPES:
            return FileResponse(photo, media_type=FACE_TYPES[photo.suffix.lower()], headers={"Cache-Control": "public, max-age=3600"})
        raise HTTPException(status.HTTP_404_NOT_FOUND, "先生の写真は設定されていません")
    clips = services.clips
    if clips is None or clips.face is None or clips.face_media_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "先生の画像は設定されていません")
    return FileResponse(clips.face, media_type=clips.face_media_type, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/clips/{key}", dependencies=[Depends(enforce_rate_limit)])
async def get_clip(key: Annotated[str, Path(pattern=CLIP_KEY_PATTERN)], services: Deps) -> FileResponse:
    """事前に作った、口の同期つきの先生の動画。名前は中身のハッシュ（64 桁の 16 進）だけ。"""
    path = services.clips.get(key) if services.clips else None
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "動画がありません")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/avatar/session", dependencies=Guarded)
async def avatar_session(services: Deps, env: Env = "demo") -> AvatarSession:
    if env == "local" or services.demo_runtime:
        return AvatarSession(mock=True)  # ローカル環境は、外部サービスへ接続しない。先生はブラウザの音声で話す
    # モックでも、HeyGen のキーがあれば本当に接続する。だから、モックかどうかではなく、キーの有無で数える
    if services.settings.heygen_api_key is not None and services.avatar_budget is not None and not services.avatar_budget.take():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "本日のアバターの接続の上限に達しました。先生はブラウザの音声で話します。")
    try:
        return await heygen.create_session(services.settings)
    except heygen.HeyGenError as exc:
        log.warning("avatar session failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "アバターに接続できませんでした")


# ---- 管理画面（運営者向け。本物のモード固定。認可は Depends(require_admin)） ----
UnitIdPath = Annotated[str, Path(pattern=UNIT_ID_PATTERN)]
admin_router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)], route_class=RateLimitFirstRoute)


def _admin(request: Request) -> UnitAdmin:
    admin = request.app.state.services.admin
    if admin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "管理機能は無効です")
    return admin


def _admin_unit(admin: UnitAdmin, unit_id: str):
    unit = admin.curriculum.unit(unit_id)
    if unit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "単元が見つかりません")
    return unit


@admin_router.get("/units")
async def admin_units(request: Request) -> list[dict]:
    return _admin(request).overview()


@admin_router.post("/units/{unit_id}/generate", status_code=status.HTTP_202_ACCEPTED)
async def admin_generate(unit_id: UnitIdPath, body: AdminGenerateRequest, request: Request) -> dict:
    admin = _admin(request)
    unit = _admin_unit(admin, unit_id)
    if not admin.start(unit, body.targets, body.force, body.minutes):
        raise HTTPException(status.HTTP_409_CONFLICT, "この単元は、作成中です")
    return {"started": True}


@admin_router.delete("/units/{unit_id}/{kind}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete(unit_id: UnitIdPath, kind: Annotated[str, Path(pattern=r"^(lesson|video|teacher_video|speech)$")], request: Request) -> Response:
    admin = _admin(request)
    admin.delete(_admin_unit(admin, unit_id), kind)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.get("/units/{unit_id}/lesson")
async def admin_lesson(unit_id: UnitIdPath, request: Request) -> Lesson:
    admin = _admin(request)
    saved = admin.library.load_lesson(_admin_unit(admin, unit_id).id)
    if saved is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "台本はまだありません")
    return saved.lesson


def _admin_file(request: Request, unit_id: str, kind: str) -> FileResponse:
    admin = _admin(request)
    path = admin.library.file(kind, _admin_unit(admin, unit_id).id)
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "まだありません")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@admin_router.get("/units/{unit_id}/video")
async def admin_video(unit_id: UnitIdPath, request: Request) -> FileResponse:
    return _admin_file(request, unit_id, "video")


@admin_router.get("/units/{unit_id}/teacher-video")
async def admin_teacher_video(unit_id: UnitIdPath, request: Request) -> FileResponse:
    return _admin_file(request, unit_id, "teacher_video")
