import atexit
import shutil
import tempfile
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

# モックモードも動画をディスクキャッシュへ書くため、テストでは使い捨ての場所へ向ける
_CACHE_DIR = tempfile.mkdtemp(prefix="ai-teacher-tests-")
atexit.register(shutil.rmtree, _CACHE_DIR, ignore_errors=True)


def make_settings(**overrides) -> Settings:
    """実環境の .env や環境変数に左右されないテスト用設定（既定はモックモード）。"""
    base = dict(
        video_cache_dir=_CACHE_DIR,
        library_dir="",  # 保管庫は、使うテストだけが指定する（作業フォルダに書かない）
        curriculum_db_path=f"{_CACHE_DIR}/curriculum.sqlite3",
        mock_video_delay_seconds=0,
        _env_file=None,
        mock_mode=True,
        google_api_key=None,
        heygen_api_key=None,
        demo_llm_enabled=False,
        demo_access_code=None,
        allow_open_access=True,  # 本物のモードのテストを、アクセスコードなしで動かす（起動の検査は test_hardening.py）
        allowed_hosts="testserver,localhost",
        allowed_origins="http://localhost:5173",
        rate_limit_per_minute=1000,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture(autouse=True)
def explicit_configured_runtime(monkeypatch):
    """Existing API tests exercise the injected services, now selected by production mode."""
    original = TestClient.__init__

    def init(self, *args, **kwargs):
        kwargs["headers"] = {"X-Runtime-Mode": "production", **kwargs.get("headers", {})}
        original(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", init)


@pytest.fixture
def client(settings):
    # with を使うのは、リクエストをまたいでバックグラウンドの授業生成タスクを生かすため
    with TestClient(create_app(settings)) as c:
        yield c


def wait_for_lesson(client: TestClient, lesson_id: str, terminal=("ready", "refused", "failed"), timeout=5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/lessons/{lesson_id}").json()
        if body["status"] in terminal:
            return body
        time.sleep(0.02)
    raise AssertionError(f"lesson did not finish: {body}")
