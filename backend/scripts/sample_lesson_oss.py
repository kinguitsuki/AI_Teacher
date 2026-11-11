"""Qwen など、Gemini 以外のモデルで授業のサンプルを 1 つ作る（プロンプトの確認用）。

アプリの「ローカル」環境と同じ部品（app/agents/openai_compat.py）を、画面なしで動かす。
OpenAI 互換の API（Ollama・vLLM・Hugging Face Inference Providers）なら、どれでもよい。
調査担当（Google 検索）の代わりに、教材 DB の教材を「調査メモ」にする。

使い方（backend フォルダーで）:
  .venv\\Scripts\\python.exe -m scripts.sample_lesson_oss                      # 単元の一覧
  .venv\\Scripts\\python.exe -m scripts.sample_lesson_oss sci-photosynthesis   # 授業を 1 つ作る
  .venv\\Scripts\\python.exe -m scripts.sample_lesson_oss math-pythagoras --out sample.json

接続先は backend/.env（無ければ、ローカルの Ollama）:
  既定（Ollama）: LOCAL_LLM_BASE_URL / LOCAL_LLM_MODEL / LOCAL_LLM_API_KEY をそのまま使う
  Hugging Face で試すとき: LLM_BASE_URL=https://router.huggingface.co/v1  LLM_MODEL=Qwen/...  LLM_API_KEY=hf_...
"""

import asyncio
import json
import sys
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.agents.openai_compat import LocalLessonPlanner, OpenAiCompatClient
from app.config import Settings
from app.curriculum import CurriculumStore, Retriever, Unit
from app.lesson_rules import attach_slide_images, build_video_prompt, review_lesson, sanitize_lesson
from app.schemas import Lesson


class OverrideSettings(BaseSettings):
    """LLM_* があれば、ローカル環境の設定（LOCAL_LLM_*）より優先する。Hugging Face など、別の接続先を試すため。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None


def show(lesson: Lesson, unit: Unit) -> None:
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


async def main(unit_id: str | None, out: Path | None) -> int:
    settings, override = Settings(), OverrideSettings()
    store = CurriculumStore(settings.curriculum_db_path)
    store.seed_if_empty(settings.curriculum_seed_path)
    if unit_id is None:
        for u in store.units():
            print(f"{u.id}\t{u.subject}・{u.grade}\t{u.title}\t[{u.media}]")
        return 0
    unit = next((u for u in store.units() if u.id == unit_id), None)
    if unit is None:
        print(f"単元が見つかりません: {unit_id}")
        return 1

    other = override.llm_base_url is not None  # Ollama 以外（Hugging Face など）
    base_url = override.llm_base_url or settings.local_llm_base_url
    model = override.llm_model or settings.local_llm_model
    key = override.llm_api_key or settings.local_llm_api_key
    if other and key is None:
        print("LLM_API_KEY が未設定です（backend/.env に Hugging Face のトークンを書いてください）")
        return 1

    client = OpenAiCompatClient(base_url, model, key.get_secret_value() if key else None, settings.local_llm_timeout_seconds, local=not other)
    chunks = await Retriever(store, None, top_k=settings.retrieval_top_k).retrieve(unit)  # 埋め込みなし（文字の重なり）
    print(f"モデル: {model} / {base_url} / 単元: {unit.title}（{unit.grade}・{unit.media}）/ 教材 {len(chunks)} 件")

    lesson, _ = await LocalLessonPlanner(client).plan(
        lesson_id="sample", topic=unit.title, grade=unit.grade, materials=[c.text for c in chunks], media=unit.media
    )
    lesson = attach_slide_images(sanitize_lesson(lesson, unit.media), chunks)
    show(lesson, unit)
    if out:
        out.write_text(json.dumps(lesson.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"保存しました: {out}")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_path = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else None
    sys.exit(asyncio.run(main(args[0] if args else None, out_path)))
