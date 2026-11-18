# AI_Teacher

Google AI Challenge（締切 2026-11-30）応募作。HeyGen のアバター先生 + Gemini / ADK + Gemini Omni の動画。
概要・動かし方は [README.md](README.md)、依存関係と脆弱性の基準は [docs/security-baseline.md](docs/security-baseline.md)。

## コマンド（Windows / PowerShell）

- バックエンド: `cd backend` → `uv sync` → `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
- バックエンドのテスト: `.venv\Scripts\python.exe -m pytest`
- フロント: `cd frontend` → `npm ci` → `npm run dev` / `npm test` / `npm run build`
- Docker（モックで画面確認）: リポジトリ直下で `docker compose up -d --build` → http://127.0.0.1:8080 / `docker compose down`
- uv は `%USERPROFILE%\.local\bin`。PATH に無いシェルでは `$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"`。

## 守ること

- **依存は完全固定**（`==`、`save-exact`）。追加・更新は、公開から 14 日以上の版にする。
  `backend/pyproject.toml` の `exclude-newer` と `frontend/.npmrc` の `min-release-age` が機械的に強制している。
  Critical の修正だけは例外（certifi・authlib。理由は pyproject にコメントあり）。
- **`@heygen/liveavatar-web-sdk` は範囲指定しない。** `1.0.x`（2025-10 の空パッケージ）を拾う。現行は `0.0.x`。
- API キー（Google・HeyGen）は**バックエンドだけ**。フロントへ渡すのは短命のセッショントークンのみ。`VITE_` の値は公開される。
- 認可はミドルウェアでパスを見ず、`Depends()` で行う（Starlette BadHost の教訓）。
- `adk web` は起動しない（ADK CVE-2026-79696）。本番イメージに pytest を入れない（`uv sync --no-dev`）。
- ユーザー入力や外部から受け取った YAML を、エージェント定義として読み込まない。
- TLS の検証を無効にしない。この PC は Norton が TLS を検査しており、コンテナ内では
  `docker build --secret id=extra_ca,src=<Norton のルート証明書>` で、ビルド時だけ信頼させる。

## 仕様上の落とし穴

- **Veo 3.1 は 2026-10-22 に停止。** 動画は `gemini-omni-1.1-flash`（`client.interactions.create`）。英語のプロンプトにする。
- ADK 2.x では `SequentialAgent` が非推奨。`Workflow` を使う。Workflow は前段の出力が後段へ**ユーザーメッセージ**として渡り、元の入力は渡らない。
- `google_search` は Gemini 系のモデル名でないと拒否される。`output_schema` との併用を避けるため、調査と構造化を 2 段に分けている。
- HeyGen FULL mode は、`context` を指定しないと内蔵 LLM が応答しない「制限モード」になる。この性質を利用している（`backend/app/services/heygen.py`）。
- `avatar_persona` は非推奨（`voice_agent` は事前登録が必要）。サンドボックスは固定アバター 1 体・約 1 分・クレジット消費なし。
- uv 配布の Python は、スマート アプリ コントロールにブロックされる。python.org の署名付き Python を使う。
- UI は「授業が主役」。先生（HeyGen の `<video>`）と授業の映像は同じ場所で入れ替わる。**HeyGen の `<video>` は、映像の表示中も外さず `hidden` にするだけ**
  （SDK が映像を流し込む先のため）。クイズは授業の最後に `<dialog>` で出す。進行は `frontend/src/lessonFlow.ts` が決める。
- 授業は教材 DB の単元（`unit_id`）から作る。自由入力の題材は受け付けない。RAG は `backend/app/curriculum.py`
  （SQLite＋埋め込み、失敗時は文字の重なり検索）。DB は空のときだけ同梱 JSON を投入する。教材は `<materials>` で囲んでデータ扱いにする。
- **動画にするかは単元の `media`（DB）が決める。** `video` だけ Omni を呼ぶ。`slides` は動画を作らず、スライド（`Lesson.slides`）を先生が 1 枚ずつ説明する。
  スライドの画像はモデルに URL を作らせない（`material_no` から `attach_slide_images` が DB の画像を付ける）。画像は `/api/images/{name}` で配信（ファイル名を厳格に制限）。
  進行は `lessonFlow` の `explain` フラグで、App がスライド送り（`narrateSlides`）に切り替える。生徒が話しかけたら `stopTalking` で説明を止める。
- **オリジナルの授業**（`POST /api/original-lessons`・`backend/app/scenario.py`）: 授業シナリオ（**PDF と .md だけ**。拡張子と中身が食い違えば 415。画像・.txt は受け付けない）から授業を作る。
  **PDF はサーバーで解析しない**（pypdf 等は DoS 系の脆弱性が頻発。`docs/security-baseline.md` §7）。Gemini に添付して読ませる。ファイルは保存せず、
  作り終えたらメモリ・ADK セッション（`forget=True`）から捨てる。大きさは `UploadLimitMiddleware` が受け取りの途中で打ち切る（nginx は 6MB）。
- 見た目は 2 層: 構造（並び・大きさ）は `frontend/src/styles.css`、色・影・角丸・動きは `frontend/src/theme.css`（あとに読み込み、上書きする）。配色（青 `#2f6bff` → 紫 `#8b6bff` のグラデーション、明るい背景、暗い授業の画面）は変えない。動きは `prefers-reduced-motion` で止める。ライト・ダーク両方を確認する。
- 授業の目的 `purpose`（`lesson`/`weakness`/`practice`。`lesson_rules.PURPOSES`・`QUIZ_LIMIT`）: 答案・間違えた問題を `<scenario>`/添付/`<materials>` として渡し、弱点分析 → 補強授業 / 対策テスト。氏名等は書き写さない指示と、画面の注意書きがある。個人情報を保存しない。
- オリジナルの授業の長さ（`minutes`: 5〜60 の 5 分刻み）: スライドの上限は `lesson_rules.slide_limit`（5 分に 1 枚、3〜12 枚。指定なしは 6 枚）。フロントの `scenarioFile.ts`（`MINUTES`・`slideCountFor`）と値をそろえる。
- **MCP 連携**（`POST /api/mcp/search`・`/api/mcp-lessons`・`backend/app/mcp_sources.py`）: 外部の学習サービスの教材を検索して授業にする。
  **接続先は運営者の設定ファイル（`MCP_CONNECTORS_PATH`）だけ**（画面から URL を渡す口は作らない＝SSRF）。呼ぶツールは設定した検索ツール 1 つだけ
  （モデルにツールを選ばせない）。トークンは環境変数の「名前」だけ書き、値は出さない。画面へ出すのは題名と要約だけで、本文は `MaterialShelf` が預かり、授業は「結果の ID」から作る。
  SDK（`mcp`）は完全固定。**2.2.0 未満はリダイレクトで認証ヘッダーが漏れる（CVE-2026-116685）ので使わない**。接続は `legacy` を先に試す（`auto` を先にすると失敗の確定に数秒かかった）。
  閉じるときの DELETE は送らない（`terminate_on_close=False`。待つと 5 秒かかるサーバーがある）。モックはプロセス内のデモ MCP サーバー（`mcp_demo.py`）。
- 声での質問: HeyGen 接続中はアバターのマイク、それ以外は `speechInput.ts`（Web Speech API・1 回ずつ。常時聞かない＝先生の声を拾わない）。
  スライドと先生の幅の比は `settings.ts`（localStorage）→ `LessonStage` が CSS 変数 `--screen-fr` / `--teacher-fr` で渡す。
- **間違いノート**（`frontend/src/notebook.ts`・`POST /api/notebook-lessons`）と**お気に入り**（`savedLessons.ts`・`POST /api/saved-lessons`）は、
  **ブラウザだけ**に保存する（localStorage / IndexedDB。シングルアカウント。サーバーには保存しない）。サーバーへ送り返す内容は外部のデータとして、
  大きさ・形・安全フィルター・`sanitize_lesson` を通す（`notebook.py`・`saved.py`）。補強授業は自動では始まらない（ループを学習者が止められる）。
  お気に入りの映像はブラウザが持つ `blob:`。サーバーの `video_url` と取り違えない（`api.videoSrc`、App の `localVideo`）。
- モックモードでも動画をキャッシュへ書く。Docker は読み取り専用なので、`/app/.cache` の tmpfs に `mode=1777` が必要（非 root が書けない）。
- モック映像 `backend/app/assets/mock_lesson.mp4` は、Edge の MediaRecorder で作った差し替え可能なダミー。
