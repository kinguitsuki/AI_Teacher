"""HTTP エンドポイント。

高コストなエンドポイントには、アクセスコードとレート制限を Depends() で必ず付ける。
"""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from fastapi.responses import FileResponse

from .agents.teacher import ChatResponder
from .config import Settings
from .lessons import LessonStore
from .schemas import AvatarSession, ChatRequest, ChatResponse, LessonRequest, LessonView
from .security import enforce_access_code, enforce_rate_limit
from .services import heygen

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


def get_services(request: Request) -> Services:
    return request.app.state.services


Deps = Annotated[Services, Depends(get_services)]


def _record_or_404(services: Services, lesson_id: str):
    record = services.store.get(lesson_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "授業が見つかりません")
    return record


@router.get("/health")
async def health(services: Deps) -> dict:
    return {"status": "ok", "mock": services.settings.use_mock}


@router.post("/lessons", status_code=status.HTTP_202_ACCEPTED, dependencies=Guarded)
async def create_lesson(body: LessonRequest, services: Deps) -> LessonView:
    record = services.store.create(body.topic, body.grade)
    return services.store.view(record)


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
    try:
        reply = await services.responder.reply(lesson_id=record.id, message=body.message, lesson=record.lesson)
    except Exception:
        log.exception("chat failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "うまく答えられませんでした。もう一度話しかけてください。")
    return ChatResponse(reply=reply or "ごめんなさい、もう一度言ってもらえますか？")


@router.post("/avatar/session", dependencies=Guarded)
async def avatar_session(services: Deps) -> AvatarSession:
    try:
        return await heygen.create_session(services.settings)
    except heygen.HeyGenError as exc:
        log.warning("avatar session failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "アバターに接続できませんでした")
