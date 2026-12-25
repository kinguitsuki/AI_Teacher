"""ADK の Runner を包む薄い実行層。

セッションはメモリ上のみ（再起動で消える）。ハッカソンの雛形としては十分で、
永続化したい場合は DatabaseSessionService に差し替える。
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from google.adk import Workflow
from google.adk.agents import BaseAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from ..schemas import Source


@dataclass
class AgentResult:
    text: str
    sources: list[Source] = field(default_factory=list)


class AgentRuntime:
    def __init__(self, agent: BaseAgent | Workflow, app_name: str, max_turns: int | None = None) -> None:
        """max_turns: セッションに残す往復数。超えた分は古いものから捨てる。None なら制限しない。"""
        self._app_name = app_name
        self._max_turns = max_turns
        # 同じセッションの処理は 1 つずつ（履歴の整理・削除が、実行中のものとぶつからないように）。使い終わったロックは自動で消える
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._sessions = InMemorySessionService()
        # Workflow はノード、単体のエージェントは agent として Runner へ渡す
        target = {"node": agent} if isinstance(agent, Workflow) else {"agent": agent}
        self._runner = Runner(app_name=app_name, session_service=self._sessions, **target)

    async def ask(
        self,
        *,
        session_id: str,
        text: str,
        state: dict | None = None,
        user_id: str = "student",
        timeout: float = 120,
        attachments: Sequence[tuple[bytes, str]] = (),
        forget: bool = False,
    ) -> AgentResult:
        """メッセージを 1 つ送り、最後の最終応答テキストと、検索グラウンディングの出典を返す。

        attachments: (中身, MIME タイプ) の添付。授業シナリオの PDF を Gemini にそのまま読ませるために使う。
        state: 指示文に差し込む値。会話の途中で変わる（「まず自分で考える」への切り替えなど）ので、毎回上書きする。
        forget: True なら、終わったあとセッションを消す。添付の中身（教員の資料）をメモリに残さないため。
        """
        parts = [types.Part(text=text)]
        parts += [types.Part.from_bytes(data=data, mime_type=mime) for data, mime in attachments]
        message = types.Content(role="user", parts=parts)
        final_text = ""
        sources: dict[str, Source] = {}

        try:
            async with asyncio.timeout(timeout), self._lock(session_id):
                existing = await self._sessions.get_session(
                    app_name=self._app_name, user_id=user_id, session_id=session_id
                )
                if existing is None:
                    await self._sessions.create_session(app_name=self._app_name, user_id=user_id, session_id=session_id)
                async for event in self._runner.run_async(
                    user_id=user_id, session_id=session_id, new_message=message, state_delta=state
                ):
                    _collect_sources(event, sources)
                    if event.is_final_response() and event.content and event.content.parts:
                        joined = "".join(p.text or "" for p in event.content.parts if not getattr(p, "thought", False))
                        if joined.strip():
                            final_text = joined  # Workflow では最後のノード（授業設計）の応答が残る
                await self._trim(user_id, session_id)
        finally:
            if forget:
                await self.forget(session_id, user_id=user_id)

        return AgentResult(text=final_text, sources=list(sources.values()))

    def _lock(self, session_id: str) -> asyncio.Lock:
        return self._locks.setdefault(session_id, asyncio.Lock())

    async def forget(self, session_id: str, *, user_id: str = "student") -> None:
        """セッション（会話の履歴）を消す。無ければ何もしない。"""
        async with self._lock(session_id):
            await self._sessions.delete_session(app_name=self._app_name, user_id=user_id, session_id=session_id)

    async def _trim(self, user_id: str, session_id: str) -> None:
        """古い往復を捨てる。ADK に履歴を削る API は無いので、残す分だけでセッションを作り直す。"""
        if self._max_turns is None:
            return
        key = {"app_name": self._app_name, "user_id": user_id, "session_id": session_id}
        session = await self._sessions.get_session(**key)
        starts = [i for i, event in enumerate(session.events) if event.author == "user"] if session else []
        if session is None or len(starts) <= self._max_turns:
            return
        await self._sessions.delete_session(**key)
        fresh = await self._sessions.create_session(**key)
        for event in session.events[starts[-self._max_turns] :]:
            await self._sessions.append_event(fresh, event)


def _collect_sources(event, sources: dict[str, Source]) -> None:
    metadata = getattr(event, "grounding_metadata", None)
    for chunk in getattr(metadata, "grounding_chunks", None) or []:
        web = getattr(chunk, "web", None)
        uri = getattr(web, "uri", None)
        if uri and uri not in sources:
            sources[uri] = Source(title=getattr(web, "title", None) or uri, url=uri)
