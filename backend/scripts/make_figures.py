"""教材 DB と検索(RAG)を図にする。  実行: python scripts/make_figures.py  → docs/img/*.png

意図: 同梱の教材(51 単元・161 断片)が、教科・学年・進め方でどう分布しているか、
      授業づくりで使う検索(文字の重なり。キー無しで動くモード)が「選んだ単元の教材」を拾えているかを、
      目で見て確かめる。Gemini の埋め込み検索は API キーが必要なため、ここでは評価していない。
依存: app.curriculum(pydantic のみ)と matplotlib。外部 API は呼ばない。
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
import app.curriculum as cur  # noqa: E402

OUT = BACKEND.parent / "docs" / "img"
C = {"slides": "#0072B2", "video": "#D55E00"}
for name in ["Yu Gothic", "Meiryo", "BIZ UDGothic", "Noto Sans CJK JP", "IPAexGothic"]:
    if any(f.name == name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = name
        break
plt.rcParams.update({"axes.unicode_minus": False, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 110})
GRADES = ["小学生", "中学生", "高校生"]


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=130)
    plt.close(fig)
    print("saved", name)


def load_store(tmp: Path) -> cur.CurriculumStore:
    store = cur.CurriculumStore(tmp / "c.sqlite3")
    store.seed_if_empty()
    return store


def fig_coverage(units, chunks):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]
    w = 0.26
    for gi, g in enumerate(GRADES):
        for si, s in enumerate(cur.SUBJECTS):
            us = [u for u in units if u.subject == s and u.grade == g]
            v = sum(u.media == "video" for u in us)
            sl = len(us) - v
            x = si + (gi - 1) * w
            ax.bar(x, sl, w * 0.92, color=C["slides"], alpha=0.35 + 0.3 * gi)
            ax.bar(x, v, w * 0.92, bottom=sl, color=C["video"], alpha=0.35 + 0.3 * gi)
            if sl + v:
                ax.text(x, sl + v + 0.05, str(sl + v), ha="center", fontsize=8)
    ax.set_xticks(range(len(cur.SUBJECTS))); ax.set_xticklabels(cur.SUBJECTS)
    ax.set_ylabel("単元数"); ax.set_ylim(0, 8)
    ax.set_title("教科 × 学年の単元数(左から 小・中・高。濃さ=学年、橙=映像で見せる単元)", fontsize=10)
    ax.bar(0, 0, color=C["slides"], label="slides(資料で進める)"); ax.bar(0, 0, color=C["video"], label="video(映像で見せる)")
    ax.legend(fontsize=8)
    ax = axes[1]
    for si, s in enumerate(cur.SUBJECTS):
        ys = [len(c.text) for c in chunks if next(u.subject for u in units if u.id == c.unit_id) == s]
        ax.scatter(np.random.default_rng(0).normal(si, 0.07, len(ys)), ys, color="#009E73", alpha=0.55, s=22)
        ax.hlines(np.median(ys), si - 0.28, si + 0.28, color="k", lw=2)
    ax.set_xticks(range(len(cur.SUBJECTS))); ax.set_xticklabels(cur.SUBJECTS)
    ax.set_ylabel("教材の断片の長さ(文字数。横線=中央値)")
    ax.set_title(f"断片の長さ(全 {len(chunks)} 件・{len(units)} 単元。1 単元 3〜4 件)", fontsize=10)
    save(fig, "curriculum_coverage.png")


async def retrieval_run(store, units, bonus: float, top_k=4):
    cur.OWN_UNIT_BONUS = bonus
    r = cur.Retriever(store, None, top_k=top_k)
    res = {}
    for u in units:
        res[u.id] = await r.retrieve(u)
    return res


def fig_retrieval(store, units):
    by_id = {u.id: u for u in units}
    out = {}
    for bonus in (0.0, cur.OWN_UNIT_BONUS if cur.OWN_UNIT_BONUS else 0.1):
        out[bonus] = asyncio.run(retrieval_run(store, units, bonus))
    default_bonus = max(out)
    stats = {}
    for b, res in out.items():
        top1 = np.mean([r[0].unit_id == uid for uid, r in res.items()])
        any_own = np.mean([any(c.unit_id == uid for c in r) for uid, r in res.items()])
        share = np.mean([np.mean([c.unit_id == uid for c in r]) for uid, r in res.items()])
        same_subj = np.mean([all(by_id[c.unit_id].subject == by_id[uid].subject for c in r) for uid, r in res.items()])
        stats[b] = (top1, any_own, share, same_subj)
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    labels = ["1 位が選んだ\n単元の断片", "上位 4 件に\n1 件以上含む", "上位 4 件の\n自単元の割合", "上位 4 件が\n全部同じ教科"]
    wd = 0.36
    for i, (b, col) in enumerate(zip(sorted(stats), ["#999999", "#0072B2"])):
        ax.bar(np.arange(4) + (i - 0.5) * wd, stats[b], wd, color=col, label=f"自単元ボーナス {b:g}" + ("(本体の既定)" if b == default_bonus else "(無効)"))
        for x, v in zip(np.arange(4) + (i - 0.5) * wd, stats[b]):
            ax.text(x, v + 0.01, f"{v:.2f}", ha="center", fontsize=8)
    ax.set_xticks(range(4)); ax.set_xticklabels(labels, fontsize=8); ax.set_ylim(0, 1.12)
    ax.set_title("検索(文字の重なり)の自己評価\nクエリ=単元の題名+要約(選んだ単元の教材が拾えるか)", fontsize=10); ax.legend(fontsize=8, loc="lower right")
    # 理科の単元 × 取得した断片の単元(ボーナス無効 = 純粋な類似度)のヒートマップ
    subj = "理科"
    us = [u for u in units if u.subject == subj]
    ids = [u.id for u in us]
    M = np.zeros((len(us), len(us)))
    for i, u in enumerate(us):
        for c in out[0.0][u.id]:
            if c.unit_id in ids:
                M[i, ids.index(c.unit_id)] += 1
    ax = axes[1]
    im = ax.imshow(M, cmap="Blues", vmin=0, vmax=3)
    ax.set_xticks(range(len(us))); ax.set_xticklabels([u.title[:7] for u in us], rotation=60, ha="right", fontsize=7)
    ax.set_yticks(range(len(us))); ax.set_yticklabels([u.title[:9] for u in us], fontsize=7)
    ax.set_xlabel("取得した断片が属する単元"); ax.set_ylabel("選んだ単元(クエリ)")
    for i in range(len(us)):
        for j in range(len(us)):
            if M[i, j]:
                ax.text(j, i, int(M[i, j]), ha="center", va="center", fontsize=8, color="white" if M[i, j] > 1.5 else "black")
    ax.set_title(f"{subj}: どの単元の断片が上位 4 件に入ったか(ボーナス無効)\n対角線に集まれば、自分の単元を拾えている", fontsize=10)
    fig.colorbar(im, ax=ax, fraction=0.04)
    save(fig, "retrieval_selfcheck.png")
    return stats


def main():
    with tempfile.TemporaryDirectory() as t:
        store = load_store(Path(t))
        units = store.units()
        chunks = [c for s in cur.SUBJECTS for c in store.chunks(s)]
        fig_coverage(units, chunks)
        stats = fig_retrieval(store, units)
        print({b: [round(float(x), 3) for x in v] for b, v in stats.items()})
        print(Counter(u.media for u in units))


if __name__ == "__main__":
    main()
