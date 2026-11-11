"""授業のサンプルを 1 つ作って、中身と品質の目安（review_lesson）を表示する。プロンプトの調整の確認用。

使い方（backend フォルダーで）:
  .venv\\Scripts\\python.exe -m scripts.sample_lesson                  # 一覧を表示
  .venv\\Scripts\\python.exe -m scripts.sample_lesson <unit_id>        # その単元で授業を 1 つ作る
  .venv\\Scripts\\python.exe -m scripts.sample_lesson <unit_id> --out sample.json

- backend/.env の GOOGLE_API_KEY と LESSON_MODEL を使う（本物の Gemini を呼ぶ。無料枠のモデルでも動く）。
- 動画は作らない（動画プロンプトの文面だけを表示する。Omni の課金は発生しない）。
- 教材 DB の検索（RAG）は、埋め込みを使わず文字の重なりで行う（呼び出しを最小にして、無料枠を節約する）。
"""

import asyncio
import json
import sys
import uuid
from pathlib import Path

from app.agents.teacher import AdkLessonPlanner
from app.config import Settings, export_google_credentials
from app.curriculum import CurriculumStore, Retriever
from app.lesson_rules import attach_slide_images, build_video_prompt, review_lesson, sanitize_lesson


async def main(unit_id: str | None, out: Path | None) -> int:
    settings = Settings()
    store = CurriculumStore(settings.curriculum_db_path)
    store.seed_if_empty(settings.curriculum_seed_path)

    if unit_id is None:
        for unit in store.units():
            print(f"{unit.id}\t{unit.subject}・{unit.grade}\t{unit.title}\t[{unit.media}]")
        return 0

    unit = next((u for u in store.units() if u.id == unit_id), None)
    if unit is None:
        print(f"単元が見つかりません: {unit_id}")
        return 1
    if settings.google_api_key is None:
        print("GOOGLE_API_KEY が未設定です（backend/.env に書いてください）")
        return 1

    export_google_credentials(settings)
    chunks = await Retriever(store, None, top_k=settings.retrieval_top_k).retrieve(unit)  # 埋め込みなし（文字の重なり）
    planner = AdkLessonPlanner(settings.lesson_model, timeout=settings.agent_timeout_seconds)
    print(f"モデル: {settings.lesson_model} / 単元: {unit.title}（{unit.grade}・{unit.media}）/ 教材 {len(chunks)} 件")

    lesson, sources = await planner.plan(
        lesson_id=uuid.uuid4().hex,
        topic=unit.title,
        grade=unit.grade,
        materials=[c.text for c in chunks],
        media=unit.media,
    )
    lesson = attach_slide_images(sanitize_lesson(lesson, unit.media), chunks)

    print("\n=== 導入 ===\n" + lesson.intro)
    print("\n=== 解説 ===\n" + lesson.explanation)
    print("\n=== 要点 ===\n" + "\n".join(f"- {p}" for p in lesson.key_points))
    for i, s in enumerate(lesson.slides, 1):
        print(f"\n--- スライド {i}: {s.title} ---\n" + "\n".join(f"・{p}" for p in s.points) + f"\n[説明] {s.narration}")
    for i, q in enumerate(lesson.quiz, 1):
        marks = "\n".join(f"  {'*' if j == q.answer_index else ' '} {c}" for j, c in enumerate(q.choices))
        print(f"\n=== クイズ {i} ===\n{q.question}\n{marks}\n  解説: {q.explanation}")
    if unit.media == "video":
        print("\n=== 動画プロンプト（Omni へ送る文）===\n" + build_video_prompt(lesson))

    notes = review_lesson(lesson, unit.media)
    print("\n=== 点検 ===\n" + ("\n".join(f"! {n}" for n in notes) if notes else "気になる点はありません"))
    print(f"（検索の出典 {len(sources)} 件）")
    if out:
        out.write_text(json.dumps(lesson.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"保存しました: {out}")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_path = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else None
    sys.exit(asyncio.run(main(args[0] if args else None, out_path)))
