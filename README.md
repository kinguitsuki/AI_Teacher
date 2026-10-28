# AI 先生

テーマを入れると、**HeyGen のリアルタイム会話アバター**が先生として授業をし、
**Google の Gemini / ADK** が授業を設計・事実確認し、**Gemini Omni** が実験や歴史の場面を映像にして見せる Web アプリ。
Google AI Challenge（締切 2026-11-30 23:59）への応募作品。

## 体験の流れ

```
生徒「炎色反応の実験を見たい」
  │
  ▼  ADK Workflow（Gemini）
  ① researcher … Google 検索で事実を調べる（グラウンディング）
  ② lesson_writer … 授業を構造化（導入・解説・クイズ・動画プロンプト）
  │
  ├──▶ アバター先生が導入を話す「どんな色になると思う？」   ← 動画の生成待ちを、授業の時間にする
  └──▶ Gemini Omni が映像を生成（英語プロンプト・ディスクキャッシュ）
          │
          ▼
  画面が映像に切り替わる（先生と入れ替わる）→ 終わると先生が戻って解説
  → 質問タイム（生徒が声や文字で質問 → ADK が回答 → アバターが話す）
  → 授業の最後にクイズ（ポップアップ）→ 先生が講評
```

### 画面の構成

画面は 2 つ。① **テーマを選ぶ画面**（アクセスコードの入力欄もここ）→ ② **授業の画面**。
授業が主役で、**先生の画面と授業の映像は、同じ場所で入れ替わる**。

| 領域 | 内容 |
|---|---|
| 授業の画面（左・大） | 先生（アバター）。映像ができると映像に切り替わり、終わると先生に戻る。先生が話す内容は字幕で出る |
| 先生との対話（右） | 「会話を開く」ボタンで出し入れする（初期は閉じていて、授業の画面が横幅いっぱい。閉じている間の新着は件数で知らせる）。導入・解説・質問と返答が会話として残り、ここから質問できる（アバター接続中は声でも可） |
| 授業ノート（左・下） | 要点と、先生が調べた出典（解説のあとに出る） |
| クイズ（ポップアップ） | 質問タイムで「クイズに進む」を押すと開く。1 問ずつ採点し、結果の振り返りのあと、先生が講評する |

進行のロジックは [frontend/src/lessonFlow.ts](frontend/src/lessonFlow.ts)（状態機械）と
[frontend/src/quizState.ts](frontend/src/quizState.ts)（採点）にまとめてあり、UI から独立してテストしている。

HeyGen は **FULL mode の「制限モード」**（context を指定しない）で使う。内蔵 LLM は勝手に応答せず、
生徒の声の文字起こし（`user.transcription`）だけが届く。それを ADK エージェントへ渡し、答えを `repeat()` で話させる。
頭脳は Google 側に置き、アバターは「顔と声」に徹する。

## 構成

```
frontend/   Vite + React + TypeScript（SPA。サーバーでは React を動かさない）
backend/    FastAPI + Google ADK 2.x + google-genai（uv で管理）
docs/       security-baseline.md … 依存関係の最低版・脆弱性調査・設計ルール
```

| 部品 | 役割 |
|---|---|
| `backend/app/agents/teacher.py` | ADK の Workflow（調査 → 授業設計）と、質問応答エージェント |
| `backend/app/services/video.py` | Gemini Omni での動画生成（`client.interactions.create`）とキャッシュ |
| `backend/app/services/heygen.py` | HeyGen のセッショントークン発行（API キーはここだけが持つ） |
| `backend/app/lessons.py` | 授業の進行管理（設計 → 動画。動画が失敗しても授業は続く） |
| `frontend/src/lessonFlow.ts` | 授業の進行の状態機械（純粋関数。テスト済み） |
| `frontend/src/hooks/useAvatar.ts` | HeyGen LiveAvatar の制御。使えないときはブラウザの音声に自動で切り替え |

## 動かす（API キーなし・モックモード）

何も設定しなくても、画面と授業の流れ全体を試せる（Gemini・Omni・HeyGen は呼ばない）。
映像は、短いモック映像（[backend/app/assets/mock_lesson.mp4](backend/app/assets/mock_lesson.mp4)）を、数秒待ってから返す。
そのため「先生 → 映像 → 先生」の入れ替わりも確認できる。声はブラウザ標準の音声合成で読み上げ、アバターの顔は出ない。

```powershell
# 1) バックエンド（初回のみ uv を PATH へ。python.org の Python 3.14.9 が必要）
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
cd backend
uv sync
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2) フロントエンド（別のターミナルで）
cd frontend
npm ci
npm run dev        # http://127.0.0.1:5173
```

> uv が配布する Python は、Windows のスマート アプリ コントロールにブロックされる。python.org の署名付き版を使うこと。
> dev サーバーは `127.0.0.1` のみに公開している。`--host` でネットワークへ公開しない。

### Docker で動かす（画面の確認だけならこちらが手軽）

API キー不要のモックモードで、バックエンドと画面をまとめて起動する。ホストに Python / Node の環境がなくても動く。

```powershell
docker compose up -d --build     # → http://127.0.0.1:8080
docker compose down              # 停止して片付ける
```

- 画面は `127.0.0.1` のみに公開する。バックエンドはポートを公開せず、nginx 経由でだけ到達できる。
- 両コンテナとも、非 root・読み取り専用ファイルシステム・全権限の剥奪・権限昇格の禁止で動く。
- ホストの環境変数（API キーなど）はコンテナへ渡らない。`docker-compose.yml` に書いたものだけが渡る。
- **TLS を検査するソフト（Norton など）がある PC では、ビルドが `UnknownIssuer` で失敗する。** 検証は無効にせず、
  そのルート証明書をビルド時だけ信頼させる（最終イメージには入らない）:

```powershell
$cert = Get-ChildItem Cert:\CurrentUser\Root | Where-Object { $_.Subject -match 'Norton Web/Mail Shield Root' } | Select-Object -First 1
$pem = "$env:TEMP\root.pem"
"-----BEGIN CERTIFICATE-----`n" + [Convert]::ToBase64String($cert.RawData, 'InsertLineBreaks') + "`n-----END CERTIFICATE-----" | Out-File $pem -Encoding ascii
$env:EXTRA_CA_PEM = $pem
docker compose up -d --build
```

## 本物を動かす

`backend/.env.example` を `backend/.env` にコピーして設定する。

| 設定 | 効果 |
|---|---|
| `GOOGLE_API_KEY` | モックが外れ、Gemini が授業を作り、Omni が映像を生成する |
| `HEYGEN_API_KEY` | アバターが使える。既定は**サンドボックス**（クレジット消費なし・固定 1 体・約 1 分で切断） |
| `HEYGEN_SANDBOX=false` + `HEYGEN_AVATAR_ID` | 本番アバター。**無料プランは月 10 クレジット（FULL mode で約 5 分）** |
| `DEMO_ACCESS_CODE` | 高コストな API にアクセスコードを要求する（公開デモでは必須に近い） |

> Veo 3.1 は 2026-10-22 に停止された。動画生成は後継の `gemini-omni-1.1-flash` を使う。
> Omni は英語が完全対応で他言語は未評価のため、動画プロンプトは必ず英語で書く設計にしている。

## テスト

```powershell
cd backend;  .venv\Scripts\python.exe -m pytest      # 44 件
cd frontend; npm test; npm run build                 # 30 件 + 型チェック + ビルド
```

## 検証済みのことと、未検証のこと

| 項目 | 状態 |
|---|---|
| 授業の流れ全体（先生 → 映像 → 先生 → 質問 → クイズ）を実ブラウザ（Edge）で。ローカルと Docker の両方、連続実行 | 検証済み（モックモード） |
| ADK の配線（Workflow・状態・構造化出力）を偽モデルで | 検証済み |
| セキュリティ設計（Host 偽装・CORS・アクセスコード・レート制限・入力検証・エラー漏洩） | テストで固定 |
| 依存関係の脆弱性（OSV で 158 件を照合、`npm audit`） | 検証済み。残る既知 1 件は `docs/security-baseline.md` 参照 |
| Docker イメージ（非 root・pytest なし・起動・Host 拒否） | 検証済み。Cloud Run へのデプロイは未実施 |
| **本物の Gemini / ADK の検索グラウンディングと出力品質** | **未検証**（API キーが必要） |
| **Omni の動画生成の呼び出し** | **未検証**（ドキュメントの仕様どおりに実装。実機で要確認） |
| **HeyGen の実セッション** | **未検証**。制限モードで本当に自動応答しないか、`user.transcription` が届くか、`attach` のタイミングを実機で要確認 |

## 次にやること

1. `GOOGLE_API_KEY` を設定し、実際の授業と動画を 1 本通す（理科 1 本・歴史 1 本）。生成にかかる時間と費用を計測する。
2. HeyGen のサンドボックスで、制限モードの挙動（自動応答しない・文字起こしが届く）を確認する。
3. デモ用の動画を事前に生成してキャッシュしておく（本番の API は従量課金・生成に時間がかかるため）。
4. 公開前に、CI で `npm audit` / OSV 照合を回し、ホスティングで CSP などのセキュリティヘッダーを付ける。
5. 応募フォームの「AI ツール」には、Gemini / Google AI Studio / ADK / Gemini Omni を選択する（HeyGen は併用扱い）。
