"""OpenAI 互換の API（Ollama・vLLM・Hugging Face Inference Providers）で授業を作る。

「ローカル」環境で使う。Gemini の代わりに、この PC の Qwen（Ollama）などが、授業の設計と生徒との会話を受け持つ。
本番の授業づくり（ADK + Gemini）と同じ指示文（prompts.py）を使い、出力も同じ検証（lesson_rules）にかける。

Gemini との違い:
- Google 検索ができない。調査担当の代わりに、教材 DB の教材（と、シナリオ・答案）を「調査メモ」にする。
- 出力の形は、JSON スキーマをプロンプトと response_format で伝える（Gemini の output_schema の代わり）。
- PDF は読めない（添付できない）。シナリオは .md と .xlsx を使える。
接続先は運営者の設定（LOCAL_LLM_BASE_URL）だけ。画面から渡す口は作らない（SSRF 対策）。
"""

import hashlib
import json
import logging
import os
import re
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

import httpx

from ..lesson_rules import (
    MAX_MATERIAL_CHARS,
    LessonRejected,
    as_data,
    build_lesson_context,
    parse_lesson_json,
    sanitize_lesson,
)
from ..scenario import Scenario
from ..schemas import Lesson, Source
from .prompts import ANSWER_MODES, CHAT_INSTRUCTION, LESSON_WRITER_INSTRUCTION

log = logging.getLogger("ai_teacher.local_llm")

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)  # 考えを出力するモデルの思考部分
# 会話の指示文は、Google 検索を使う前提で書かれている。検索がない環境では、その部分だけを差し替える
_SEARCH_LINE = "授業の内容で足りないときは Google 検索で確認し、確認できないことは「わからない」と正直に言う。"
_NO_SEARCH_LINE = "授業の内容で足りないことは、確かでなければ「わからない」と正直に言う（推測で答えない）。"
_LOCAL_EXTRA = (
    "- 日本語だけで話す（中国語の簡体字や英語を混ぜない）。式の意味は、授業の内容に合わせて正確に言う。\n"
    "- 生徒に映像を見たいと言われたら、画面の映像や『映像をもう一度見る』ボタンを確認するよう案内する。映像が見られないと断定しない。\n"
)
LOCAL_CHAT_INSTRUCTION = CHAT_INSTRUCTION.replace(_SEARCH_LINE, _NO_SEARCH_LINE) + _LOCAL_EXTRA


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_memo(
    topic: str,
    grade: str,
    media: str,
    materials: Sequence[str] = (),
    scenario_text: str | None = None,
    minutes: int | None = None,
    purpose: str = "lesson",
    curriculum: bool = False,
) -> str:
    """調査担当の出力と同じ形式の「調査メモ」。教材 DB の教材などを、事実の箇条書きとして並べる。"""
    lines = [f"題材: {topic}", f"学年: {grade}", f"形式: {media}"]
    if purpose != "lesson":
        lines.append(f"目的: {purpose}")
    if minutes is not None:
        lines.append(f"授業時間: {minutes}分")
    if curriculum:
        lines.append("カリキュラム: 複数単元の表。題材に該当する単元だけを使う")
    if materials:
        lines += [f"- {_clip(as_data(text), MAX_MATERIAL_CHARS)}（教材{i}）" for i, text in enumerate(materials, 1)]
    else:
        lines.append("- （教材なし。一般的な知識の範囲で、確かなことだけを書く）")
    if scenario_text:
        lines.append(f"<scenario>\n{_clip(as_data(scenario_text), 20_000)}\n</scenario>")
    lines.append("授業の文章はすべて日本語で書く（中国語の簡体字や英語を混ぜない）。")
    return "\n".join(lines)


def writer_prompt() -> str:
    """授業設計担当の指示に、出力の形（JSON スキーマ）を足す。"""
    schema = json.dumps(Lesson.model_json_schema(), ensure_ascii=False)
    return (
        LESSON_WRITER_INSTRUCTION
        + "\n出力は、次の JSON スキーマに合う JSON オブジェクト 1 つだけ（前置き・説明・コードフェンスは付けない）。\n"
        + schema
    )


class OpenAiCompatClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 300,
        *,
        local: bool = True,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self.model = model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._timeout = timeout
        self._local = local  # True: Ollama など。考える段階を省き、JSON スキーマで出力を縛る
        self._http = http

    async def complete(self, messages: list[dict], *, schema: dict | None = None, temperature: float = 0.4) -> str:
        payload: dict = {"model": self._model, "messages": messages, "temperature": temperature}
        if self._local:
            payload["reasoning_effort"] = "none"  # 授業づくりでは、長い「考える」時間を省く（対応しないモデルは無視する）
        if schema is not None and self._local:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "lesson", "schema": schema}}
        client = self._http or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(self._url, headers=self._headers, json=payload)
        except httpx.HTTPError as exc:
            log.warning("local llm request failed: %s", type(exc).__name__)
            raise LessonRejected("ローカルのモデルに接続できませんでした") from exc
        finally:
            if self._http is None:
                await client.aclose()
        if response.status_code != 200:
            log.warning("local llm returned status %s", response.status_code)
            raise LessonRejected("ローカルのモデルがエラーを返しました")
        try:
            content = response.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LessonRejected("ローカルのモデルの応答の形式が想定と異なります") from exc
        return _THINK.sub("", content).strip()


def balance_answers(lesson: Lesson) -> Lesson:
    """クイズの正解の位置を、問題ごとにばらす。小さいモデルは、いつも 1 番目を正解にしがち。

    選択肢の並びを巡回させる（順序の関係は保つ。内容は変えない）。i 問目の正解を、i 番目（選択肢の数で割った余り）へ動かす。
    """
    quiz = []
    for i, item in enumerate(lesson.quiz):
        n = len(item.choices)
        if n < 2 or not 0 <= item.answer_index < n:
            quiz.append(item)
            continue
        shift = (i % n) - item.answer_index
        choices = [item.choices[(j - shift) % n] for j in range(n)]
        quiz.append(item.model_copy(update={"choices": choices, "answer_index": i % n}))
    return lesson.model_copy(update={"quiz": quiz})


class LocalLessonPlanner:
    """LessonPlanner の実装（OpenAI 互換 API 版）。"""

    def __init__(self, client: OpenAiCompatClient, cache_dir: str | Path | None = None) -> None:
        self._client = client
        # 同じ入力（モデル・指示・調査メモ）なら、同じ授業を返す。事前に作った先生の動画（台詞ごと）を、そのまま使えるようにする
        self._cache = Path(cache_dir) if cache_dir else None
        self._system = writer_prompt()
        self._schema = Lesson.model_json_schema()

    def _cache_path(self, memo: str) -> Path | None:
        if self._cache is None:
            return None
        digest = hashlib.sha256("\n".join([self._client.model, self._system, memo]).encode()).hexdigest()
        return self._cache / f"{digest}.json"

    async def plan(
        self,
        *,
        lesson_id: str,
        topic: str,
        grade: str,
        materials: Sequence[str] = (),
        media: str = "video",
        scenario: Scenario | None = None,
        minutes: int | None = None,
        purpose: str = "lesson",
    ) -> tuple[Lesson, list[Source]]:
        if scenario is not None and scenario.data:
            raise LessonRejected("ローカル環境では PDF を読めません（.md または .xlsx を使ってください）")
        memo = build_memo(topic, grade, media, materials, scenario.text if scenario else None, minutes, purpose, scenario.curriculum if scenario else False)
        # 保管するのは、教材から作ったふつうの授業だけ。答案・弱点・間違いノートや、先生が渡した資料から作った授業は、
        # 個人の情報や非公開の内容が入りうるので、ディスクに残さない
        cached = self._cache_path(memo) if purpose == "lesson" and scenario is None else None
        if cached is not None and cached.is_file():
            try:
                saved = Lesson.model_validate_json(cached.read_text(encoding="utf-8"))
                return sanitize_lesson(saved, media, minutes, purpose), []
            except (ValueError, LessonRejected):
                cached.unlink(missing_ok=True)  # 壊れた・授業として成り立たない保管は捨てて、作り直す
        messages = [{"role": "system", "content": self._system}, {"role": "user", "content": memo}]
        for attempt in (1, 2):
            text = await self._client.complete(messages, schema=self._schema)
            try:
                # 検証を通ったものだけを保管する（通らないものを残すと、同じ単元がずっと失敗し続ける）
                lesson = balance_answers(sanitize_lesson(parse_lesson_json(text), media, minutes, purpose))
                if cached is not None and lesson.allowed:
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    tmp = cached.with_name(f"{uuid.uuid4().hex}.tmp")  # 書き込み途中のファイルを読ませない
                    tmp.write_text(lesson.model_dump_json(), encoding="utf-8")
                    os.replace(tmp, cached)
                return lesson, []  # 検索をしないので、出典はなし
            except LessonRejected:
                if attempt == 2:
                    raise
                messages += [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": "JSON スキーマに合い、必須の項目が空でない JSON オブジェクト 1 つだけを、もう一度出力してください。"},
                ]
        raise AssertionError("unreachable")


class LocalChatResponder:
    """ChatResponder の実装（OpenAI 互換 API 版）。直近の数往復だけを覚える。"""

    def __init__(self, client: OpenAiCompatClient, *, max_lessons: int = 200, max_turns: int = 4) -> None:
        self._client = client
        self._history: OrderedDict[str, list[dict]] = OrderedDict()
        self._max_lessons = max_lessons
        self._max_turns = max_turns

    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson, mode: str = "direct") -> str:
        system = LOCAL_CHAT_INSTRUCTION.replace("{answer_mode}", ANSWER_MODES.get(mode, ANSWER_MODES["direct"])).replace("{lesson_context}", build_lesson_context(lesson))
        history = self._history.setdefault(lesson_id, [])
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": message}]
        text = await self._client.complete(messages, temperature=0.6)
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": text}]
        del history[: -2 * self._max_turns]
        self._history.move_to_end(lesson_id)
        while len(self._history) > self._max_lessons:
            self._history.popitem(last=False)
        return text

    async def forget(self, lesson_id: str) -> None:
        self._history.pop(lesson_id, None)


async def unload(base_url: str, model: str, timeout: float = 10) -> None:
    """Ollama のモデルを、メモリ（GPU）から降ろす。口の同期（VRAM 8GB を使う）の前に、GPU を空けるため。失敗しても無視する。"""
    root = base_url.rstrip("/").removesuffix("/v1")
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            await client.post(f"{root}/api/generate", json={"model": model, "keep_alive": 0})
    except httpx.HTTPError:
        pass


async def probe(base_url: str, model: str, api_key: str | None = None, timeout: float = 1.5) -> str | None:
    """接続先とモデルが使えるかを軽く確かめる。使えないときは、画面に出せる理由（日本語）を返す。"""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(f"{base_url.rstrip('/')}/models", headers=headers)
    except httpx.HTTPError:
        return "ローカルのモデルに接続できません（Ollama が起動していません）"
    if response.status_code != 200:
        return "ローカルのモデルの状態を確認できません"
    try:
        ids = {m.get("id") for m in response.json().get("data", [])}
    except ValueError:
        return None  # 一覧を読めない接続先は、使えるものとして扱う
    # Ollama は、タグを省いたモデル名を「:latest」付きで返す
    if ids and model not in ids and f"{model}:latest" not in ids:
        return f"モデル {model} が見つかりません（ollama pull / create で用意してください）"
    return None
