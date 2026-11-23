"""FastAPI アプリの組み立て。

`create_app` に設定と各サービスを渡せるようにしてあり、テストでは偽物に差し替える。
起動: python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
注意: `adk web` は開発専用。このアプリでは起動しない（ADK CVE-2026-79696 の教訓）。
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .agents.mock import MockChatResponder, MockLessonPlanner
from .agents.openai_compat import LocalChatResponder, LocalLessonPlanner, OpenAiCompatClient
from .agents.teacher import AdkChatResponder, AdkLessonPlanner, ChatResponder, LessonPlanner
from .config import Settings, export_google_credentials, get_settings
from .curriculum import CurriculumStore, Embedder, GeminiEmbedder, Retriever
from .lessons import Engine, LessonStore
from .mcp_demo import build_demo_hub
from .mcp_sources import McpHub, build_hub, load_connectors
from .routes import Services, admin_router, router
from .scenario import MAX_UPLOAD_BYTES
from .services.clips import ClipStore
from .security import RateLimiter
from .admin import UnitAdmin
from .services.library import Library
from .services.speech import GeminiSpeech, SpeechSynthesizer
from .services.video import MockVideoGenerator, OmniVideoGenerator, VideoCache, VideoGenerator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
_MAX_REFERENCE_BYTES = 4 * 1024 * 1024  # 参照画像の大きさの上限（インラインで送るため）


def _load_reference_image(path: str | None) -> tuple[bytes | None, str]:
    """先生の参照画像を読む。無い・大きすぎる・形式が違うときは、使わずに続ける（運営者の置いたファイルだけを読む）。"""
    if not path:
        return None, "image/png"
    file = Path(path)
    mime = _IMAGE_TYPES.get(file.suffix.lower())
    if mime is None or not file.is_file():
        if file.exists() or mime is None:
            logging.getLogger("ai_teacher.video").warning("先生の参照画像を使いません（PNG / JPEG のファイルのみ）")
        return None, "image/png"
    if file.stat().st_size > _MAX_REFERENCE_BYTES:
        logging.getLogger("ai_teacher.video").warning("先生の参照画像が大きすぎるため、使いません")
        return None, mime
    return file.read_bytes(), mime


def build_services(
    settings: Settings,
    planner: LessonPlanner | None = None,
    responder: ChatResponder | None = None,
    video_generator: VideoGenerator | None = None,
    cache: VideoCache | None = None,
    embedder: Embedder | None = None,
    mcp: McpHub | None = None,
    local_planner: LessonPlanner | None = None,
    local_responder: ChatResponder | None = None,
    demo_local_ai: bool = False,
    speech: SpeechSynthesizer | None = None,
) -> Services:
    """モックか本物かをここで決める。各引数を渡すと、その部分だけを上書きできる（テスト用）。"""
    curriculum = CurriculumStore(settings.curriculum_db_path)
    if curriculum.seed_if_empty(settings.curriculum_seed_path) == 0 and not settings.curriculum_seed_path:
        curriculum.seed_missing()  # 同梱の教材が増えたとき、既存の DB にも足す（運営者の独自教材には混ぜない）

    if settings.use_mock:
        planner = planner or MockLessonPlanner()
        responder = responder or MockChatResponder()
        video_generator = video_generator or MockVideoGenerator(settings.mock_video_delay_seconds)
        cache = cache or VideoCache(settings.video_cache_dir)
    else:
        if settings.google_api_key is None:
            raise RuntimeError("MOCK_MODE=false には GOOGLE_API_KEY が必要です")
        export_google_credentials(settings)
        planner = planner or AdkLessonPlanner(settings.lesson_model, timeout=settings.agent_timeout_seconds)
        responder = responder or AdkChatResponder(settings.chat_model, timeout=settings.agent_timeout_seconds)
        if video_generator is None and settings.video_enabled:
            reference, mime = _load_reference_image(settings.video_reference_image_path)
            video_generator = OmniVideoGenerator(
                reference_image=reference,
                reference_mime=mime,
                api_key=settings.google_api_key.get_secret_value(),
                model=settings.video_model,
                resolution=settings.video_resolution,
                timeout=settings.video_timeout_seconds,
                duration_seconds=settings.video_duration_seconds,
            )
        cache = cache or VideoCache(settings.video_cache_dir)
        if speech is None and settings.tts_enabled:
            speech = GeminiSpeech(
                settings.google_api_key.get_secret_value(),
                settings.tts_model,
                settings.tts_voice,
                settings.tts_cache_dir,
                timeout=settings.tts_timeout_seconds,
            )
        embedder = embedder or GeminiEmbedder(settings.google_api_key.get_secret_value(), settings.embedding_model)

    # モックでは埋め込みを使わず、文字の重なりで検索する（キーなしでも RAG の流れが動く）
    retriever = Retriever(curriculum, embedder, top_k=settings.retrieval_top_k)

    # ローカル環境（この PC の Qwen など）。起動時には接続しない（Ollama が後から起動してもよい）。映像は作らない
    local_engine = None
    if settings.local_enabled:
        if local_planner is None or local_responder is None:
            client = OpenAiCompatClient(
                settings.local_llm_base_url,
                settings.local_llm_model,
                settings.local_llm_api_key.get_secret_value() if settings.local_llm_api_key else None,
                settings.local_llm_timeout_seconds,
            )
            lesson_cache = settings.local_lesson_cache_dir or None
            local_planner = local_planner or LocalLessonPlanner(client, cache_dir=lesson_cache)
            local_responder = local_responder or LocalChatResponder(client)
        local_engine = Engine(local_planner, None, None)

    library = Library(settings.library_dir) if (not settings.use_mock and settings.library_dir) else None
    clip_store = ClipStore(settings.clip_dir, settings.lipsync_face_path, settings.lipsync_voice)
    store = LessonStore(
        local=local_engine,
        clips=clip_store,
        planner=planner,
        retriever=retriever,
        video_generator=video_generator,
        cache=cache,
        max_stored=settings.max_stored_lessons,
        max_videos_per_day=settings.max_videos_per_day,
        library=library,
        original_library=settings.original_lesson_library,
        mock=settings.use_mock,
        demo_local_ai=demo_local_ai,
    )
    if mcp is None:
        if settings.mcp_connectors_path:
            mcp = build_hub(load_connectors(settings.mcp_connectors_path))
        else:
            mcp = build_demo_hub() if settings.use_mock else McpHub({})  # 本物のモードで設定が無ければ、連携なし
    admin = UnitAdmin(store, library, curriculum, speech) if library is not None else None
    return Services(
        settings=settings, store=store, responder=responder, curriculum=curriculum, mcp=mcp, local_responder=local_responder if local_engine else None, clips=clip_store, speech=speech, admin=admin
    )


def create_app(settings: Settings | None = None, **overrides) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # LessonStore は asyncio.Semaphore を持つため、イベントループが動いてから作る
        app.state.services = build_services(settings, **overrides)
        yield

    app = FastAPI(
        title="AI Teacher",
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    app.state.settings = settings
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)

    # 外側から順に: Host 検証 -> CORS -> セキュリティヘッダー
    app.add_middleware(SecurityHeadersMiddleware)
    # multipart の枠（境界・項目名）の分を見込んで、ファイルの上限より少し大きく取る
    app.add_middleware(UploadLimitMiddleware, max_bytes=MAX_UPLOAD_BYTES + 64 * 1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,  # ワイルドカードは使わない
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Demo-Code", "X-Runtime-Mode", "Authorization"],
        allow_credentials=False,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.hosts)

    app.include_router(router)
    app.include_router(admin_router)
    return app


class UploadLimitMiddleware:
    """授業シナリオのアップロードだけ、受け取る大きさを制限する（純 ASGI 実装）。認可の判断はここでは行わない。

    ルートの処理が始まる前に、multipart の解析（一時ファイルへの書き出し）が先に進むため、
    ここで「宣言された大きさ」と「実際に受け取った大きさ」の両方を見て、超えたら打ち切る。
    """

    PATH = "/api/original-lessons"

    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.PATH:
            await self.app(scope, receive, send)
            return

        too_large = HTTPException(413, "ファイルが大きすぎます（5MB まで）。")
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await JSONResponse({"detail": too_large.detail}, status_code=413)(scope, receive, send)
            return

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise too_large  # HTTPException は FastAPI がそのまま 413 にする
            return message

        await self.app(scope, limited_receive, send)


class SecurityHeadersMiddleware:
    """全レスポンスに基本的なセキュリティヘッダーを付ける（純 ASGI 実装）。認可の判断はここでは行わない。"""

    HEADERS = {
        b"x-content-type-options": b"nosniff",
        b"referrer-policy": b"no-referrer",
        b"x-frame-options": b"DENY",
        b"cache-control": b"no-store",  # 動画など個別に指定したルートは、そちらを優先する
    }

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                present = {k.lower() for k, _ in headers}
                for name, value in self.HEADERS.items():
                    if name not in present:
                        headers.append((name, value))
            await send(message)

        await self.app(scope, receive, send_with_headers)


app = create_app()
