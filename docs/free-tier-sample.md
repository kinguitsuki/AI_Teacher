🌐 [English](en/free-tier-sample.md) | **日本語**

# 無料のモデルで、授業のサンプルを作る

本番想定のモデル（授業: `gemini-3.8-flash` / 会話: `gemini-3.5-flash-lite` / 動画: `gemini-omni-1.2-flash`）ではなく、
**無料枠のある一般公開モデル**で、授業の中身と動画プロンプトの出来を確かめる手順です。

## 1. キーとモデル（backend/.env）

```
GOOGLE_API_KEY=（Google AI Studio で取得したキー。チャットには貼らない）
LESSON_MODEL=gemini-2.5-flash
CHAT_MODEL=gemini-2.5-flash-lite
VIDEO_ENABLED=false
```

- `VIDEO_ENABLED=false`: 動画の生成（Omni。無料枠では使えない可能性が高い）を呼ばず、映像なしで授業を進める。
- どのモデルに無料枠があるかは、AI Studio の「Rate limits」で確認する（時期で変わる）。無ければ別の Flash 系に変える。
- 無料枠に送った内容は、Google のモデル改善に使われることがある。答案や氏名などの個人情報を入れない。
- 無料枠は回数が少ない。授業 1 つで、調査・設計の 2 回と、検索（google_search）が動く。429 が出たら少し待つ。

## 2. 授業を 1 つ作って、点検する（動画は作らない）

```powershell
cd backend
.venv\Scripts\python.exe -m scripts.sample_lesson                        # 単元の一覧
.venv\Scripts\python.exe -m scripts.sample_lesson sci-photosynthesis     # 動画の授業（動画プロンプトの文面を表示）
.venv\Scripts\python.exe -m scripts.sample_lesson math-pythagoras --out sample.json   # スライドの授業
```

表示されるもの: 導入・解説・要点・スライド・クイズ・**動画プロンプト（Omni へ送る文）**・**点検の結果**。

点検（`review_lesson`）が見ること:
- 読み上げに向かない記号（`**`、URL、式の記号）がないか。一文が長すぎないか。
- 導入が、生徒への問いかけで終わっているか。要点が 3 項目か。
- クイズの正解の位置が、すべて同じでないか。解説があるか。
- 動画: プロンプトが 30〜110 語で、英語だけか。スライド: 3 枚以上で、説明が箇条書きの丸読みでないか。

## 3. 画面で確かめる

`.env` を保存してバックエンドを再起動し、`http://localhost:5173` で単元を選ぶ。
動画の単元も、映像なしで「導入 → 解説 → 質問 → クイズ」まで進む。

## 4. 本番のモデルに戻す

`LESSON_MODEL` / `CHAT_MODEL` / `VIDEO_ENABLED` の行を消す（または既定値にする）。
動画（Omni）は有料なので、`MAX_VIDEOS_PER_DAY` の上限も確認する。

---

## 別の方法: Qwen など、Hugging Face のモデルで試す

Gemini の無料枠を使わず、オープンなモデル（Qwen など）で授業を作って、プロンプトの出来を見る方法。
本番の授業づくり（ADK + Gemini）は変えず、授業設計担当のプロンプトだけを、OpenAI 互換の API へ渡す。

```
# backend/.env
LLM_API_KEY=hf_...                              # Hugging Face の「Inference Providers」を使えるトークン
LLM_MODEL=Qwen/Qwen3-30B-A3B-Instruct-2507      # 使えるか、モデルページの「Inference Providers」で確認する
# LLM_BASE_URL=https://router.huggingface.co/v1  # 既定。ローカルの Ollama なら http://localhost:11434/v1
```

```powershell
cd backend
.venv\Scripts\python.exe -m scripts.sample_lesson_oss sci-photosynthesis
```

- 調査担当（Google 検索）は使わない。代わりに、教材 DB の教材を「調査メモ」にする。そのため、検索で足される事実は入らない。
- 出力は、同じ検証（`sanitize_lesson`）と、同じ点検（`review_lesson`）にかける。JSON が崩れたときは、1 回だけ直しを頼む。
- ローカルで動かす場合（Ollama）は、`LLM_BASE_URL` を `http://localhost:11434/v1`、`LLM_MODEL` を `ollama pull` したモデル名にする。無料枠の回数制限がない。
- Hugging Face の無料枠の回数や、モデルごとの提供状況は変わる。402/429 は、無料の上限に当たった印。
