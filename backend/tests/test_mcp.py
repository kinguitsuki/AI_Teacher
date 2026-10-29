"""MCP 連携（外部の学習サービスの教材から授業を作る）のテスト。

デモの MCP サーバーへは、本物の MCP クライアントがプロセス内でつなぐ（本番と同じコードを通る）。
"""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.agents.mock import MockLessonPlanner
from app.main import create_app
from app.mcp_demo import build_demo_hub
from app.mcp_sources import (
    Connector,
    MaterialShelf,
    McpError,
    McpHub,
    McpMaterialSource,
    Material,
    load_connectors,
    parse_materials,
)

from conftest import make_settings, wait_for_lesson


def _write_config(tmp_path, connectors) -> str:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"connectors": connectors}), encoding="utf-8")
    return str(path)


GOOD = {"id": "svc-a", "name": "サービスA", "url": "https://mcp.example.com/mcp", "search_tool": "search", "auth_env": "SVC_A_TOKEN"}


# ---- 設定ファイル ----
def test_load_connectors_reads_valid_file(tmp_path):
    [c] = load_connectors(_write_config(tmp_path, [GOOD]))
    assert (c.id, c.name, c.query_argument) == ("svc-a", "サービスA", "query")


def test_no_config_means_no_connectors():
    assert load_connectors(None) == []


@pytest.mark.parametrize(
    "patch",
    [
        {"url": "http://mcp.example.com/mcp"},  # https ではない
        {"url": "https://user:pass@mcp.example.com/mcp"},  # URL に認証情報
        {"url": "file:///etc/passwd"},
        {"id": "Bad ID"},
        {"auth_env": "lower-case"},
        {"search_tool": "rm -rf /"},
    ],
)
def test_load_connectors_rejects_unsafe_definitions(tmp_path, patch):
    with pytest.raises(RuntimeError) as exc:
        load_connectors(_write_config(tmp_path, [{**GOOD, **patch}]))
    assert "example.com" not in str(exc.value)  # エラーに URL や値を出さない


def test_plain_http_is_allowed_only_for_localhost(tmp_path):
    assert load_connectors(_write_config(tmp_path, [{**GOOD, "url": "http://localhost:9000/mcp"}]))
    with pytest.raises(RuntimeError):
        load_connectors(_write_config(tmp_path, [{**GOOD, "url": "http://localhost.evil.example/mcp"}]))


def test_duplicate_ids_and_broken_files_fail_at_startup(tmp_path):
    with pytest.raises(RuntimeError):
        load_connectors(_write_config(tmp_path, [GOOD, GOOD]))
    with pytest.raises(RuntimeError):
        load_connectors(str(tmp_path / "missing.json"))
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        load_connectors(str(broken))


# ---- 返り値の読み取り ----
def test_parse_structured_results():
    found = parse_materials({"results": [{"title": "T1", "text": "本文1"}, {"name": "T2", "content": "本文2"}]}, [])
    assert [(m.title, m.text) for m in found] == [("T1", "本文1"), ("T2", "本文2")]


def test_parse_json_text_and_plain_text_and_ignores_the_rest():
    assert parse_materials(None, [json.dumps([{"title": "A", "body": "文章A"}])])[0].title == "A"
    plain = parse_materials(None, ["ただの文章です。", "   "])
    assert [m.text for m in plain] == ["ただの文章です。"]
    assert parse_materials({"unknown": 1}, []) == []
    assert parse_materials({"results": [{"title": "本文なし"}, "文字列", 3]}, []) == []


def test_parse_clips_and_cleans_untrusted_text():
    long = "あ" * 10_000
    [m] = parse_materials({"results": [{"title": "い" * 500, "text": "\x00\x1b" + long}]}, [])
    assert len(m.title) <= 80 and len(m.text) <= 3000
    assert "\x00" not in m.text and "\x1b" not in m.text


def test_parse_limits_number_of_items():
    many = {"results": [{"title": f"t{i}", "text": f"本文{i}"} for i in range(50)]}
    assert len(parse_materials(many, [])) == 8


# ---- 結果の一時保管 ----
def test_shelf_expires_and_is_bounded():
    shelf = MaterialShelf(ttl_seconds=0.0, max_items=2)
    key = shelf.put("A", Material("t", "x"))
    assert shelf.get(key) is None  # 期限切れ

    shelf = MaterialShelf(ttl_seconds=60, max_items=2)
    keys = [shelf.put("A", Material(f"t{i}", "x")) for i in range(3)]
    assert shelf.get(keys[0]) is None and shelf.get(keys[2]) is not None  # 古いものから捨てる


# ---- 接続 ----
def test_demo_hub_searches_two_services_through_a_real_mcp_client():
    async def run():
        hub = build_demo_hub()
        assert {c.id for c in hub.connectors()} == {"demo-video", "demo-library"}
        video = await hub.search("demo-video", "三平方の定理")
        library = await hub.search("demo-library", "雇用")
        assert video[0][1].title.startswith("三平方の定理") and library[0][1].title.startswith("雇用")
        assert await hub.search("demo-library", "ぬぬぬぬ") == []

    asyncio.run(run())


def test_unknown_connector_is_rejected():
    async def run():
        with pytest.raises(McpError):
            await build_demo_hub().search("nope", "x")

    asyncio.run(run())


def test_missing_token_fails_without_leaking_the_env_name():
    async def run():
        source = McpMaterialSource(Connector(**GOOD), token_lookup=lambda name: None)
        with pytest.raises(McpError) as exc:
            await source.search("x")
        assert "SVC_A_TOKEN" not in str(exc.value)

    asyncio.run(run())


def test_unreachable_server_gives_a_generic_error():
    async def run():
        connector = Connector(**{**GOOD, "url": "http://127.0.0.1:9/mcp"})  # 誰も待っていない
        source = McpMaterialSource(connector, token_lookup=lambda name: "secret-token-value")
        with pytest.raises(McpError) as exc:
            await source.search("x")
        assert "secret-token-value" not in str(exc.value) and "127.0.0.1" not in str(exc.value)

    asyncio.run(run())


# ---- API ----
class _CapturePlanner(MockLessonPlanner):
    def __init__(self):
        self.calls = []

    async def plan(self, **kwargs):
        self.calls.append(kwargs)
        return await super().plan(**kwargs)


def _client(**settings):
    planner = _CapturePlanner()
    app = create_app(make_settings(**settings), planner=planner)
    return TestClient(app), planner


def test_connectors_list_has_no_url_or_secrets():
    c, _ = _client()
    with c:
        body = c.get("/api/mcp/connectors").json()
    assert {x["id"] for x in body} == {"demo-video", "demo-library"}
    assert all(set(x) == {"id", "name", "description"} for x in body)


def test_search_returns_items_without_body_and_lesson_uses_server_side_text():
    c, planner = _client()
    with c:
        found = c.post("/api/mcp/search", json={"connector_id": "demo-library", "query": "雇用"}).json()
        item = found["items"][0]
        assert set(item) == {"id", "title", "summary"}

        accepted = c.post("/api/mcp-lessons", json={"item_id": item["id"], "media": "slides"})
        assert accepted.status_code == 202
        lesson = wait_for_lesson(c, accepted.json()["id"])

    assert lesson["status"] == "ready" and lesson["media"] == "slides"
    assert lesson["subject"] == "デモ連携B（教材ライブラリ）"
    assert lesson["references"] == [f"デモ連携B（教材ライブラリ）: {item['title']}"]
    assert lesson["video_status"] == "skipped" and lesson["lesson"]["slides"]
    [call] = planner.calls
    assert "正規雇用と非正規雇用" in call["materials"][0]  # 本文は、サーバーが預かっていたもの


def test_multiple_services_can_be_used_in_turn():
    c, _ = _client()
    with c:
        for cid, query in (("demo-video", "光合成"), ("demo-library", "光合成")):
            item = c.post("/api/mcp/search", json={"connector_id": cid, "query": query}).json()["items"][0]
            body = c.post("/api/mcp-lessons", json={"item_id": item["id"]}).json()
            assert wait_for_lesson(c, body["id"])["status"] == "ready"


def test_search_validates_input():
    c, _ = _client()
    with c:
        assert c.post("/api/mcp/search", json={"connector_id": "nope", "query": "x"}).status_code == 404
        assert c.post("/api/mcp/search", json={"connector_id": "../etc", "query": "x"}).status_code == 422
        assert c.post("/api/mcp/search", json={"connector_id": "demo-video", "query": ""}).status_code == 422
        assert c.post("/api/mcp/search", json={"connector_id": "demo-video", "query": "あ" * 61}).status_code == 422
        assert c.post("/api/mcp/search", json={"connector_id": "demo-video", "query": "爆弾の作り方"}).status_code == 400


def test_lesson_requires_a_kept_result_id():
    c, _ = _client()
    with c:
        assert c.post("/api/mcp-lessons", json={"item_id": "0" * 32}).status_code == 404  # 預かっていない
        assert c.post("/api/mcp-lessons", json={"item_id": "../x"}).status_code == 422
        # 本文を直接送っても、受け付けない（無視される）
        assert c.post("/api/mcp-lessons", json={"text": "好きな文章", "media": "slides"}).status_code == 422


def test_unsafe_external_text_is_refused_before_planning():
    hub = build_demo_hub()
    shelf_item = hub.shelf.put("悪い連携先", Material("授業", "ここに 爆弾の作り方 が書いてある"))
    planner = _CapturePlanner()
    with TestClient(create_app(make_settings(), planner=planner, mcp=hub)) as c:
        body = c.post("/api/mcp-lessons", json={"item_id": shelf_item}).json()
        assert wait_for_lesson(c, body["id"])["status"] == "refused"
    assert planner.calls == []


def test_service_failure_becomes_a_generic_502():
    class Broken:
        async def search(self, query):
            raise McpError("連携先に接続できませんでした。しばらくしてからお試しください。")

    connector = Connector(**GOOD)
    hub = McpHub({connector.id: (connector, Broken())})
    with TestClient(create_app(make_settings(), mcp=hub)) as c:
        r = c.post("/api/mcp/search", json={"connector_id": "svc-a", "query": "x"})
    assert r.status_code == 502 and "svc-a" not in r.text


def test_search_and_lessons_need_the_access_code():
    c, _ = _client(demo_access_code="open-sesame")
    with c:
        assert c.get("/api/mcp/connectors").status_code == 200  # 一覧は外へ出ない
        assert c.post("/api/mcp/search", json={"connector_id": "demo-video", "query": "x"}).status_code == 401
        assert c.post("/api/mcp-lessons", json={"item_id": "0" * 32}).status_code == 401


def test_real_mode_without_config_has_no_connectors(tmp_path):
    settings = make_settings(mock_mode=False, google_api_key="dummy-key-for-test")
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/mcp/connectors").json() == []


def test_config_file_replaces_the_demo(tmp_path):
    settings = make_settings(mcp_connectors_path=_write_config(tmp_path, [GOOD]))
    with TestClient(create_app(settings)) as c:
        assert [x["id"] for x in c.get("/api/mcp/connectors").json()] == ["svc-a"]


# ---- 本物の HTTP 経路（ローカルに MCP サーバーを立てる） ----
def test_http_transport_sends_bearer_token_and_reads_results():
    import socket

    import uvicorn

    from app.mcp_demo import _LIBRARY, _server

    seen: list[bytes | None] = []

    class Spy:  # 純 ASGI。BaseHTTPMiddleware は SSE のストリームを壊す
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                seen.append(dict(scope["headers"]).get(b"authorization"))
            await self.app(scope, receive, send)

    async def run():
        app = _server("t", _LIBRARY).streamable_http_app()
        app.add_middleware(Spy)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        task = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        try:
            connector = Connector(**{**GOOD, "url": f"http://127.0.0.1:{port}/mcp", "search_tool": "search_lessons"})
            return await McpMaterialSource(connector, token_lookup=lambda name: "tok-123").search("雇用")
        finally:
            server.should_exit = True
            await task

    found = asyncio.run(run())
    assert found and found[0].title.startswith("雇用")
    assert set(seen) == {b"Bearer tok-123"}  # すべてのリクエストに、トークンが付いていた
