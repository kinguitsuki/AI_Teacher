"""口の同期つきの先生の動画（クリップ）。ローカル環境の「アバター」。

lipsink_talk（別のプロセス。声 → 口の同期）で作った動画を、台詞の文章ごとに保管して、授業の画面で再生する。
作るのに時間がかかる（音声の長さの約 37 倍。10 秒の台詞で約 6.5 分）ので、授業の最中には作らない。
scripts/prerender_clips.py で事前に作っておき、授業ではあるものだけを使う（無いときは、画像＋ブラウザの音声）。

- 保管の名前は、中身（顔画像・声・台詞）のハッシュだけ。利用者の入力をパスに使わない。
- 声は Windows の音声合成（SAPI）。声のクローン（GPT-SoVITS）は、この PC では OS のポリシーに止められるため使わない。
- 接続先（LIPSYNC_URL）と顔画像は、運営者の設定だけ。画面から渡す口は作らない。
"""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

import httpx

from ..schemas import Lesson

CLIP_KEY_PATTERN = r"^[0-9a-f]{64}$"
FACE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

# 文章は環境変数で渡す（コマンドの文字列に埋め込まない）。声の名前・出力先も同じ
_SAPI = (
    "Add-Type -AssemblyName System.Speech;"
    "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$synth.SelectVoice($env:LS_VOICE);"
    "$synth.SetOutputToWaveFile($env:LS_OUT);"
    "$synth.Speak($env:LS_TEXT);"
    "$synth.Dispose()"
)


def narration_texts(lesson: Lesson, media: str) -> list[str]:
    """授業で先生が読み上げる、決まった台詞（導入と、解説またはスライドの説明）。生徒への返事や講評は含めない。"""
    body = [s.narration for s in lesson.slides] if media == "slides" and lesson.slides else [lesson.explanation]
    return [t for t in [lesson.intro, *body] if t.strip()]


class ClipStore:
    def __init__(self, directory: str | Path, face_path: str | None, voice: str) -> None:
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._face = Path(face_path) if face_path else None
        self.voice = voice
        self._digest: str | None = None

    # ---- 顔画像 ----
    @property
    def face(self) -> Path | None:
        """設定された顔画像。決まった拡張子の、実在するファイルだけ。"""
        if self._face and self._face.is_file() and self._face.suffix.lower() in FACE_TYPES:
            return self._face
        return None

    @property
    def face_media_type(self) -> str | None:
        return FACE_TYPES.get(self._face.suffix.lower()) if self.face else None

    def _face_digest(self) -> str:
        if self._digest is None:
            face = self.face
            self._digest = hashlib.sha256(face.read_bytes()).hexdigest() if face else ""
        return self._digest

    # ---- クリップ ----
    def key(self, text: str) -> str:
        """顔・声・台詞が同じなら、同じ名前。どれかが変われば、別の名前（古い動画は使われない）。"""
        return hashlib.sha256(f"{self._face_digest()}|{self.voice}|{text}".encode()).hexdigest()

    def path(self, key: str) -> Path:
        return self._dir / f"{key}.mp4"

    def get(self, key: str) -> Path | None:
        path = self.path(key)
        return path if path.is_file() else None

    def put(self, key: str, data: bytes) -> Path:
        path = self.path(key)
        fd, tmp = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)  # 書き込み途中のファイルを配信しない
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return path

    def ready_clips(self, lesson: Lesson, media: str) -> list[tuple[str, str]]:
        """(台詞, クリップの名前) のうち、動画ができているもの。"""
        if self.face is None:
            return []
        return [(t, k) for t in narration_texts(lesson, media) if self.get(k := self.key(t))]


def synthesize_sapi(text: str, voice: str, out_wav: Path) -> Path:
    """Windows の音声合成（SAPI）で、台詞の wav を作る。"""
    env = {**os.environ, "LS_TEXT": text, "LS_VOICE": voice, "LS_OUT": str(out_wav)}
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SAPI],
        env=env, capture_output=True, timeout=120,
    )
    if result.returncode != 0 or not out_wav.is_file():
        raise RuntimeError("音声合成（SAPI）に失敗しました。声の名前（LIPSYNC_VOICE）を確認してください")
    return out_wav


async def render_clip(url: str, face: Path, wav: Path, timeout: float = 1800) -> bytes:
    """lipsink_talk（口の同期）に、顔画像と音声を渡して、喋る動画（mp4）を受け取る。顔は動かさず、口だけを合わせる。"""
    async with httpx.AsyncClient(timeout=timeout) as client:
        with face.open("rb") as f, wav.open("rb") as a:
            response = await client.post(
                f"{url.rstrip('/')}/generate",
                files={"image": (f"face{face.suffix.lower()}", f, "application/octet-stream"), "audio": ("speech.wav", a, "audio/wav")},
                data={"animate": "false"},
            )
    if response.status_code != 200:
        raise RuntimeError(f"口の同期に失敗しました（HTTP {response.status_code}）")
    return response.content
