🌐 [English](en/TODO.md) | **日本語**

# 残タスク（締切 2026-11-30）

## A. Gemini で必要な API（キーは Google AI Studio の `GOOGLE_API_KEY` 1 つ）

| # | API | 使い道 | モデル（既定） | 無料枠 |
|---|-----|--------|----------------|--------|
| 1 | `generateContent`（ADK・`google_search` 付き） | 授業の設計 | `gemini-3.8-flash`（`LESSON_MODEL`） | 回数が少ない |
| 2 | `generateContent` | 生徒との会話 | `gemini-3.5-flash-lite`（`CHAT_MODEL`） | あり |
| 3 | `generateContent` の PDF 添付 | オリジナル授業のシナリオ読み取り | 1 と同じ | あり（送信内容が学習に使われうる） |
| 4 | Embeddings（`embed_content`） | 教材 RAG の検索 | `gemini-embedding-001` | あり |
| 5 | Interactions API | 動画の授業（`media=video` だけ） | `gemini-omni-1.2-flash` | 使えない可能性が高い（課金） |

- スライド授業だけなら 5 は不要。
- `docs/accounts-setup.md` の `.env` 例（2.5 系）と `config.py` の既定（3.x 系）が食い違っている。どちらかにそろえる。

## B. 課金・アカウント（ブロッカー）

- [ ] Codex の課金手続き（未完了）
- [ ] Codex CLI の導入（下の手順）
- [ ] Google AI Studio でキー作成 → 使うモデルの無料枠を確認
- [ ] 動画（Omni）を使うか決める。使うなら Gemini API の課金を有効化
- [ ] HeyGen LiveAvatar のアカウントとキー（任意。まずはサンドボックス）

### Codex CLI の導入手順

現状: `codex` コマンドが無い（未インストール）。

1. `node -v` で Node.js を確認する。
2. `npm i -g @openai/codex`
3. ターミナルを開き直し、`codex --version` で確認する。
4. `codex` を実行し、ログイン方法を選ぶ。
   - ChatGPT ログイン: Plus/Pro など有料プランが前提。課金完了後に行う。
   - API キー: 従量課金。ChatGPT のプランは不要。
5. Windows ネイティブは実験的。動かなければ WSL2 に入れる。
6. Norton の TLS 検査で証明書エラーが出たら、`NODE_EXTRA_CA_CERTS` に Norton のルート証明書を指定する（TLS 検証は無効にしない）。

## C. 実機で未検証の項目（キーが入れば検証できる）

- [ ] Gemini + ADK の検索グラウンディングと授業の出力品質
- [ ] 埋め込み `embed_content` の呼び出しとモデル名
- [ ] PDF シナリオの読み取り（表形式の指導案、忠実さ）
- [ ] Omni の動画生成の呼び出し
- [ ] HeyGen 実セッション（制限モード、`user.transcription`、`attach` のタイミング）
- [ ] 声での質問（実マイクと音声認識）

## D. 提出に向けて

- [ ] 未コミット分の整理とコミット（`develop`）
- [ ] ローカル環境の顔画像（LivePortrait 同梱 `s10.jpg`）の出どころ・利用条件の確認
- [ ] デモ動画の撮影（`docs/local-environment.md`）
- [ ] 実キーでの通し確認（`docker-compose.real.yml`）

## E. 対象外（README に未実装と明記済み）

- 学校・機関ごとのアカウントとシナリオの共有
- 履歴を蓄積した弱点の推移の表示
- 実在の学習サービスとの MCP 接続
