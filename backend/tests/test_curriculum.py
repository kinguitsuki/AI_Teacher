"""教材 DB と検索（RAG）。"""

import asyncio
import json

import pytest
from pydantic import ValidationError

from app.curriculum import BUNDLED_SEED, SUBJECTS, CurriculumStore, Retriever
from app.lesson_rules import user_message


@pytest.fixture
def store(tmp_path):
    s = CurriculumStore(tmp_path / "c.sqlite3")
    s.seed_if_empty()
    return s


def test_bundled_seed_covers_every_subject_and_all_ids_are_unique(store):
    units = store.units()
    assert {u.subject for u in units} == set(SUBJECTS)
    assert len({u.id for u in units}) == len(units)
    for subject in SUBJECTS:
        assert len([u for u in units if u.subject == subject]) >= 3
        assert store.chunks(subject)


def test_old_database_without_new_columns_is_migrated_not_dropped(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite3"
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE units (id TEXT PRIMARY KEY, subject TEXT NOT NULL, grade TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL);"
        "CREATE TABLE chunks (id INTEGER PRIMARY KEY AUTOINCREMENT, unit_id TEXT NOT NULL, text TEXT NOT NULL, embedding TEXT);"
        "INSERT INTO units VALUES ('mine', '理科', '中学生', '自作の単元', '要約');"
        "INSERT INTO chunks (unit_id, text) VALUES ('mine', '自作の教材');"
    )
    db.commit()
    db.close()

    s = CurriculumStore(path)
    assert s.unit("mine").title == "自作の単元" and s.unit("mine").media == "slides"  # 既存のデータは残る
    assert s.chunks("理科")[0].text == "自作の教材" and s.chunks("理科")[0].image is None
    assert s.seed_if_empty() == 0  # 空ではないので、サンプルは入れない


def test_seed_rejects_missing_or_unsafe_image(tmp_path):
    def seed(image):
        path = tmp_path / f"{abs(hash(image))}.json"
        path.write_text(
            json.dumps({"units": [{"id": "u", "subject": "数学", "grade": "中学生", "title": "t", "summary": "s", "chunks": [{"text": "x", "image": image}]}]}),
            encoding="utf-8",
        )
        return path

    with pytest.raises(ValidationError):
        CurriculumStore(tmp_path / "a.sqlite3").seed_if_empty(seed("../../etc/passwd"))
    with pytest.raises(ValueError):
        CurriculumStore(tmp_path / "b.sqlite3").seed_if_empty(seed("no-such-file.svg"))  # 存在しない画像は入れない


def test_bundled_seed_images_exist_and_slides_units_have_images(store):
    from app.curriculum import IMAGES_DIR

    chunks = [c for s in SUBJECTS for c in store.chunks(s)]
    assert [c for c in chunks if c.image]  # 画像つきの教材がある
    assert all((IMAGES_DIR / c.image).is_file() for c in chunks if c.image)


def test_seed_runs_only_when_empty(tmp_path):
    s = CurriculumStore(tmp_path / "c.sqlite3")
    assert s.seed_if_empty() > 0
    assert s.seed_if_empty() == 0  # 2 回目は何もしない（利用者が DB を編集していても壊さない）


def test_seed_is_validated(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"units": [{"id": "Bad Id!", "subject": "体育", "grade": "大学生", "title": "x", "summary": "y", "chunks": ["z"]}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        CurriculumStore(tmp_path / "c.sqlite3").seed_if_empty(bad)


def test_unit_lookup_is_parameterized(store):
    assert store.unit("sci-flame-reaction").title == "炎色反応"
    assert store.unit("x' OR '1'='1") is None  # SQL として解釈されない
    assert len(store.units()) > 0


def test_lexical_retrieval_prefers_the_chosen_unit_and_stays_in_subject(store):
    unit = store.unit("sci-flame-reaction")
    chunks = asyncio.run(Retriever(store, None, top_k=4).retrieve(unit))
    assert len(chunks) == 4
    assert chunks[0].unit_id == "sci-flame-reaction"
    assert {store.unit(c.unit_id).subject for c in chunks} == {"理科"}  # 他教科の教材は混ざらない


def test_retrieval_finds_related_chunks_from_other_units(store):
    """選んだ単元以外でも、内容が近い教材は拾える（検索であって、単元の丸ごと取得ではない）。"""
    unit = store.unit("sci-photosynthesis")
    chunks = asyncio.run(Retriever(store, None, top_k=6).retrieve(unit))
    assert {c.unit_id for c in chunks} > {"sci-photosynthesis"}


class CountingEmbedder:
    def __init__(self):
        self.batches: list[int] = []

    async def embed(self, texts):
        self.batches.append(len(texts))
        return [[float(t.count(ch)) for ch in "あいうえおかきくけこ"] for t in texts]


def test_semantic_retrieval_embeds_once_and_caches_in_db(store):
    embedder = CountingEmbedder()
    retriever = Retriever(store, embedder, top_k=3)
    unit = store.unit("sci-flame-reaction")

    first = asyncio.run(retriever.retrieve(unit))
    assert len(first) == 3
    n_chunks = len(store.chunks("理科"))
    assert embedder.batches == [n_chunks, 1]  # 教材をまとめて 1 回 + 質問文 1 回
    assert all(c.embedding for c in store.chunks("理科"))  # DB に保存された

    asyncio.run(retriever.retrieve(unit))
    assert embedder.batches == [n_chunks, 1, 1]  # 2 回目は質問文だけ（教材は再計算しない）


def test_embedding_failure_falls_back_to_lexical_search(store):
    class Broken:
        async def embed(self, texts):
            raise RuntimeError("upstream down")

    chunks = asyncio.run(Retriever(store, Broken(), top_k=2).retrieve(store.unit("math-linear-equation")))
    assert len(chunks) == 2 and chunks[0].unit_id == "math-linear-equation"  # 授業づくりは止まらない


def test_user_message_wraps_materials_as_data():
    text = user_message("光合成", "中学生", ["教材A", "教材B"])
    assert "<topic>光合成</topic>" in text
    assert "<materials>\n1. 教材A\n2. 教材B\n</materials>" in text
    assert "<materials>" not in user_message("光合成", "中学生")  # 教材がなければタグも付けない


def test_university_units_are_paper_based_and_cite_their_source(store):
    import re

    units = [u for u in store.units() if u.subject == "大学体験"]
    assert len(units) >= 6
    for u in units:
        assert u.grade == "高校生"
        chunks = [c for c in store.chunks("大学体験") if c.unit_id == u.id]
        assert 2 <= len(chunks) <= 4  # RETRIEVAL_TOP_K（既定 4）に収まる。出典を含む断片が、検索で落ちない
        first = chunks[0].text
        assert first.startswith("【出典】"), u.id  # 最初の断片に、論文の出典がある
        assert re.search(r"\((19|20)\d{2}\)", first), u.id  # 発表年
        assert "批判的に読む" in " ".join(c.text for c in chunks) or "限界" in " ".join(c.text for c in chunks), u.id


def test_harder_high_school_units_exist_in_every_main_subject(store):
    units = store.units()
    for subject in ("国語", "数学", "理科", "社会", "英語"):
        assert len([u for u in units if u.subject == subject and u.grade == "高校生"]) >= 2, subject


def test_seed_missing_adds_only_new_bundled_units_and_keeps_existing_ones(store):
    import sqlite3

    with sqlite3.connect(store._path) as db:  # noqa: SLF001 - 古い DB を再現する
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("DELETE FROM chunks WHERE unit_id = 'univ-nash-equilibrium'")
        db.execute("DELETE FROM units WHERE id = 'univ-nash-equilibrium'")
        db.execute("UPDATE units SET title = '運営者が変えた題名' WHERE id = 'math-pythagoras'")

    assert store.unit("univ-nash-equilibrium") is None
    assert store.seed_missing() == 1
    assert store.unit("univ-nash-equilibrium") is not None
    assert store.unit("math-pythagoras").title == "運営者が変えた題名"  # 既にある単元は触らない
    assert store.seed_missing() == 0  # 2 回目は何も足さない
