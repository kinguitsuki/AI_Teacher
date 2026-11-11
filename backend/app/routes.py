"""HTTP エンドポイント。

高コストなエンドポイントには、アクセスコードとレート制限を Depends() で必ず付ける。
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Request, UploadFile, status
from fastapi.responses import FileResponse

from .agents import openai_compat
from .agents.teacher import ChatResponder
from .config import Settings
from .curriculum import IMAGE_NAME_PATTERN, IMAGES_DIR, SUBJECTS, CurriculumStore
from .guard import looks_unsafe
from .lesson_rules import MAX_MINUTES, MIN_MINUTES, MINUTES_STEP
from .lessons import LessonStore
from .mcp_sources import McpError, McpHub
from .scenario import MAX_UPLOAD_BYTES, ScenarioError, parse_upload
from .schemas import (
    AvatarSession,
    ChatRequest,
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
    Purpose,
)
from .security import enforce_access_code, enforce_rate_limit
from .services import heygen
from .services.clips import CLIP_KEY_PATTERN, ClipStore

log = logging.getLogger("ai_teacher.routes")

router = APIRouter(prefix="/api")

# 授業 ID は uuid4 の 16 進 32 桁のみ。それ以外はルーティング時点で 422 にする
LessonId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
Guarded = [Depends(enforce_access_code), Depends(enforce_rate_limit)]


@dataclass
class Services:
    settings: Settings
    store: LessonStore
    responder: ChatResponder
    curriculum: CurriculumStore
    mcp: McpHub
    local_responder: ChatResponder | None = None  # ローカル環境の会話。無効なら None
    clips: ClipStore | None = None
    demo_runtime: bool = False


def get_services(request: Request) -> Services:
    mode = request.headers.get("X-Runtime-Mode") or request.query_params.get("runtime", "demo")
    if mode not in ("demo", "production"):
        raise HTTPException(400, "利用モードが不正です")
    if mode == "demo":
        if not hasattr(request.app.state, "demo_services"):
            from .main import build_services
            settings = request.app.state.settings.model_copy(update={
                "mock_mode": True, "google_api_key": None, "heygen_api_key": None,
                "local_enabled": False, "mcp_connectors_path": None,
                "video_cache_dir": services_cache(request),
            })
            request.app.state.demo_services = build_services(settings)
            request.app.state.demo_services.demo_runtime = True
        return request.app.state.demo_services
    return request.app.state.services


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
            "ダミーの授業で、画面と流れを確認します（API キー未設定のため）。"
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
    return services.store.view(services.store.create(unit, body.env))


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


@router.post("/original-lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_original_lesson(
    services: Deps,
    file: Annotated[UploadFile, File(description="授業シナリオ（PDF または .md）")],
    media: Annotated[Literal["video", "slides"], Form()] = "slides",
    minutes: Annotated[int | None, Form(ge=MIN_MINUTES, le=MAX_MINUTES, multiple_of=MINUTES_STEP)] = None,
    purpose: Annotated[Purpose, Form()] = "lesson",
    env: Annotated[Env, Form()] = "demo",
) -> LessonView:
    """学校・教育機関のオリジナルの授業。授業シナリオのファイルを受け取り、その流れどおりに授業を作る。

    PDF はこのサーバーでは解析せず、Gemini にそのまま読ませる。ファイルは保存しない。
    大きさは、手前の UploadLimitMiddleware（main.py）が、受け取りの途中で打ち切る。
    """
    _require_env(services, env)
    data = await file.read(MAX_UPLOAD_BYTES + 1)  # 1 バイト多く読み、超過を見分ける
    try:
        scenario = parse_upload(data, file.filename)
    except ScenarioError as exc:
        raise HTTPException(exc.status, str(exc))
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


@router.post("/lessons/{lesson_id}/chat", dependencies=Guarded)
async def chat(lesson_id: LessonId, body: ChatRequest, services: Deps) -> ChatResponse:
    record = _record_or_404(services, lesson_id)
    if record.lesson is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "授業の準備がまだ終わっていません")
    responder = services.local_responder if record.env == "local" and services.local_responder else services.responder
    try:
        reply = await responder.reply(lesson_id=record.id, message=body.message, lesson=record.lesson)
    except Exception:
        log.exception("chat failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "うまく答えられませんでした。もう一度話しかけてください。")
    return ChatResponse(reply=reply or "ごめんなさい、もう一度言ってもらえますか？")


@router.get("/avatar/portrait", dependencies=[Depends(enforce_rate_limit)])
async def avatar_portrait(services: Deps) -> FileResponse:
    """ローカル環境の先生の顔画像。運営者が設定した 1 枚だけを返す（パスを受け取らない）。"""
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
    try:
        return await heygen.create_session(services.settings)
    except heygen.HeyGenError as exc:
        log.warning("avatar session failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "アバターに接続できませんでした")
