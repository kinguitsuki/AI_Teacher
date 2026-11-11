"""ローカル環境の授業で、先生が読む台詞を、口の同期つきの動画にして、事前に作っておく。

口の同期（lipsink_talk）は、音声の約 37 倍の時間がかかる（10 秒の台詞で約 6.5 分）。授業の最中には作れないので、
動画の審査の録画の前などに、ここで作っておく。授業では、できている台詞だけ動画で話し、ほかは画像＋ブラウザの音声になる。

手順（backend フォルダーで）:
  1. lipsink_talk のサーバーを起動する（別のターミナル。GPU を使うので、ほかの重い作業は止める）:
       cd C:\\project\\practice\\parts\\lipsink_talk
       $env:IMAGE_UPSCALE_SIDE="0"; $env:FACE_RESTORE_WEIGHT="0"; $env:LATENTSYNC_STEPS="20"; $env:LATENTSYNC_GUIDANCE="2.0"
       .venv\\Scripts\\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8100
  2. backend/.env に LIPSYNC_FACE_PATH（顔画像）と LIPSYNC_URL=http://127.0.0.1:8100 を書く
  3. .venv\\Scripts\\python.exe -m scripts.prerender_clips <unit_id> [--dry-run]

授業は、ローカル環境の授業と同じ作り方（同じ教材・同じモデル・同じ指示）で作る。授業は保管されるので、
あとで画面から同じ単元を始めると、同じ台詞になり、作った動画が使われる。
"""

import asyncio
import sys
import tempfile
import time
from pathlib import Path

from app.agents.openai_compat import LocalLessonPlanner, OpenAiCompatClient, unload
from app.config import Settings
from app.curriculum import CurriculumStore, GeminiEmbedder, Retriever
from app.lesson_rules import sanitize_lesson
from app.services.clips import ClipStore, narration_texts, render_clip, synthesize_sapi


async def main(unit_id: str | None, dry_run: bool, limit: int | None) -> int:
    settings = Settings()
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

    clips = ClipStore(settings.clip_dir, settings.lipsync_face_path, settings.lipsync_voice)
    if clips.face is None:
        print("先生の顔画像がありません（backend/.env の LIPSYNC_FACE_PATH を確認してください）")
        return 1
    if not dry_run and not settings.lipsync_url:
        print("LIPSYNC_URL が未設定です（例 http://127.0.0.1:8100）")
        return 1

    # アプリと同じ調べ方（本物のモードなら埋め込み、モックなら文字の重なり）で教材を選ぶ。違うと、授業の中身が変わってしまう
    embedder = None if settings.use_mock else GeminiEmbedder(settings.google_api_key.get_secret_value(), settings.embedding_model)
    chunks = await Retriever(store, embedder, top_k=settings.retrieval_top_k).retrieve(unit)
    client = OpenAiCompatClient(
        settings.local_llm_base_url,
        settings.local_llm_model,
        settings.local_llm_api_key.get_secret_value() if settings.local_llm_api_key else None,
        settings.local_llm_timeout_seconds,
    )
    planner = LocalLessonPlanner(client, cache_dir=settings.local_lesson_cache_dir or None)
    print(f"授業を作ります（{settings.local_llm_model}。保管があれば、それを使います）: {unit.title}")
    lesson, _ = await planner.plan(
        lesson_id="prerender", topic=unit.title, grade=unit.grade or "指定なし", materials=[c.text for c in chunks], media=unit.media
    )
    lesson = sanitize_lesson(lesson, unit.media)  # アプリが画面に出す台詞と同じ（長さの切り詰め後）
    texts = narration_texts(lesson, unit.media)
    todo = [t for t in texts if clips.get(clips.key(t)) is None][:limit]
    chars = sum(len(t) for t in todo)
    print(f"台詞 {len(texts)} 件のうち、未作成 {len(todo)} 件（{chars} 字。目安 {chars / 5 * 37 / 60:.0f} 分）")
    if dry_run or not todo:
        return 0

    await unload(settings.local_llm_base_url, settings.local_llm_model)  # GPU（VRAM 8GB）を、口の同期に空ける
    with tempfile.TemporaryDirectory() as tmp:
        for i, text in enumerate(todo, 1):
            started = time.monotonic()
            print(f"[{i}/{len(todo)}] {text[:30]}… を作っています")
            wav = synthesize_sapi(text, clips.voice, Path(tmp) / f"{i}.wav")
            data = await render_clip(settings.lipsync_url, clips.face, wav)
            clips.put(clips.key(text), data)
            print(f"    できました（{(time.monotonic() - started) / 60:.1f} 分）")
    print("完了。画面でローカル環境を選んで、同じ単元を始めると、この動画が使われます。")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.isdigit()]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    sys.exit(asyncio.run(main(args[0] if args else None, "--dry-run" in sys.argv, limit)))
