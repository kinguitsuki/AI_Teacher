"""アクセス制御とレート制限。

認可は「ミドルウェアでパスを見る」方式にしない（Starlette BadHost CVE-2026-48710 の教訓）。
各エンドポイントの Depends() に載せ、ルーティング結果に紐づけて判定する。
"""

import hmac
import time
from collections import deque
from collections.abc import Callable, Coroutine
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from typing import Any

from fastapi import HTTPException, Request, Response, status
from fastapi.routing import APIRoute

from .config import Settings


class RateLimiter:
    """クライアント IP ごとのスライディングウィンドウ。プロセス内メモリのみ（単一インスタンス前提）。

    前段にプロキシがある場合は、TRUSTED_PROXIES を設定しないと、全員が同じ接続元になる（client_key を参照）。
    複数インスタンスに拡張するなら、Cloud Armor や共有ストアに置き換えること。
    """

    def __init__(self, limit_per_minute: int, window_seconds: float = 60.0) -> None:
        self._limit = limit_per_minute
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._swept_at = time.monotonic()

    def _sweep(self, now: float) -> None:
        """期限の切れた接続元を捨てる（来た IP の数だけメモリが増え続けないように）。1 ウィンドウに 1 回だけ。"""
        if now - self._swept_at <= self._window:
            return
        self._swept_at = now
        self._hits = {k: hits for k, hits in self._hits.items() if hits and now - hits[-1] <= self._window}

    def ensure_allowed(self, key: str) -> None:
        """上限に達していれば 429。回数は増やさない。"""
        now = time.monotonic()
        self._sweep(now)
        hits = self._hits.get(key)
        if hits is None:
            return
        while hits and now - hits[0] > self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "リクエストが多すぎます。少し待ってからもう一度お試しください。")

    def record(self, key: str) -> None:
        self._hits.setdefault(key, deque()).append(time.monotonic())

    def check(self, key: str) -> None:
        self.ensure_allowed(key)
        self.record(key)


Networks = tuple[IPv4Network | IPv6Network, ...]


def parse_proxies(value: str) -> Networks:
    """TRUSTED_PROXIES（IP か CIDR のカンマ区切り）を読む。書き間違いは、起動時に失敗させる。"""
    try:
        return tuple(ip_network(part.strip(), strict=False) for part in value.split(",") if part.strip())
    except ValueError as exc:
        raise RuntimeError("TRUSTED_PROXIES は、IP アドレスか CIDR をカンマ区切りで書いてください") from exc


def _is_trusted(host: str, proxies: Networks) -> bool:
    address = ip_address(host)
    address = getattr(address, "ipv4_mapped", None) or address
    return any(address in network for network in proxies)


def client_key(request: Request) -> str:
    """レート制限で数える接続元。X-Forwarded-For は、信頼するプロキシから来たときだけ、右（自分に近い側）から順に見る。

    左側は利用者が好きに書けるので使わない。信頼するプロキシではない、最初のアドレスを接続元とする。
    """
    host = request.client.host if request.client else "unknown"
    proxies: Networks = request.app.state.trusted_proxies
    if not proxies:
        return host
    hops = [h.strip() for value in request.headers.getlist("x-forwarded-for") for h in value.split(",")]
    try:
        while hops and _is_trusted(host, proxies):
            candidate = hops.pop()
            ip_address(candidate)  # 形の崩れた値は使わない
            host = candidate
    except ValueError:
        pass
    return host


_COUNTED = "ai_teacher.rate_limit_counted"  # scope はリクエストごとに新しい


def enforce_rate_limit(request: Request) -> None:
    """接続元の回数を 1 つ増やし、上限なら 429。同じリクエストで 2 回呼ばれても（RateLimitFirstRoute と Depends）、1 回だけ数える。"""
    if request.scope.get(_COUNTED):
        return
    request.scope[_COUNTED] = True
    request.app.state.limiter.check(client_key(request))


def enforce_access_code(request: Request) -> None:
    """DEMO_ACCESS_CODE が設定されているときだけ、X-Demo-Code ヘッダーを要求する。"""
    settings: Settings = request.app.state.settings
    if settings.demo_access_code is None:
        return
    provided = request.headers.get("x-demo-code", "")
    _verify_secret(request, provided, settings.demo_access_code.get_secret_value(), "アクセスコードが正しくありません。")


def _verify_secret(request: Request, provided: str, expected: str, message: str) -> None:
    """合言葉の照合。間違いが続いた接続元は、正しい値でもしばらく断る（当たったかどうかを教えないため）。"""
    failures: RateLimiter = request.app.state.failure_limiter
    key = client_key(request)
    failures.ensure_allowed(key)
    # 比較時間から一致した長さが漏れないよう、定数時間で比較する
    if hmac.compare_digest(provided.encode(), expected.encode()):
        return
    if provided:  # 未入力は「推測」ではないので、数えない
        failures.record(key)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, message)


def require_admin(request: Request) -> None:
    """管理画面の認可。ADMIN_TOKEN が未設定なら機能ごと無効（404）。パスではなく、このエンドポイントの Depends で判定する。"""
    settings: Settings = request.app.state.settings
    if settings.admin_token is None or not settings.admin_token.get_secret_value():  # 空文字も「未設定」
        raise HTTPException(status.HTTP_404_NOT_FOUND, "管理機能は無効です")
    enforce_rate_limit(request)
    header = request.headers.get("authorization", "")
    provided = header[7:] if header.lower().startswith("bearer ") else ""
    _verify_secret(request, provided, settings.admin_token.get_secret_value(), "トークンが正しくありません。")


class RateLimitFirstRoute(APIRoute):
    """レート制限を、本文を読む前に行うルート。

    FastAPI は Depends より先に本文を読むので、壊れた JSON などは、Depends だけでは数えられずに終わる。
    対象は、レート制限を Depends に載せたルートだけ（パスでは判定しない）。
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()
        if not any(d.call in (enforce_rate_limit, require_admin) for d in self.dependant.dependencies):
            return handler

        async def limited(request: Request) -> Response:
            enforce_rate_limit(request)
            return await handler(request)

        return limited
