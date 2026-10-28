"""ADK の Runner を包む薄い実行層。

セッションはメモリ上のみ（再起動で消える）。ハッカソンの雛形としては十分で、
永続化したい場合は DatabaseSessionService に差し替える。
"""

import asyncio
from dataclasses import dataclass, field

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
    def __init__(self, agent: BaseAgent | Workflow, app_name: str) -> None:
        self._app_name = app_name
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
    ) -> AgentResult:
        """メッセージを 1 つ送り、最後の最終応答テキストと、検索グラウンディングの出典を返す。"""
        existing = await self._sessions.get_session(
            app_name=self._app_name, user_id=user_id, session_id=session_id
        )
        if existing is None:
            await self._sessions.create_session(
                app_name=self._app_name, user_id=user_id, session_id=session_id, state=state or {}
            )

        message = types.Content(role="user", parts=[types.Part(text=text)])
        final_text = ""
        sources: dict[str, Source] = {}

        async with asyncio.timeout(timeout):
            async for event in self._runner.run_async(
                user_id=user_id, session_id=session_id, new_message=message
            ):
                _collect_sources(event, sources)
                if event.is_final_response() and event.content and event.content.parts:
                    joined = "".join(p.text or "" for p in event.content.parts if not getattr(p, "thought", False))
                    if joined.strip():
                        final_text = joined  # Workflow では最後のノード（授業設計）の応答が残る

        return AgentResult(text=final_text, sources=list(sources.values()))


def _collect_sources(event, sources: dict[str, Source]) -> None:
    metadata = getattr(event, "grounding_metadata", None)
    for chunk in getattr(metadata, "grounding_chunks", None) or []:
        web = getattr(chunk, "web", None)
        uri = getattr(web, "uri", None)
        if uri and uri not in sources:
            sources[uri] = Source(title=getattr(web, "title", None) or uri, url=uri)
