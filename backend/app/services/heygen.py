"""HeyGen LiveAvatar のセッショントークン発行（FULL mode）。

API キーはこのバックエンドだけが持つ。ブラウザには短命のセッショントークンだけを渡す。

【制限モードの利用】
FULL mode では context を指定しないと、アバター内蔵の LLM は応答しない「制限モード」になる。
それでも生徒の発話の文字起こし（user.transcription）はクライアントへ届く。
そこで「生徒の声 -> 文字起こし -> こちらの ADK エージェントが回答 -> avatar.speak_text」という流れにし、
頭脳を Google の Gemini / ADK に置く。そのため avatar_persona には context_id を入れない。
"""

import logging

import httpx

from ..config import SANDBOX_AVATAR_ID, Settings
from ..schemas import AvatarSession

log = logging.getLogger("ai_teacher.heygen")


class HeyGenError(Exception):
    pass


def build_token_request(settings: Settings) -> dict:
    avatar_id = settings.heygen_avatar_id
    if settings.heygen_sandbox:
        avatar_id = SANDBOX_AVATAR_ID  # サンドボックスで使えるのはこの 1 体だけ
    if not avatar_id:
        raise HeyGenError("HEYGEN_AVATAR_ID が未設定です")

    body: dict = {
        "mode": "FULL",
        "avatar_id": avatar_id,
        "is_sandbox": settings.heygen_sandbox,
        "max_session_duration": settings.heygen_max_session_seconds,
        "interactivity_type": "CONVERSATIONAL",
    }
    if settings.heygen_voice_agent_id:
        body["voice_agent"] = {"id": settings.heygen_voice_agent_id, "language": "ja"}
    else:
        persona: dict = {"language": "ja"}  # context_id は入れない（= 制限モード）
        if settings.heygen_voice_id:
            persona["voice_id"] = settings.heygen_voice_id
        body["avatar_persona"] = persona  # 非推奨だが、事前登録なしで動く
    return body


async def create_session(settings: Settings, client: httpx.AsyncClient | None = None) -> AvatarSession:
    if settings.heygen_api_key is None:
        return AvatarSession(mock=True)

    body = build_token_request(settings)
    headers = {"X-API-KEY": settings.heygen_api_key.get_secret_value(), "accept": "application/json"}
    url = f"{settings.heygen_api_base}/v1/sessions/token"

    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=15)
    try:
        response = await client.post(url, json=body, headers=headers)
    except httpx.HTTPError as exc:
        log.warning("heygen request failed: %s", type(exc).__name__)
        raise HeyGenError("HeyGen へ接続できませんでした") from exc
    finally:
        if owns_client:
            await client.aclose()

    if response.status_code != 200:
        # 応答本文には入力の一部やアカウント情報が含まれうるため、ステータスだけを記録する
        log.warning("heygen returned status %s", response.status_code)
        raise HeyGenError("HeyGen がトークンの発行を拒否しました")

    try:
        data = response.json()["data"]
        return AvatarSession(
            mock=False,
            session_token=data["session_token"],
            session_id=data["session_id"],
            sandbox=settings.heygen_sandbox,
            max_session_seconds=settings.heygen_max_session_seconds,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise HeyGenError("HeyGen の応答の形式が想定と異なります") from exc
