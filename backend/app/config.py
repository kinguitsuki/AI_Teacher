"""設定。環境変数（または backend/.env）から読み込む。

秘密情報（API キー・アクセスコード）は SecretStr で保持し、ログや例外メッセージに出さない。
"""

import os
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# HeyGen LiveAvatar のサンドボックスで使える唯一のアバター（Wayne）。
# サンドボックスはクレジットを消費せず、セッションは約 1 分で終了する。
SANDBOX_AVATAR_ID = "dd73ea75-1218-4ef3-92ce-606d5f7fbc0a"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Google（Gemini / ADK / Omni 動画生成） ---
    google_api_key: SecretStr | None = None
    lesson_model: str = "gemini-3.8-flash"  # 授業の設計。品質重視
    chat_model: str = "gemini-3.5-flash-lite"  # 生徒との対話。低遅延・低コスト重視
    video_model: str = "gemini-omni-1.2-flash"  # Veo 3.1 は 2026-10-22 に停止済み。後継の Omni を使う（1.1 は 2026-12-03 から 1.2 へ自動転送）
    video_resolution: str = "720p"
    # 動画の長さ（秒）。3〜15。未指定なら API の既定（10 秒）。料金は秒数に比例する（720p で約 $0.07/秒）ので、
    # 授業にどのくらい要るかを決めるまでは、短く（3〜5 秒）して試す。
    video_duration_seconds: int | None = Field(default=None, ge=3, le=15)
    # 先生の参照画像（PNG / JPEG）。置かれていれば、授業映像にこの先生が登場し、日本語で話す。未配置なら従来どおり。
    # 本人の同意のある写真だけを置く（Git には入れない: backend/demo-assets/ は .gitignore 済み）。
    video_reference_image_path: str | None = "demo-assets/teacher-reference.png"
    video_enabled: bool = True  # False なら、動画の生成を呼ばない（無料枠で授業だけ試すとき。映像なしで進む）
    video_timeout_seconds: float = 300
    agent_timeout_seconds: float = 120
    # 先生の声（Gemini の音声合成）。本物のモードだけで動く。使えないとき・無効のときは、画面がブラウザの読み上げに戻る
    tts_enabled: bool = True
    tts_model: str = "gemini-3.8-flash-tts"
    tts_voice: str = "Charon"  # 落ち着いた男性の声。声の名前は AI Studio の音声合成の一覧にあるもの
    tts_cache_dir: str = ".cache/speech"
    tts_timeout_seconds: float = 60

    # --- ローカル環境（この PC の Qwen など。Ollama・vLLM の OpenAI 互換 API）---
    # トップページの「ローカル」で使う。無料で、キーも要らない。映像とアバターは使わない。接続先は運営者の設定だけ。
    local_enabled: bool = True
    local_llm_base_url: str = "http://127.0.0.1:11434/v1"
    # Ollama の既定の文脈（4096 トークン）では授業のプロンプトが収まらない。docs/local-environment.md の手順で広げたモデルを使う
    local_llm_model: str = "qwen3.5-9b-ja"
    local_llm_api_key: SecretStr | None = None
    local_llm_timeout_seconds: float = 300

    # デモ環境: Ollama の 4B モデルを使う。接続できなければサンプル授業へ戻す。
    demo_llm_enabled: bool = True
    demo_llm_model: str = "qwen3.5-4b-ja"
    teacher_photo_path: str | None = "demo-assets/teacher.jpg"  # デモで表示する先生の写真。未配置ならイラスト
    # デモで先生の場所に流す動画（事前に Omni で作った、先生が話している映像）。あれば写真の代わりに、くり返し再生する。
    teacher_video_path: str | None = "demo-assets/omni-ref-test.mp4"

    # ローカル環境の先生（口の同期の動画。lipsink_talk）。作るのに音声の約 37 倍かかるので、事前に作る（scripts/prerender_clips.py）
    lipsync_face_path: str | None = None  # 先生の顔画像（サンプル男性など）。未設定なら、イラストの先生
    lipsync_url: str | None = None  # lipsink_talk のサーバー（例 http://127.0.0.1:8100）。事前に作るときだけ使う
    lipsync_voice: str = "Microsoft Haruka Desktop"  # Windows の音声合成（SAPI）の声の名前
    clip_dir: str = ".cache/clips"
    local_lesson_cache_dir: str | None = ".cache/local-lessons"  # 同じ単元は同じ授業にする（事前に作った動画が使える）。空なら無効

    # --- HeyGen LiveAvatar ---
    heygen_api_key: SecretStr | None = None
    heygen_avatar_id: str | None = None
    heygen_voice_id: str | None = None
    # 事前登録した voice_agent を使う場合。avatar_persona は非推奨なので、本番ではこちらを推奨
    heygen_voice_agent_id: str | None = None
    heygen_sandbox: bool = True  # 既定は安全側（クレジット消費なし）。本番だけ false にする
    heygen_max_session_seconds: int = 300
    heygen_api_base: str = "https://api.liveavatar.com"

    # --- アプリ ---
    # None のときは「Google の API キーが無ければモック」。True/False で明示指定もできる。
    mock_mode: bool | None = None
    demo_access_code: SecretStr | None = None  # 設定すると、高コストな API に X-Demo-Code ヘッダーを要求する
    # 本物のモードを localhost 以外の ALLOWED_HOSTS で公開するときは、アクセスコードが無いと起動しない。
    # 前段（IAP など）で利用者を絞っていて、コードが要らないと分かっているときだけ True にする
    allow_open_access: bool = False
    access_code_failures_per_minute: int = Field(default=10, ge=1)  # アクセスコード・管理トークンの間違いの上限（総当たり対策）
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # BadHost（Starlette CVE-2026-48710）対策。本番では実際のドメインだけを指定する
    allowed_hosts: str = "localhost,127.0.0.1"
    enable_docs: bool = False
    # 画面は準備中に 2 秒ごとに確認する（1 人 60/2 = 30 回/分）。同じ接続元の 2 人分 60 + ほかの操作の余裕 30 = 90
    rate_limit_per_minute: int = 90
    # 前段のプロキシ（nginx・ロードバランサー）の IP か CIDR をカンマ区切りで。ここに書いた相手から来たときだけ、X-Forwarded-For を信じる。
    # 空（既定）なら転送ヘッダーは無視する（誰でも偽れるため）。プロキシの背後で空のままだと、全員が同じ接続元として数えられる
    trusted_proxies: str = ""
    # 授業の設計（Gemini。1 件で調査・執筆の複数回の呼び出しと検索）の 1 日の上限。本物のモードだけ。保管済みの台本は数えない。0 なら新しく作らない
    max_lessons_per_day: int = Field(default=50, ge=0)
    # HeyGen への接続の 1 日の上限。最長の時間は、この回数 × heygen_max_session_seconds（既定で 20 × 5 分 = 100 分）。0 なら接続しない
    max_avatar_sessions_per_day: int = Field(default=20, ge=0)
    max_videos_per_day: int = 20  # Omni は従量課金。DoS が金銭被害に直結するため上限を設ける。本物のモードだけ
    max_chats_per_day: int = 1000  # 会話（Gemini）の 1 日の上限。本物のモードだけ
    max_speech_per_day: int = 2000  # 音声合成の 1 日の上限。保管済みの音声の再生は数えない
    max_chat_turns: int = 10  # 1 つの授業の会話で、モデルに渡す・メモリに残す往復数。古いものから捨てる
    max_stored_lessons: int = 200
    max_restored_lessons: int = 200  # お気に入りから見返す授業の枠。作成中・受講中の授業を追い出さないよう、別に数える
    video_cache_dir: str = ".cache/videos"
    # 単元ごとの台本・映像・先生の映像の保管庫。一度作ったら、管理画面で消すまで作り直さない（本物のモードだけ。空なら無効）
    # コンテナでは /app/library になる。非 root で書けるよう、Dockerfile で用意している（名前を変えるときは両方を直す）
    library_dir: str = "library"
    # 「自分の教材」の授業（目的が授業のものだけ）も、できあがった台本と映像を保管庫に入れて、同じ資料なら使いまわす。
    # 資料のファイルは保存しないが、授業の内容はサーバーのディスクに残るため、運営者が許可したときだけ（既定は無効）
    original_lesson_library: bool = False
    # 管理画面のトークン。未設定なら管理機能は無効（404）。運営者が決める値で、API キーとは別
    admin_token: SecretStr | None = None
    mock_video_delay_seconds: float = 3.0  # モックでも「映像を準備中」の時間を再現する（テストでは 0）

    # --- MCP 連携（外部の学習サービス） ---
    # 接続先の定義ファイル（JSON）。運営者だけが置く。画面から接続先は増やせない。
    # 未指定のとき、モックモードならデモの連携先（プロセス内）、本物のモードなら連携なし。
    mcp_connectors_path: str | None = None

    # --- 教材 DB と検索（RAG） ---
    curriculum_db_path: str = ".cache/curriculum.sqlite3"
    curriculum_seed_path: str | None = None  # None なら同梱のサンプル教材。DB が空のときだけ投入する
    embedding_model: str = "gemini-embedding-001"  # 検索用の埋め込み。本物のモードだけで使う（要・実機確認）
    retrieval_top_k: int = 4

    @field_validator("google_api_key", "local_llm_api_key", "heygen_api_key", "demo_access_code", "admin_token")
    @classmethod
    def _blank_is_unset(cls, value: SecretStr | None) -> SecretStr | None:
        """`GOOGLE_API_KEY=` のような空の値は「未設定」。空のキーで本物のモードになったり、空のコードで素通しになったりしない。"""
        return value if value is not None and value.get_secret_value().strip() else None

    @property
    def use_mock(self) -> bool:
        if self.mock_mode is not None:
            return self.mock_mode
        return self.google_api_key is None

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def hosts(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def local_only(self) -> bool:
        """この PC からしか使わない設定か（ALLOWED_HOSTS が localhost だけ）。"""
        return all(h in ("localhost", "127.0.0.1", "[::1]", "::1") for h in self.hosts)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def export_google_credentials(settings: Settings) -> None:
    """ADK は GOOGLE_API_KEY を環境変数から読むため、.env の値をプロセス環境へ渡す。"""
    if settings.google_api_key is not None:
        os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key.get_secret_value())
