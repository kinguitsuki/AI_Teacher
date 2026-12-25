🌐 [English](en/accounts-setup.md) | **日本語**

# 登録するもの・設定するもの

何も登録しなくても、**モックモード**で画面と授業の流れ全体を試せます。
本物の AI で動かすときに、下の順で登録します（上ほど優先）。

| # | 登録先 | 必要度 | 何が動くか | 費用 |
|---|--------|--------|------------|------|
| 1 | Google AI Studio | **必須**（本物で動かすなら） | 授業の設計・先生との会話・教材検索 | 無料枠あり（要確認） |
| 2 | HeyGen LiveAvatar | 任意 | アバターの先生（声・口の動き） | 無料プランあり |
| 3 | MCP の連携先 | 任意 | 外部の学習サービスの教材から授業 | 連携先しだい |

---

## 1. Google AI Studio（Gemini の API キー）

1. https://aistudio.google.com にログインする。
2. **API キーの管理ページ: https://aistudio.google.com/api-keys** で、キーを作成・コピー・削除する（漏れたら、ここで削除して作り直す）。
3. `backend/.env.example` を `backend/.env` にコピーし、次を書く。

```
GOOGLE_API_KEY=（コピーしたキー）
# LESSON_MODEL と CHAT_MODEL は、書かなければ backend/app/config.py の既定（gemini-3.8-flash と gemini-3.5-flash-lite）を使う。
# 書くときは、AI Studio で使えるモデル名を確認してから書く。
```

- `GOOGLE_API_KEY` を入れると、モックが外れて本物のモードになる。
- モデル名は環境変数で変えられる（コードの変更は不要）。既定は `gemini-3.8-flash`（授業）と `gemini-3.5-flash-lite`（会話）。
- **無料枠の確認**: AI Studio の「Rate limits」で、使うモデルの無料枠（1 分・1 日あたりの回数）を確認する。
  使うモデルが有料専用、または廃止済みなら、使えるモデル名に `LESSON_MODEL` を変える。
- 無料枠は回数が少ない。授業 1 つに複数回呼ぶので、429 エラーが出たら少し待つ。

### 無料枠で使うときの注意

- **動画（`gemini-omni-1.2-flash`）は、無料枠では使えない可能性が高い。** まずは単元の種類が「資料で学ぶ」のものを試す。
- 無料枠に送った内容は、Google のモデル改善に使われることがある。
  **オリジナルの授業・弱点分析で、答案や指導案（氏名などの個人情報を含むもの）を添付しない。**
- キーは**バックエンドだけ**に置く（`backend/.env`）。`VITE_` で始まる値はフロントに公開されるので、キーを入れない。
- `.env` は `.gitignore` 済み。コミットしない。

---

## 2. HeyGen LiveAvatar（アバターの先生）【任意】

未設定でも、先生はブラウザの音声で話す（アバターの映像だけが出ない）。

1. https://app.liveavatar.com でアカウントを作り、API キーを発行する。
   - **プランと料金の管理ページ: https://platform.heygen.com/pricing**（クレジットの残りやプランの変更はここで確認する）。
2. `backend/.env` に書く。

```
HEYGEN_API_KEY=（発行したキー）
```

- 既定は**サンドボックス**（`HEYGEN_SANDBOX=true`）: クレジットを消費せず、アバターは固定 1 体、セッションは約 1 分で切れる。まずはこのまま試す。
- 本番アバターを使うときだけ、次を足す。無料プランは月 10 クレジット（FULL mode で約 5 分）。

```
HEYGEN_SANDBOX=false
HEYGEN_AVATAR_ID=（使うアバターの ID）
HEYGEN_VOICE_ID=（任意）
```

- 事前登録した voice_agent を使う場合は `HEYGEN_VOICE_AGENT_ID`（`avatar_persona` は非推奨）。

---

## 3. MCP の連携先【任意】

外部の学習サービスの教材を検索して授業にする機能。**連携先は運営者（あなた）が設定ファイルで決める**（画面から URL は渡せない）。

1. `backend/mcp-connectors.example.json` を `backend/mcp-connectors.json` にコピーし、接続先を書く。
2. `backend/.env` に書く。

```
MCP_CONNECTORS_PATH=mcp-connectors.json
EXAMPLE_MCP_TOKEN=（連携先のトークン）
```

- トークンの環境変数名は、定義ファイルの `auth_env` と同じにする。定義ファイルにトークンの値は書かない。
- 未指定のとき、モックならデモの連携先が使われ、本物のモードでは連携なしになる。

---

## 4. 動かす（Windows / PowerShell）

```powershell
# バックエンド
cd backend
uv sync
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# フロント（別のターミナル）
cd frontend
npm ci
npm run dev
```

- uv が PATH に無いとき: `$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"`
- 画面の下の「デモ用アクセスコード」は、`DEMO_ACCESS_CODE` を設定したときだけ必要。手元で試すだけなら空のままでよい。

## 5. 動作確認

1. `GOOGLE_API_KEY` を入れずに起動して、モックで授業が最後まで進むことを確認する。
2. `GOOGLE_API_KEY` を入れて再起動し、「資料で学ぶ」の単元で授業を始める。
3. 429 エラーが出たら、無料枠の上限。時間をおくか、モデルを Flash 系に変える。

## まとめ: 最小の `.env`

```
GOOGLE_API_KEY=（AI Studio のキー）
# LESSON_MODEL と CHAT_MODEL は、書かなければ backend/app/config.py の既定（gemini-3.8-flash と gemini-3.5-flash-lite）を使う。
# 書くときは、AI Studio で使えるモデル名を確認してから書く。
```
