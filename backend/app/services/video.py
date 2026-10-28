"""授業動画の生成（Gemini Omni）とディスクキャッシュ。

Veo 3.1 は 2026-10-22 に停止された。後継の gemini-omni-1.1-flash は generate_content ではなく
Interactions API（client.interactions.create）で動画を返す。
動画は既定で音声付き、結果は base64 でインライン返却される（4MB 超は delivery=uri の指定が必要）。
"""

import asyncio
import base64
import hashlib
import logging
import os
import tempfile
from pathlib import Path
from typing import Protocol

from google import genai

log = logging.getLogger("ai_teacher.video")


class VideoGenerationError(Exception):
    pass


class VideoGenerator(Protocol):
    def cache_key(self, prompt_en: str) -> str: ...

    async def generate(self, prompt_en: str) -> bytes: ...


class VideoCache:
    """同じプロンプトの再生成を避ける。デモ中の課金とレイテンシを抑える最重要の仕組み。"""

    def __init__(self, directory: str | Path) -> None:
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        # ファイル名は内容のハッシュのみ。ユーザー入力をパスに使わない（パストラバーサル対策）
        return self._dir / f"{hashlib.sha256(key.encode()).hexdigest()}.mp4"

    def get(self, key: str) -> Path | None:
        path = self.path_for(key)
        return path if path.is_file() else None

    def put(self, key: str, data: bytes) -> Path:
        path = self.path_for(key)
        # 書き込み途中のファイルを配信しないよう、一時ファイルへ書いてから置き換える
        fd, tmp = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return path


# モック用の短い映像（実際の授業映像の代わり）。UI の「先生 -> 映像 -> 先生」の入れ替わりを、API キーなしで確認できる。
MOCK_VIDEO_PATH = Path(__file__).resolve().parent.parent / "assets" / "mock_lesson.mp4"


class MockVideoGenerator:
    """本物の生成に時間がかかる様子を再現するため、少し待ってから固定の映像を返す。"""

    def __init__(self, delay_seconds: float = 3.0) -> None:
        self._delay = delay_seconds

    def cache_key(self, prompt_en: str) -> str:
        return f"mock|{prompt_en}"

    async def generate(self, prompt_en: str) -> bytes:
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        return MOCK_VIDEO_PATH.read_bytes()


class OmniVideoGenerator:
    def __init__(self, api_key: str, model: str, resolution: str, timeout: float) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._resolution = resolution
        self._timeout = timeout

    async def generate(self, prompt_en: str) -> bytes:
        try:
            interaction = await asyncio.wait_for(
                self._client.aio.interactions.create(
                    model=self._model,
                    input=prompt_en,
                    response_format={"type": "video", "aspect_ratio": "16:9", "resolution": self._resolution},
                ),
                timeout=self._timeout,
            )
        except TimeoutError as exc:
            raise VideoGenerationError("動画の生成がタイムアウトしました") from exc
        except Exception as exc:  # SDK 由来の例外は内容（キー等）を含みうるため、種類だけ残して握りつぶす
            log.warning("video generation failed: %s", type(exc).__name__)
            raise VideoGenerationError("動画の生成に失敗しました") from exc

        video = getattr(interaction, "output_video", None)
        data = getattr(video, "data", None)
        if not data:
            raise VideoGenerationError("動画データが返されませんでした（安全フィルターの可能性があります）")
        return base64.b64decode(data)

    def cache_key(self, prompt_en: str) -> str:
        return f"{self._model}|{self._resolution}|{prompt_en}"
