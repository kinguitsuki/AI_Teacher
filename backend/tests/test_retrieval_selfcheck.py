"""教材 DB の検索(文字の重なりモード)の自己評価。docs/img/retrieval_selfcheck.png の数字の裏付け。

同梱の全 51 単元について、「題名+要約」で検索したとき、選んだ単元の教材が拾えているかを固定する。
(クエリに単元自身の語が入っているため甘い評価。Gemini 埋め込みの検索は API キーが必要で、ここには含まない。)
"""

import asyncio

import pytest

import app.curriculum as cur
from app.curriculum import CurriculumStore, Retriever


@pytest.fixture
def store(tmp_path):
    s = CurriculumStore(tmp_path / "c.sqlite3")
    s.seed_if_empty()
    return s


def _run(store, bonus):
    old = cur.OWN_UNIT_BONUS
    cur.OWN_UNIT_BONUS = bonus
    try:
        r = Retriever(store, None, top_k=4)
        return {u.id: asyncio.run(r.retrieve(u)) for u in store.units()}
    finally:
        cur.OWN_UNIT_BONUS = old


def test_every_unit_finds_its_own_material_and_stays_in_subject(store):
    by_id = {u.id: u for u in store.units()}
    res = _run(store, cur.OWN_UNIT_BONUS)
    assert len(res) == 51
    for uid, chunks in res.items():
        assert chunks[0].unit_id == uid  # 1 位は選んだ単元の断片
        assert all(by_id[c.unit_id].subject == by_id[uid].subject for c in chunks)  # 他教科は混ざらない


def test_own_unit_bonus_improves_top1_and_share(store):
    on, off = _run(store, 0.1), _run(store, 0.0)
    top1 = lambda r: sum(v[0].unit_id == k for k, v in r.items())  # noqa: E731
    share = lambda r: sum(c.unit_id == k for k, v in r.items() for c in v)  # noqa: E731
    assert top1(on) >= top1(off) and share(on) > share(off)
