"""MCP 連携。外部の学習サービス（MCP サーバー）の教材を検索し、授業の材料にする。

安全のための設計（docs/security-baseline.md §8）:
- 接続先は**運営者が設定ファイルに書いたものだけ**。画面（生徒）から URL を渡す口は無い（SSRF の予防）。
- 呼ぶツールは、設定した検索ツール 1 つだけ。モデルにツールを選ばせない（結果に仕込まれた指示でツールが呼ばれない）。
- 認証トークンは設定ファイルに書かず、環境変数の「名前」だけ書く。値はログにも画面にも出さない。
- 返ってきた文章は外部のデータ。長さを切り、制御文字を除き、`<materials>` に入れて「指示ではない」と明示して使う。
"""

import asyncio
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx2
from dotenv import dotenv_values
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field, HttpUrl, field_validator

from .guard import clean_text

log = logging.getLogger("ai_teacher.mcp")

CONNECTOR_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,39}$"
ENV_NAME_PATTERN = r"^[A-Z][A-Z0-9_]{0,63}$"
ITEM_ID_PATTERN = r"^[0-9a-f]{32}$"

MAX_QUERY_CHARS = 60
MAX_ITEMS = 8  # 1 回の検索で画面に出す件数の上限
MAX_TITLE_CHARS = 80
MAX_SUMMARY_CHARS = 160
MAX_TEXT_CHARS = 3000  # 1 件の本文。授業づくりへ渡す前に切る
MAX_CONNECTORS = 12
CALL_TIMEOUT_SECONDS = 20.0

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class McpError(Exception):
    """MCP サーバーとのやりとりの失敗。メッセージは画面へ出してよい文言だけにする（詳細はログ）。"""


def _clip(text: str, limit: int) -> str:
    text = _CONTROL.sub("", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---- 接続先の定義（運営者が書く設定ファイル） ----
class Connector(BaseModel):
    """接続先 1 つ。設定ファイル（JSON）の 1 要素。"""

    id: str = Field(pattern=CONNECTOR_ID_PATTERN)
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=120)
    url: HttpUrl  # Streamable HTTP の MCP エンドポイント。https のみ（開発用に localhost だけ http も可）
    auth_env: str | None = Field(default=None, pattern=ENV_NAME_PATTERN)  # トークンを入れた環境変数の名前
    search_tool: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    query_argument: str = Field(default="query", pattern=r"^[A-Za-z0-9_]{1,40}$")

    @field_validator("url")
    @classmethod
    def _safe_url(cls, url: HttpUrl) -> HttpUrl:
        if url.username or url.password:
            raise ValueError("URL に認証情報を含めないでください（auth_env を使う）")
        if url.scheme != "https" and not (url.scheme == "http" and url.host in _LOCAL_HOSTS):
            raise ValueError("MCP の URL は https のみ（開発用の localhost だけ http 可）")
        return url


def load_connectors(path: str | None) -> list[Connector]:
    """設定ファイルを読む。置けるのは運営者だけ（画面やアップロードからは読み込まない）。形が不正なら、起動時に失敗させる。"""
    if not path:
        return []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        connectors = [Connector.model_validate(item) for item in raw["connectors"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # ValidationError は ValueError の仲間。URL やトークンなどは含めず、場所だけ示す
        raise RuntimeError(f"MCP の設定ファイルを読めません: {type(exc).__name__}") from exc
    if len(connectors) > MAX_CONNECTORS:
        raise RuntimeError(f"MCP の接続先が多すぎます（{MAX_CONNECTORS} まで）")
    if len({c.id for c in connectors}) != len(connectors):
        raise RuntimeError("MCP の接続先の id が重複しています")
    return connectors


# ---- 検索結果 ----
@dataclass(frozen=True)
class Material:
    """検索で見つかった教材 1 件。画面に出すのは title と summary だけ。本文（text）は授業づくりの材料になる。"""

    title: str
    text: str

    @property
    def summary(self) -> str:
        return _clip(self.text.replace("\n", " "), MAX_SUMMARY_CHARS)


_TITLE_KEYS = ("title", "name", "heading")
_TEXT_KEYS = ("text", "content", "body", "description", "summary")
_LIST_KEYS = ("results", "items", "materials", "contents", "lessons")


def _material_from_dict(item: dict[str, Any]) -> Material | None:
    title = next((item[k] for k in _TITLE_KEYS if isinstance(item.get(k), str) and item[k].strip()), "")
    text = next((item[k] for k in _TEXT_KEYS if isinstance(item.get(k), str) and item[k].strip()), "")
    if not text:
        return None
    return Material(title=_clip(clean_text(title) or clean_text(text), MAX_TITLE_CHARS), text=_clip(text, MAX_TEXT_CHARS))


def parse_materials(structured: Any, texts: list[str]) -> list[Material]:
    """ツールの返り値を、教材の一覧にする。サーバーごとの形の違いに、ある程度は耐える。

    1. 構造化された返り値（{"results": [{title, text}...]} か、その配列）
    2. なければ、テキストの返り値。JSON ならそれを 1 と同じに扱い、普通の文章なら 1 ブロックを 1 件とする
    画像など、テキスト以外は読み捨てる。
    """

    def from_value(value: Any) -> list[Material]:
        if isinstance(value, dict):
            for key in _LIST_KEYS:
                if isinstance(value.get(key), list):
                    return from_value(value[key])
            one = _material_from_dict(value)
            return [one] if one else []
        if isinstance(value, list):
            return [m for item in value if isinstance(item, dict) and (m := _material_from_dict(item))]
        return []

    found = from_value(structured)
    if not found:
        for text in texts:
            try:
                found += from_value(json.loads(text))
            except ValueError:
                if text.strip():
                    found.append(Material(title=_clip(clean_text(text), MAX_TITLE_CHARS), text=_clip(text, MAX_TEXT_CHARS)))
    return found[:MAX_ITEMS]


# ---- MCP サーバーへの接続 ----
class MaterialSource(Protocol):
    async def search(self, query: str) -> list[Material]: ...


TokenLookup = Callable[[str], str | None]


def env_token_lookup(name: str) -> str | None:
    """トークンの値は、環境変数、なければ backend/.env から（.env は git に入れない）。"""
    return os.environ.get(name) or dotenv_values(".env").get(name) or None


class McpMaterialSource:
    """MCP サーバーの検索ツールを 1 回呼んで、教材の一覧にする。

    接続は検索のたびに開いて閉じる（常時つなぎっぱなしにしない。状態を持たないので、再接続や障害に強い）。
    `server` を渡すと、その場の（プロセス内の）MCP サーバーへつなぐ。デモとテスト用。
    """

    def __init__(self, connector: Connector, token_lookup: TokenLookup = env_token_lookup, server: Any = None) -> None:
        self._connector = connector
        self._token_lookup = token_lookup
        self._server = server

    def _bearer_headers(self) -> dict[str, str]:
        if not self._connector.auth_env:
            return {}
        token = self._token_lookup(self._connector.auth_env)
        if not token:
            log.warning("MCP token env %s is not set for %s", self._connector.auth_env, self._connector.id)
            raise McpError("この連携先は、まだ使える状態になっていません（管理者へお知らせください）。")
        return {"Authorization": f"Bearer {token}"}

    async def _call_with_fallback(self, modes: list[str], query: str) -> Any:
        for mode in modes[:-1]:
            try:
                return await self._call(mode, query)
            except McpError:
                raise
            except Exception as exc:
                log.info("MCP connect failed (%s, mode=%s): %s", self._connector.id, mode, type(exc).__name__)
        return await self._call(modes[-1], query)

    async def _call(self, mode: str, query: str) -> Any:
        """接続 → 検索ツールを 1 回呼ぶ → 閉じる。"""
        connector = self._connector
        if self._server is not None:
            async with Client(self._server) as client:
                return await client.call_tool(connector.search_tool, {connector.query_argument: query})

        # 証明書の検証は既定のまま（無効にしない）。リダイレクトは SDK が同じオリジン内でだけ追う
        async with httpx2.AsyncClient(
            headers=self._bearer_headers(), timeout=httpx2.Timeout(CALL_TIMEOUT_SECONDS), follow_redirects=False
        ) as http:
            # terminate_on_close=False: 閉じるときのセッション終了通知（DELETE）を送らない。これを待つと数秒かかるサーバーがあり、
            # 検索は 1 回きりで状態を持たないので、サーバー側のセッションは期限切れに任せる
            transport = streamable_http_client(str(connector.url), http_client=http, terminate_on_close=False)
            async with Client(transport, mode=mode) as client:
                return await client.call_tool(connector.search_tool, {connector.query_argument: query})

    async def search(self, query: str) -> list[Material]:
        connector = self._connector
        # 広く対応されている従来の初期化手順を先に試し、だめなら新しい方式（server/discover から探る）で。
        # サーバーによって対応がまちまちで、「新しい方式が先」だと、非対応のサーバーで失敗が確定するまで数秒かかった
        modes = ["auto"] if self._server is not None else ["legacy", "auto"]
        try:
            async with asyncio.timeout(CALL_TIMEOUT_SECONDS):
                result = await self._call_with_fallback(modes, query)
        except McpError:
            raise
        except Exception as exc:  # 接続失敗・タイムアウト・プロトコル違反。詳細はログだけに残す
            log.warning("MCP search failed (%s): %s", connector.id, type(exc).__name__)
            raise McpError("連携先に接続できませんでした。しばらくしてからお試しください。") from exc
        if result.is_error:
            log.warning("MCP tool returned an error (%s)", connector.id)
            raise McpError("連携先が検索に失敗しました。")
        texts = [block.text for block in result.content if getattr(block, "type", "") == "text"]
        return parse_materials(result.structured_content, texts)


# ---- 検索結果の一時保管 ----
class MaterialShelf:
    """検索結果の本文を、サーバー側に少しの間だけ置く。

    授業づくりに渡す本文は、ここから取り出したものだけ。画面からは「結果の ID」しか来ないので、
    生徒が書いた文章が、教材として授業に混ざることがない。期限切れ・古いものから捨てる。
    """

    def __init__(self, ttl_seconds: float = 900, max_items: int = 400) -> None:
        self._ttl = ttl_seconds
        self._max = max_items
        self._items: OrderedDict[str, tuple[float, str, Material]] = OrderedDict()

    def put(self, connector_name: str, material: Material) -> str:
        self._expire()
        item_id = uuid.uuid4().hex
        self._items[item_id] = (time.monotonic(), connector_name, material)
        while len(self._items) > self._max:
            self._items.popitem(last=False)
        return item_id

    def get(self, item_id: str) -> tuple[str, Material] | None:
        self._expire()
        entry = self._items.get(item_id)
        return (entry[1], entry[2]) if entry else None

    def _expire(self) -> None:
        now = time.monotonic()
        for key in [k for k, (at, _, _) in self._items.items() if now - at > self._ttl]:
            del self._items[key]


class McpHub:
    """接続先の一覧と、検索の入り口。複数の学習サービスを、同じ形で扱う。"""

    def __init__(self, sources: dict[str, tuple[Connector, MaterialSource]], shelf: MaterialShelf | None = None) -> None:
        self._sources = sources
        self.shelf = shelf or MaterialShelf()

    def connectors(self) -> list[Connector]:
        return [connector for connector, _ in self._sources.values()]

    def connector(self, connector_id: str) -> Connector | None:
        entry = self._sources.get(connector_id)
        return entry[0] if entry else None

    async def search(self, connector_id: str, query: str) -> list[tuple[str, Material]]:
        """(結果の ID, 教材) の一覧。"""
        entry = self._sources.get(connector_id)
        if entry is None:
            raise McpError("その連携先は登録されていません。")
        connector, source = entry
        materials = await source.search(query)
        return [(self.shelf.put(connector.name, m), m) for m in materials]


def build_hub(connectors: list[Connector], token_lookup: TokenLookup = env_token_lookup) -> McpHub:
    return McpHub({c.id: (c, McpMaterialSource(c, token_lookup)) for c in connectors})


def clean_query(raw: str) -> str:
    """検索語の整形（外部サービスへ送る唯一の自由入力）。"""
    return clean_text(raw)[:MAX_QUERY_CHARS]


__all__ = [
    "CONNECTOR_ID_PATTERN",
    "ITEM_ID_PATTERN",
    "MAX_QUERY_CHARS",
    "Connector",
    "Material",
    "McpError",
    "McpHub",
    "McpMaterialSource",
    "MaterialShelf",
    "build_hub",
    "clean_query",
    "load_connectors",
    "parse_materials",
]
