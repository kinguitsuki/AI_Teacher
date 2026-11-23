"""先生の声の合成（Gemini の音声合成）とディスクキャッシュ。

文章を渡すと WAV を返す。同じ文章・声・モデルは、一度作ったものを使い回す（課金と待ち時間を抑える）。
API は、そのまま再生できる完全な WAV（先頭が RIFF）を返す。
"""

import asyncio
import hashlib
import logging
import os
import tempfile
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import types

log = logging.getLogger("ai_teacher.speech")


class SpeechError(Exception):
    pass


class SpeechSynthesizer(Protocol):
    async def synthesize(self, text: str) -> Path: ...


class GeminiSpeech:
    def __init__(self, api_key: str, model: str, voice: str, cache_dir: str | Path, timeout: float = 60, concurrency: int = 3) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._voice = voice
        self._timeout = timeout
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._slots = asyncio.Semaphore(concurrency)

    def _path_for(self, text: str) -> Path:
        # ファイル名は内容のハッシュのみ。利用者の入力をパスに使わない（パストラバーサル対策）
        digest = hashlib.sha256(f"{self._model}|{self._voice}|{text}".encode()).hexdigest()
        return self._dir / f"{digest}.wav"

    def is_cached(self, text: str) -> bool:
        return self._path_for(text).is_file()

    def forget(self, text: str) -> None:
        self._path_for(text).unlink(missing_ok=True)

    async def synthesize(self, text: str) -> Path:
        path = self._path_for(text)
        if path.is_file():
            return path
        async with self._slots:
            if path.is_file():  # 待っている間に、同じ文章が作られていた
                return path
            try:
                response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=self._model,
                        contents=text,
                        config=types.GenerateContentConfig(
                            response_modalities=["AUDIO"],
                            speech_config=types.SpeechConfig(
                                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self._voice))
                            ),
                        ),
                    ),
                    timeout=self._timeout,
                )
            except TimeoutError as exc:
                raise SpeechError("音声の合成がタイムアウトしました") from exc
            except Exception as exc:  # SDK 由来の例外は内容（キー等）を含みうるため、種類だけ残して握りつぶす
                log.warning("speech synthesis failed: %s", type(exc).__name__)
                raise SpeechError("音声の合成に失敗しました") from exc

        data = _first_audio(response)
        if not data.startswith(b"RIFF"):
            raise SpeechError("音声データが返されませんでした（安全フィルターの可能性があります）")
        return self._put(path, data)

    def _put(self, path: Path, data: bytes) -> Path:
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


def _first_audio(response) -> bytes:
    try:
        return response.candidates[0].content.parts[0].inline_data.data or b""
    except (AttributeError, IndexError, TypeError):
        return b""
