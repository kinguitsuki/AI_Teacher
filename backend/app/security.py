"""アクセス制御とレート制限。

認可は「ミドルウェアでパスを見る」方式にしない（Starlette BadHost CVE-2026-48710 の教訓）。
各エンドポイントの Depends() に載せ、ルーティング結果に紐づけて判定する。
"""

import hmac
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from .config import Settings


class RateLimiter:
    """クライアント IP ごとのスライディングウィンドウ。プロセス内メモリのみ（単一インスタンス前提）。

    Cloud Run など前段にプロキシがある場合、request.client.host はプロキシのアドレスになる点に注意。
    複数インスタンスに拡張するなら、Cloud Armor や共有ストアに置き換えること。
    """

    def __init__(self, limit_per_minute: int, window_seconds: float = 60.0) -> None:
        self._limit = limit_per_minute
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "リクエストが多すぎます。少し待ってからもう一度お試しください。")
        hits.append(now)


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request) -> None:
    request.app.state.limiter.check(client_key(request))


def enforce_access_code(request: Request) -> None:
    """DEMO_ACCESS_CODE が設定されているときだけ、X-Demo-Code ヘッダーを要求する。"""
    settings: Settings = request.app.state.settings
    if settings.demo_access_code is None:
        return
    provided = request.headers.get("x-demo-code", "")
    expected = settings.demo_access_code.get_secret_value()
    # 比較時間から一致した長さが漏れないよう、定数時間で比較する
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "アクセスコードが正しくありません。")


def require_admin(request: Request) -> None:
    """管理画面の認可。ADMIN_TOKEN が未設定なら機能ごと無効（404）。パスではなく、このエンドポイントの Depends で判定する。"""
    settings: Settings = request.app.state.settings
    if settings.admin_token is None or not settings.admin_token.get_secret_value():  # 空文字も「未設定」
        raise HTTPException(status.HTTP_404_NOT_FOUND, "管理機能は無効です")
    request.app.state.limiter.check(client_key(request))
    header = request.headers.get("authorization", "")
    provided = header[7:] if header.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(provided.encode(), settings.admin_token.get_secret_value().encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "トークンが正しくありません。")
