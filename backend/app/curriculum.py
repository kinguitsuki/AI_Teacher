"""教材（カリキュラム）の DB と、授業づくりのための検索（RAG）。

流れ: 生徒が選んだ単元 → その教科の教材の断片（chunk）から関連の強いものを検索 → 授業づくりの入力に添える。

- 保存先は SQLite（標準ライブラリ。依存を増やさない）。`CurriculumStore` の公開メソッドだけを使っているので、
  Cloud SQL や Firestore などへ差し替えるときは、同じメソッドを持つクラスを作ればよい。
- 検索は 2 通り。Gemini の埋め込み（意味の近さ）と、キーなしでも動く文字の重なり（モック用・失敗時の代替）。
- SQL は必ずパラメータで渡す。生徒が入力できるのは単元 ID だけで、それも DB で照合する。
"""

import asyncio
import json
import logging
import math
import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

log = logging.getLogger("ai_teacher.curriculum")

Subject = Literal["国語", "数学", "理科", "社会", "英語", "大学体験"]  # 大学体験: 高校生が、大学で読む論文を読み解く授業
Grade = Literal["小学生", "中学生", "高校生"]
# video: 映像で見せる（理科・社会など、動きや場面のイメージが大切なもの）
# slides: 資料（まとめ・画像）を見せながら、対話で進める。動画は作らない（費用もかからない）
Media = Literal["video", "slides"]
SUBJECTS: tuple[str, ...] = ("国語", "数学", "理科", "社会", "英語", "大学体験")
UNIT_ID_PATTERN = r"^[a-z0-9-]{1,60}$"
IMAGE_NAME_PATTERN = r"^[a-z0-9-]{1,60}\.svg$"  # 資料の画像は、このパターンのファイル名だけを配信する

ASSETS_DIR = Path(__file__).parent / "assets"
BUNDLED_SEED = ASSETS_DIR / "curriculum.json"
IMAGES_DIR = ASSETS_DIR / "images"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS units (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    grade TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    media TEXT NOT NULL DEFAULT 'slides'
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id TEXT NOT NULL REFERENCES units(id),
    text TEXT NOT NULL,
    embedding TEXT,           -- JSON の数値配列。まだ埋め込んでいなければ NULL
    embedding_model TEXT,     -- embedding を作ったモデル。違うモデルのベクトルとは比べられない
    image TEXT,               -- 資料の画像のファイル名（IMAGES_DIR 内）。なければ NULL
    image_alt TEXT
);
CREATE INDEX IF NOT EXISTS chunks_unit ON chunks(unit_id);
"""

# 以前のスキーマで作られた DB に、あとから増えた列を足す（既存のデータは消さない）
_MIGRATIONS = [
    ("units", "media", "TEXT NOT NULL DEFAULT 'slides'"),
    ("chunks", "image", "TEXT"),
    ("chunks", "image_alt", "TEXT"),
    ("chunks", "embedding_model", "TEXT"),
]


@dataclass(frozen=True)
class Unit:
    id: str
    subject: str
    grade: str
    title: str
    summary: str
    media: str = "slides"


@dataclass(frozen=True)
class Chunk:
    id: int
    unit_id: str
    text: str
    embedding: list[float] | None = None
    unit_title: str = ""
    image: str | None = None
    image_alt: str | None = None
    embedding_model: str | None = None


class SeedChunk(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    image: str | None = Field(default=None, pattern=IMAGE_NAME_PATTERN)
    image_alt: str | None = Field(default=None, max_length=200)


class SeedUnit(BaseModel):
    """投入データの 1 単元。DB へ入れる前に、形と長さを検証する。"""

    id: str = Field(pattern=UNIT_ID_PATTERN)
    subject: Subject
    grade: Grade
    title: str = Field(min_length=1, max_length=60)
    summary: str = Field(min_length=1, max_length=300)
    media: Media = "slides"
    chunks: list[str | SeedChunk] = Field(min_length=1, max_length=50)


class CurriculumStore:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:  # sqlite3 の with は確定だけで、閉じない
            db.executescript(_SCHEMA)
            for table, column, ddl in _MIGRATIONS:
                if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")  # 定数だけを使う。入力は入らない

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    # ---- 投入 ----
    def seed_if_empty(self, seed_path: str | Path | None = None) -> int:
        """DB が空のときだけ、JSON から教材を入れる。入れた単元数を返す（既にあれば 0）。"""
        with closing(self._connect()) as db:
            if db.execute("SELECT COUNT(*) FROM units").fetchone()[0] > 0:
                return 0
            data = json.loads(Path(seed_path or BUNDLED_SEED).read_text(encoding="utf-8"))
            units = [SeedUnit.model_validate(u) for u in data["units"]]
            with db:
                self._insert_units(db, units)
            return len(units)

    def seed_missing(self) -> int:
        """同梱の教材のうち、DB にまだ無い単元だけを足す。入れた単元数を返す。

        同梱の教材が増えたとき、すでに作られた DB（永続化している環境）にも新しい単元が届くようにする。
        既にある単元は、運営者が差し替えている可能性があるので、触らない。
        """
        data = json.loads(BUNDLED_SEED.read_text(encoding="utf-8"))
        units = [SeedUnit.model_validate(u) for u in data["units"]]
        with closing(self._connect()) as db:
            have = {row[0] for row in db.execute("SELECT id FROM units")}
            missing = [u for u in units if u.id not in have]
            with db:
                self._insert_units(db, missing)
        return len(missing)

    @staticmethod
    def _insert_units(db: sqlite3.Connection, units: list[SeedUnit]) -> None:
        for u in units:
            db.execute(
                "INSERT INTO units (id, subject, grade, title, summary, media) VALUES (?, ?, ?, ?, ?, ?)",
                (u.id, u.subject, u.grade, u.title, u.summary, u.media),
            )
            chunks = [SeedChunk(text=c) if isinstance(c, str) else c for c in u.chunks]
            for c in chunks:
                if c.image and not (IMAGES_DIR / c.image).is_file():
                    raise ValueError(f"image not found: {c.image}")  # 存在しない画像を指す教材は入れない
            db.executemany(
                "INSERT INTO chunks (unit_id, text, image, image_alt) VALUES (?, ?, ?, ?)",
                [(u.id, c.text, c.image, c.image_alt) for c in chunks],
            )

    # ---- 参照 ----
    def units(self) -> list[Unit]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, subject, grade, title, summary, media FROM units ORDER BY rowid").fetchall()
        return [Unit(*row) for row in rows]

    def unit(self, unit_id: str) -> Unit | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id, subject, grade, title, summary, media FROM units WHERE id = ?", (unit_id,)
            ).fetchone()
        return Unit(*row) if row else None

    def chunks(self, subject: str) -> list[Chunk]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT c.id, c.unit_id, c.text, c.embedding, u.title, c.image, c.image_alt, c.embedding_model FROM chunks c "
                "JOIN units u ON u.id = c.unit_id WHERE u.subject = ? ORDER BY c.id",
                (subject,),
            ).fetchall()
        return [
            Chunk(i, unit_id, text, json.loads(emb) if emb else None, title, image, alt, model)
            for i, unit_id, text, emb, title, image, alt, model in rows
        ]

    def save_embeddings(self, vectors: dict[int, list[float]], model: str) -> None:
        with closing(self._connect()) as db, db:
            db.executemany(
                "UPDATE chunks SET embedding = ?, embedding_model = ? WHERE id = ?",
                [(json.dumps(v), model, chunk_id) for chunk_id, v in vectors.items()],
            )


# ---- 埋め込み ----
class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class GeminiEmbedder:
    """Gemini の埋め込み API。キーはバックエンドだけが持つ。"""

    BATCH = 50

    def __init__(self, api_key: str, model: str, timeout: float = 60) -> None:
        from google import genai  # 遅延 import: モックモードでは使わない

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._timeout = timeout

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.BATCH):
            batch = texts[start : start + self.BATCH]
            response = await asyncio.wait_for(
                self._client.aio.models.embed_content(model=self.model, contents=batch), self._timeout
            )
            vectors.extend(list(e.values) for e in response.embeddings or [])
        if len(vectors) != len(texts):
            raise RuntimeError("embedding count mismatch")
        return vectors


# ---- 検索 ----
def _bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def _lexical_score(query: set[str], text: str) -> float:
    return len(query & _bigrams(text)) / len(query) if query else 0.0


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))  # 次元が違えば、別のモデルのベクトル
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


OWN_UNIT_BONUS = 0.1  # 選んだ単元そのものの教材を、少し優先する


class Retriever:
    """選んだ単元に関係する教材の断片を、同じ教科の中から探す。"""

    def __init__(self, store: CurriculumStore, embedder: Embedder | None = None, top_k: int = 4) -> None:
        self._store = store
        self._embedder = embedder
        self._top_k = top_k

    async def retrieve(self, unit: Unit) -> list[Chunk]:
        chunks = await asyncio.to_thread(self._store.chunks, unit.subject)
        if not chunks:
            return []
        query = f"{unit.title}\n{unit.summary}"

        scores: list[float] | None = None
        if self._embedder is not None:
            try:
                scores = await self._semantic_scores(query, chunks)
            except Exception:
                log.exception("embedding search failed; falling back to lexical search")
        if scores is None:
            q = _bigrams(query)
            scores = [_lexical_score(q, c.text) for c in chunks]

        ranked = sorted(
            zip(chunks, scores),
            key=lambda pair: pair[1] + (OWN_UNIT_BONUS if pair[0].unit_id == unit.id else 0.0),
            reverse=True,
        )
        return [chunk for chunk, _ in ranked[: self._top_k]]

    async def _semantic_scores(self, query: str, chunks: list[Chunk]) -> list[float]:
        assert self._embedder is not None
        model = getattr(self._embedder, "model", type(self._embedder).__name__)
        # 別のモデル（または、モデル名を記録していなかった頃）のベクトルは、作り直す
        missing = [c for c in chunks if c.embedding is None or c.embedding_model != model]
        if missing:  # 初めて検索するときに、まとめて埋め込んで保存する
            vectors = await self._embedder.embed([c.text for c in missing])
            computed = {c.id: v for c, v in zip(missing, vectors, strict=True)}
            await asyncio.to_thread(self._store.save_embeddings, computed, model)
            chunks[:] = [replace(c, embedding=computed.get(c.id, c.embedding)) for c in chunks]
        (query_vector,) = await self._embedder.embed([query])
        return [_cosine(query_vector, c.embedding or []) for c in chunks]
