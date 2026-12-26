🌐 [English](en/implementation_summary.md) | **日本語**

# 実装まとめ

コードを読む前に全体をつかむための資料です。数字と順番は、コードとテストを実際に動かして測りました（[測り方](#8-再現コマンド)）。

> **まだ確かめていないこと**: 本物の Gemini・Omni・HeyGen・Ollama は、一度も呼んでいません。ここに書いた動きは、モックと偽物で確かめた範囲です。

目次: [1 全体像](#1-全体像) ・ [2 授業の流れ](#2-授業の流れ) ・ [3 リクエストが通る層](#3-リクエストが通る層) ・ [4 上限と環境変数](#4-上限と環境変数) ・ [5 API 一覧](#5-api-一覧) ・ [6 設計判断](#6-設計判断) ・ [7 既知の制限と見つけた問題](#7-既知の制限と見つけた問題) ・ [8 再現コマンド](#8-再現コマンド)

## 1. 全体像

```mermaid
flowchart LR
  subgraph FE["ブラウザ frontend/src"]
    APP["App.tsx"] --> ULF["useLessonFlow.ts<br/>+ lessonFlow.ts 状態機械"]
    APP --> POLL["useLessonPolling.ts<br/>2 秒ごとに確認"]
    ULF --> AVA["useAvatar.ts / speech.ts<br/>先生の声と顔"]
    APP --> LS[("localStorage / IndexedDB<br/>間違いノート・成績・お気に入り")]
  end
  subgraph BE["サーバー backend/app"]
    RT["main.py + security.py<br/>routes.py"] --> STORE["lessons.py LessonStore<br/>授業の状態はメモリだけ"]
    STORE --> RET["curriculum.py Retriever"]
    STORE --> PLAN["agents/teacher.py<br/>researcher → lesson_writer"]
    STORE --> VID["services/video.py"]
    RT --> CHAT["agents/teacher.py<br/>chat_teacher"]
    RT --> TTS["services/speech.py"]
    RT --> HEY["services/heygen.py"]
    RT --> MCP["mcp_sources.py"]
  end
  subgraph DISK["ディスク"]
    DB[("SQLite 教材")]
    LIB[("library/ 台本・映像")]
    CACHE[(".cache/ 映像・音声")]
  end
  subgraph EXT["外部 API・未検証"]
    GEM["Gemini + Google 検索"]
    OMNI["Gemini Omni"]
    GTTS["Gemini 音声合成"]
    LIVE["HeyGen LiveAvatar"]
    EXTM["MCP サーバー"]
  end
  POLL --> RT
  AVA --> RT
  RET --> DB
  STORE --> LIB
  VID --> CACHE
  TTS --> CACHE
  PLAN --> GEM
  CHAT --> GEM
  VID --> OMNI
  TTS --> GTTS
  HEY --> LIVE
  AVA -. "短命のトークンで直接つなぐ" .-> LIVE
  MCP --> EXTM
```

キーが無いときは「外部 API」の部分がモックに替わり、残りは同じコードが動きます。

### 3 つの動き方

| 画面の選択 | サーバーでの決まり方 | 授業を作るもの | 映像 | 先生の声 |
|---|---|---|---|---|
| デモ（最初の状態） | `X-Runtime-Mode: demo`。**ヘッダーが無いときもこちら** | Ollama の `DEMO_LLM_MODEL`。つながらなければ `agents/mock.py` | 固定のサンプル | ブラウザの読み上げ |
| 本番 | `X-Runtime-Mode: production` で、`GOOGLE_API_KEY` がある | Gemini（ADK） | Omni | HeyGen、または Gemini の音声合成 |
| 本番の中の「ローカル」 | `env=local` で、`LOCAL_ENABLED=true` | Ollama の `LOCAL_LLM_MODEL` | なし | 事前に作った動画、またはブラウザの読み上げ |

「本番」を選んでも、`GOOGLE_API_KEY` が無ければモックが答えます。

### モジュールの役割

| サーバー側 | 役割 |
|---|---|
| `main.py` | 部品を組み立てる。モックか本物かは `build_services` だけが決める |
| `config.py` | 環境変数 63 個の定義と既定値 |
| `security.py` / `budget.py` / `guard.py` | レート制限・アクセスコード / 1 日の予算 / 入力の整形と危険な語句の簡易検査 |
| `routes.py` / `schemas.py` | API の入口 / 入出力の形 |
| `lessons.py` | 授業 1 件の進行（台本 → 映像）。ロック・予算・保管庫の使い分け |
| `lesson_rules.py` | モデルの出力の最終検査。枚数や問題数の上限、正解の位置の確認 |
| `curriculum.py` | 教材 DB（SQLite）と検索 |
| `scenario.py` / `mcp_sources.py` / `notebook.py` / `saved.py` | 外から来る材料の受け取り（資料ファイル / MCP / 間違いノート / お気に入り） |
| `agents/` | `teacher.py`（ADK）、`openai_compat.py`（Ollama）、`mock.py`、指示文の `prompts.py`、実行の `runtime.py` |
| `services/` | 映像・声・HeyGen・口の同期動画・保管庫 |
| `admin.py` | 管理画面からの事前生成 |

| 画面側 | 役割 |
|---|---|
| `lessonFlow.ts` | 授業の段階を決める純粋関数 `step()` |
| `lessonSession.ts` | 授業 1 回分の印。退出後に届いた返答を捨て、質問中は進行を止める（`hold`） |
| `hooks/useLessonFlow.ts` | `step()` の指示どおりに先生に話させ、終わったら次の出来事を送る |
| `hooks/useLessonPolling.ts` | 授業の状況を 2 秒ごとに取りに行く。5 回続けて失敗したらあきらめる |
| `hooks/useAvatar.ts` / `speech.ts` | HeyGen、サーバーの音声、ブラウザの読み上げの切り替え |
| `notebook.ts` / `testHistory.ts` / `savedLessons.ts` | ブラウザだけに残すデータ |

## 2. 授業の流れ

### 画面側の段階

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> planning: start（begin）
  planning --> intro: snapshot 台本あり
  planning --> refused: snapshot 扱えない話題
  planning --> failed: snapshot 失敗 / pollFailed
  intro --> waiting_video: 導入を話し終えた・映像はまだ
  intro --> watching: 導入を話し終えた・映像あり
  intro --> explaining: 導入を話し終えた・映像なし
  waiting_video --> watching: snapshot 映像あり
  waiting_video --> explaining: snapshot 映像なし / pollFailed
  watching --> explaining: videoEnded
  explaining --> qa: 解説を話し終えた
  explaining --> quiz: openQuiz
  qa --> quiz: openQuiz
  quiz --> qa: quizClosed まだ解いていない
  quiz --> finished: quizFinished
  finished --> quiz: openQuiz
  quiz --> finished: quizClosed 一度解いたあと
```

どの段階からでも、`reset` で `idle` へ、`start` で `planning` へ移ります。導入や映像待ちの途中でサーバーが「失敗」を返すと、`failed` になります。

![段階と出来事の表](img/impl_flow_table.png)

この表は `step()` を総当たりで動かして作りました。灰色が多いのは、遅れて届いた出来事や二重の出来事を無視する設計だからです。

話し終わりの合図には「どの発話が終わったか」が付きます。「映像ができました」の途中で映像をとばしたとき、その話し終わりを解説の終わりと取り違えないためです。

### サーバー側の状況

`lessons.py` の `_run` が裏で進め、画面は `GET /api/lessons/{id}` で受け取ります。

```mermaid
stateDiagram-v2
  state "status（授業）" as S {
    [*] --> planning
    planning --> refused: 危険な語句 / モデルが不許可
    planning --> failed: LessonRejected など
    planning --> planned: 台本ができた
    planned --> ready: 映像の処理が終わった
    planned --> failed: 想定外の例外
  }
  state "video_status（映像）" as V {
    [*] --> pending
    pending --> skipped: 資料の授業 / 映像が無効 / 予算切れ
    pending --> generating: 作り始めた
    pending --> video_ready: 保管物があった
    generating --> video_ready: できた
    generating --> video_failed: 生成の失敗 / 保存の失敗
  }
```

図の `video_ready` と `video_failed` は、実際の値では `ready` と `failed` です。台本と映像が保管庫にそろっている単元は、最初から `ready` で返ります。

## 3. リクエストが通る層

![リクエストが通る層](img/impl_defense_layers.png)

順番は、2 つの違反を同時に起こし、どちらの応答が返るかで確かめました。

| 同時に起こした違反 | 返った番号 | 先に断った層 |
|---|---|---|
| 偽の Host + 大きすぎる本文 | 400 | Host 検証 |
| 大きすぎる本文 + レート上限 | 413 | 本文の大きさ |
| 壊れた JSON + レート上限 | 429 | レート制限（本文を読む前に断る） |
| レート上限 + 間違ったコード | 429 | レート制限（コードの間違いには数えない） |
| 間違ったコード + 項目の形が不正 | 401 | アクセスコード |
| 正しいコード + 項目の形が不正 | 422 | 入力の検証 |
| コードを間違え続けたあと、正しいコード | 429 | 失敗回数の上限 |

読み取れること:

- **レート制限はアクセスコードより先です。** 逆にすると、コードの総当たりが数えられません。
- **レート制限は本文を読む前です。** FastAPI は `Depends()` より先に本文を読むので、`RateLimitFirstRoute` が手前で数えます。壊れた JSON も 1 回に数えます。宣言された大きさで断る 413 は、その前に終わるので数えません。
- **安全のための応答ヘッダーは、アプリが返すすべてのエラーに付きます。** 想定外の例外の 500 も含みます。HTTP として読めないリクエストに uvicorn が返す 400 は、アプリに届かないので対象外です。
- **予算とロックの順番は、用途で違います。** 質問は「予算 → ロック」、映像は「ロック → 保管物の確認 → 予算」です。映像は、ほかの人が作り終えた分を使えるなら予算を減らさずに済みます。
- **質問の予算は、答えの作成に失敗しても戻りません。** 上限 1 で試すと、1 回目が 502、2 回目が 429 でした。

## 4. 上限と環境変数

![上限の既定値](img/impl_limits.png)

### 予算の数え方

| 予算 | 数える単位 | 効く範囲 | 使い切ると |
|---|---|---|---|
| `MAX_LESSONS_PER_DAY` | 新しく設計する授業 1 件（調査と執筆の両方を含む） | 本物のモードだけ（ローカルは数えない） | 429。管理画面では、その単元のお知らせに出る |
| `MAX_AVATAR_SESSIONS_PER_DAY` | HeyGen のトークンの発行 1 回（サンドボックスも） | HeyGen のキーがあるとき（ローカルとデモは数えない） | 429。画面はブラウザの読み上げに戻る |
| `MAX_VIDEOS_PER_DAY` | 映像 1 本（前半と後半がある授業は 2 本） | 本物のモードだけ | 映像なしで授業を続ける |
| `MAX_CHATS_PER_DAY` | 質問 1 回 | 本物のモードだけ（ローカルは数えない） | 429 |
| `MAX_SPEECH_PER_DAY` | 新しく作る文 1 つ | 本物のモードだけ | 429。画面はブラウザの読み上げに戻る |

授業の枠は、受け付けたときに押さえます。保管済みの台本を使う授業は数えず、同じ単元の同時作成で相乗りできた分は戻します。設計に失敗した分は、API を呼んでいるので戻しません。

日付が変わる時刻は、サーバーの時計の時間帯で決まります（`date.today()`）。世界標準時のサーバーなら、日本時間の午前 9 時に 0 へ戻ります。

### レート制限とポーリングの関係

画面は 2 秒ごとに状況を聞くので、1 人で 1 分に 60 ÷ 2 = 約 30 回です。既定値は、同じ接続元に 2 人いても足りるように決めました。

> `RATE_LIMIT_PER_MINUTE` = (60 ÷ 2) × 2 人 + 余裕 30 = **90**

余裕の 30 は、画面の読み込み・質問・音声など、確認のほかのリクエストの分です。

![レート制限とポーリング](img/impl_rate_limit_polling.png)

- 以前の既定値 30 では、同じ接続元に見える 2 人が同時に待つと、約 39 秒で画面があきらめました。90 では続きます。
- 90 でも、2 人が待ち始めたときにほかのリクエストが 40 件以上重なっていると、約 1 分であきらめます。5 人が同時に待つと、約 45 秒であきらめます。
- アクセスコードの間違いは別の枠（`ACCESS_CODE_FAILURES_PER_MINUTE`、1 分に 10 回）で数えるので、総当たりへの守りは変わりません。
- 一方、1 つの接続元が 1 分に作れる授業の数も、30 から 90 に増えました。費用の歯止めは、1 日の予算（`MAX_LESSONS_PER_DAY`、既定 50）が受け持ちます。
- nginx の背後で `TRUSTED_PROXIES` が空のとき、全員が同じ接続元に見えます。`docker-compose.yml` の既定がこの状態です。
- 目安は **30 × 同時に待つ人数 + 余裕 30**です。`docker-compose.real.yml` は 600 にしています。

これは計算の結果です。授業が先にできあがれば起きません。本物の授業づくりに何秒かかるかは、まだ測っていません。

### 環境変数の一覧

「理由」は、コードのコメントに書かれているものだけを載せました。「—」は、コードに理由の記載がないものです。

**費用と安全**

| 変数 | 既定値 | 理由 | 変えるとどうなるか |
|---|---|---|---|
| `GOOGLE_API_KEY` | なし | 無ければモック | 入れると本物のモードになり、課金が始まる |
| `MOCK_MODE` | なし（キーの有無で決まる） | — | `true` はキーがあってもモック。`false` はキーが無いと起動しない |
| `DEMO_ACCESS_CODE` | なし | — | 入れると高コストな API にコードが要る |
| `ALLOW_OPEN_ACCESS` | `false` | コードなしの公開を防ぐ | `true` で、コードなしでも本物のモードを公開できる |
| `ACCESS_CODE_FAILURES_PER_MINUTE` | 10 | 総当たり対策 | 増やすと推測されやすく、減らすと正しい利用者も締め出されやすい |
| `ADMIN_TOKEN` | なし | — | 入れると管理画面が使える（本物のモードで保管庫があるとき） |
| `RATE_LIMIT_PER_MINUTE` | 90 | 2 人分の確認 60 + 余裕 30 | 減らすと準備中に画面があきらめやすく、増やすと 1 分に作れる授業の数も増える |
| `TRUSTED_PROXIES` | 空 | 転送ヘッダーは誰でも偽れる | 書いた相手の `X-Forwarded-For` だけを信じ、利用者を見分けられる |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Host の偽装対策 | localhost 以外を足すと、本物のモードではコードが必須になる |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | — | 画面と API を別ドメインに置くときに足す |
| `ENABLE_DOCS` | `false` | — | `true` で `/docs` と `/openapi.json` を公開する |
| `MAX_LESSONS_PER_DAY` | 50 | 従量課金の歯止め | 増やすと費用の上限も上がる。0 なら新しい授業を作らない |
| `MAX_AVATAR_SESSIONS_PER_DAY` | 20 | 最長で 20 × 5 分 = 100 分 | 同上。0 なら HeyGen へ接続しない |
| `MAX_VIDEOS_PER_DAY` | 20 | 従量課金の歯止め | 増やすと費用の上限も上がる |
| `MAX_CHATS_PER_DAY` | 1000 | 同上 | 同上 |
| `MAX_SPEECH_PER_DAY` | 2000 | 同上 | 同上 |

**授業・映像・声（Google）**

| 変数 | 既定値 | 理由 | 変えるとどうなるか |
|---|---|---|---|
| `LESSON_MODEL` | `gemini-3.8-flash` | 品質重視 | 台本の質・費用・時間が変わる |
| `CHAT_MODEL` | `gemini-3.5-flash-lite` | 速さと安さ重視 | 答えの質と速さが変わる |
| `AGENT_TIMEOUT_SECONDS` | 120 | — | 延ばすなら、画面側の質問の待ち時間（130 秒）も合わせる |
| `VIDEO_ENABLED` | `true` | — | `false` で映像を作らず、映像なしで進む |
| `VIDEO_MODEL` | `gemini-omni-1.2-flash` | Veo 3.1 の後継 | 映像のキャッシュの名前も変わり、作り直しになる |
| `VIDEO_RESOLUTION` | `720p` | — | 同上 |
| `VIDEO_DURATION_SECONDS` | なし（API の既定） | 料金は秒数に比例 | 3〜15。変えると作り直しになる |
| `VIDEO_TIMEOUT_SECONDS` | 300 | — | 短いと、映像なしの授業が増える |
| `VIDEO_REFERENCE_IMAGE_PATH` | `demo-assets/teacher-reference.png` | — | 管理画面で作る「先生の映像」だけに使う |
| `VIDEO_CACHE_DIR` | `.cache/videos` | — | 消すと、次から作り直す（課金） |
| `TTS_ENABLED` | `true` | — | `false` でブラウザの読み上げになる |
| `TTS_MODEL` | `gemini-3.8-flash-tts` | — | 音声のキャッシュの名前も変わる |
| `TTS_VOICE` | `Charon` | 落ち着いた男性の声 | 同上 |
| `TTS_TIMEOUT_SECONDS` | 60 | — | 延ばすなら、画面側の待ち時間（65 秒）も合わせる |
| `TTS_CACHE_DIR` | `.cache/speech` | — | 消すと、次から作り直す（課金） |

**教材・記憶・保管**

| 変数 | 既定値 | 理由 | 変えるとどうなるか |
|---|---|---|---|
| `CURRICULUM_DB_PATH` | `.cache/curriculum.sqlite3` | — | 場所が変わる |
| `CURRICULUM_SEED_PATH` | なし（同梱の教材） | — | 自前の教材を入れる。DB が空のときだけ使われる |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | — | 次の検索で、埋め込みを教科ごとに作り直す |
| `RETRIEVAL_TOP_K` | 4 | — | 増やすと材料が増え、入力も長くなる |
| `MAX_CHAT_TURNS` | 10 | — | Gemini との会話だけに効く。Ollama は 4 往復で固定 |
| `MAX_STORED_LESSONS` | 200 | — | あふれると古い授業から消え、開いていた画面は 404 になる |
| `MAX_RESTORED_LESSONS` | 200 | お気に入りの登録で、受講中の授業を追い出さない | 同上（お気に入りの枠） |
| `LIBRARY_DIR` | `library` | 一度作ったら使いまわす | 空にすると、保管庫と管理画面が使えない |
| `ORIGINAL_LESSON_LIBRARY` | `false` | 授業の内容がディスクに残るため | `true` で、同じ資料の授業を使いまわす |
| `MCP_CONNECTORS_PATH` | なし | 接続先は運営者だけが決める | 本物のモードで外部の学習サービスを使える |
| `MOCK_VIDEO_DELAY_SECONDS` | 3.0 | 準備中の時間を再現する | モックの映像の待ち時間が変わる |

**HeyGen**

| 変数 | 既定値 | 理由 | 変えるとどうなるか |
|---|---|---|---|
| `HEYGEN_API_KEY` | なし | — | 無ければブラウザの読み上げ |
| `HEYGEN_SANDBOX` | `true` | クレジットを使わない | `false` で本番のアバター。クレジットを使う |
| `HEYGEN_AVATAR_ID` | なし | — | サンドボックスでは無視され、固定の 1 体になる |
| `HEYGEN_VOICE_ID` | なし | — | 声を指定する |
| `HEYGEN_VOICE_AGENT_ID` | なし | `avatar_persona` は非推奨 | 入れると、こちらが優先される |
| `HEYGEN_MAX_SESSION_SECONDS` | 300 | — | 1 回の接続の長さの上限 |
| `HEYGEN_API_BASE` | `https://api.liveavatar.com` | — | 接続先が変わる |

**ローカルの AI とデモの見た目**

| 変数 | 既定値 | 理由 | 変えるとどうなるか |
|---|---|---|---|
| `LOCAL_ENABLED` | `true` | — | `false` で「ローカル」が選べなくなる |
| `LOCAL_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | — | デモとローカルの両方の接続先が変わる |
| `LOCAL_LLM_MODEL` | `qwen3.5-9b-ja` | Ollama の既定の文脈の長さでは足りない | 使うモデルが変わる |
| `LOCAL_LLM_API_KEY` | なし | — | 認証が要る接続先で使う |
| `LOCAL_LLM_TIMEOUT_SECONDS` | 300 | — | 延ばすなら、画面側の待ち時間（310 秒）も合わせる |
| `LOCAL_LESSON_CACHE_DIR` | `.cache/local-lessons` | 事前に作った動画と台詞を合わせる | 空にすると、毎回ちがう授業になる |
| `DEMO_LLM_ENABLED` | `true` | — | `false` で、デモは必ずサンプルの授業になる |
| `DEMO_LLM_MODEL` | `qwen3.5-4b-ja` | — | デモのモデルが変わる |
| `TEACHER_PHOTO_PATH` | `demo-assets/teacher.jpg` | — | デモの先生の写真。無ければイラスト |
| `TEACHER_VIDEO_PATH` | `demo-assets/omni-ref-test.mp4` | — | あいさつの動画。無ければ 404 |
| `LIPSYNC_FACE_PATH` | なし | — | ローカルの先生の顔 |
| `LIPSYNC_URL` | なし | 動画は事前に作る | `prerender_clips.py` の接続先 |
| `LIPSYNC_VOICE` | `Microsoft Haruka Desktop` | — | 口の同期動画の声 |
| `CLIP_DIR` | `.cache/clips` | — | 口の同期動画の置き場所 |

## 5. API 一覧

すべて `/api` から始まります。「鍵」の意味: **コード** = レート制限 + アクセスコード / **回数** = レート制限だけ / **管理** = 管理トークン（レート制限も含む）。

| API | 鍵 | 入力 | 出力 |
|---|---|---|---|
| `GET /health` | なし | — | `status`、`mock` |
| `GET /environments` | 回数 | — | 選べる環境と、使えない理由 |
| `GET /curriculum` | 回数 | — | 教科ごとの単元 |
| `GET /images/{name}` | 回数 | `.svg` の名前 | 教材の画像 |
| `POST /lessons` | コード | `unit_id`、`purpose`（lesson / unit_test）、`env` | 202 と `LessonView` |
| `POST /original-lessons` | コード | ファイル（PDF・.md・.xlsx、5MB まで）、`media`、`minutes`、`purpose`、`env`、`focus` | 同上 |
| `POST /notebook-lessons` | コード | 間違えた問題 1〜5 問、`media`、`env` | 同上 |
| `POST /mcp-lessons` | コード | 検索結果の `item_id`、`media`、`purpose`、`env` | 同上 |
| `POST /saved-lessons` | 回数 | 保存してあった授業の内容 | 201 と `LessonView`（モデルは呼ばない） |
| `GET /lessons/{id}` | 回数 | 授業の ID | `LessonView`（画面が 2 秒ごとに呼ぶ） |
| `GET /lessons/{id}/video`、`/video2` | 回数 | 同上 | MP4（前半・後半） |
| `GET /lessons/{id}/teacher-video` | 回数 | 同上 | 先生のあいさつの MP4 |
| `POST /lessons/{id}/chat` | コード | `message`（500 字まで）、`mode`（think / direct） | `reply` |
| `POST /speech` | コード | `text`（400 字まで） | WAV。モックでは 404 |
| `POST /avatar/session` | コード | `env` | HeyGen の短命のトークン、または `mock: true` |
| `GET /avatar/video`、`/avatar/portrait` | 回数 | — | 運営者が置いた先生の動画・写真 |
| `GET /clips/{key}` | 回数 | 64 桁のハッシュ | 口の同期動画 |
| `GET /mcp/connectors` | 回数 | — | 連携先の名前（URL は返さない） |
| `POST /mcp/search` | コード | `connector_id`、`query`（60 字まで） | 題名と要約（本文は返さない） |
| `GET /library/videos`、`/library/videos/{id}/{1 または 2}` | 回数 | — | 保管庫の映像の一覧・MP4 |
| `GET /admin/units` | 管理 | — | 単元ごとのでき具合 |
| `POST /admin/units/{id}/generate` | 管理 | `targets`、`force`、`minutes` | 202。同じ単元を作成中なら 409 |
| `DELETE /admin/units/{id}/{kind}` | 管理 | lesson / video / teacher_video / speech | 204 |
| `GET /admin/units/{id}/lesson`、`/video`、`/teacher-video` | 管理 | — | 台本・MP4 |

`LessonView` の主な項目は、`status`、`video_status`、`lesson`（導入・解説・スライド・クイズ）、`video_url`、`references`（使った教材）、`sources`（検索の出典）、`message` です。

## 6. 設計判断

| 判断 | 理由 | 引き換えに失うもの |
|---|---|---|
| 生徒が送るのは単元の ID だけ | 自由な文章からの指示の混入を減らす | 好きなテーマでは授業を作れない（資料・MCP・間違いノートは別の入口） |
| 調査と執筆を別のエージェントに分ける | 検索ツールと決まった形の出力を同居させると、ツールが無効になる | モデルを 2 回呼ぶ |
| 映像を待つ間に導入を話す | 待ち時間を授業の時間にする | 段階が増え、遅れて届く出来事の扱いが要る |
| 段階の決定を純粋関数にする | 画面なしでテストできる | 話す・通信する処理は `useLessonFlow.ts` に別に要る |
| 認可をルートの `Depends()` に置く | パスの読み違いによる素通りを防ぐ（CVE-2026-48710 の教訓） | ルートごとに付け忘れないよう注意が要る |
| 画像の URL をモデルに書かせない | 作り話の URL を出さない | 教材にある画像しか使えない |
| 間違いノートをブラウザだけに置く | 個人の記録をサーバーに持たない | 端末を変えると引き継げない |
| 一度作った台本と映像は消すまで使う | 費用と待ち時間を減らす | 内容の誤りも残る。管理画面で消す必要がある |
| 会話の履歴を直近 10 往復に絞る | メモリと入力の長さを抑える | それより前の話は忘れる |

## 7. 既知の制限と見つけた問題

### 仕組みからくる制限

| 制限 | 起きること |
|---|---|
| 授業の状態・会話・レート制限・予算・ロックが、プロセスのメモリだけにある | 再起動すると授業は消え、予算は 0 に戻る |
| **サーバーを 2 つ以上に増やせない** | 作成と確認が別のサーバーに届くと 404 になる。予算もサーバーの数だけ増える。共有の保存先が要る |
| 1 日の予算は回数だけを数える | 金額やトークン数の上限にはならない。1 人が全員分を使い切ることもできる。課金元でも上限を設定する |
| 危険な語句の検査は、決まった語句との一致だけ | 言い換えは通る。本当の判断はモデルの `allowed` に任せている |
| アカウントが無い | 学校ごとの管理や、端末をまたいだ記録はできない |

### この資料を作る途中で見つけた問題（B1〜B7 はすべて修正済み）

| 番号 | 内容 | 確かめ方 | 対応 |
|---|---|---|---|
| B1 | **修正済み。** 映像の**保存**に失敗すると（ディスクの空き不足など）、台本ができていても授業全体が失敗になっていた | 保存で `OSError` を起こすテスト。修正前は `status=failed`、修正後は `status=ready`・`video_status=failed` | `_build_video` で `OSError` も「映像の失敗」として扱い、映像なしで続ける。詳細はサーバーのログに残す |
| B2 | **修正済み。** レート制限の既定値 30 がポーリングの回数とほぼ同じで、同じ接続元に 2 人いると、準備が長いときに画面があきらめていた | 4 章の計算と、2 人分の確認を 5 分続けるテスト | 既定値を 90 に上げた（根拠は 4 章）。3 人以上が同じ接続元に見える環境では、さらに上げる |
| B3 | **修正済み。** 壊れた JSON は、レート制限の前に 422 で終わるので、回数に数えられなかった | 上限 2 で壊れた本文を 3 回送るテスト。修正前は 3 回とも 422、修正後は 3 回目が 429 | `RateLimitFirstRoute` で、本文を読む前に数える。壊れた multipart と、管理画面の API も同じ。1 つのリクエストは 1 回だけ数える |
| B4 | **修正済み。** Host の拒否（400）、許可していない Origin の事前確認（400）、宣言された大きさでの拒否（413）、想定外の例外（500）に、安全のための応答ヘッダーが付かなかった | 400・401・404・405・413・422・429・500 の応答のヘッダーを見るテスト | `SecurityHeadersMiddleware` をいちばん外側に置いた。500 はさらに外側で作られるので、専用のハンドラーで付ける |
| B5 | **修正済み。** モックでも映像の予算が減り、1 日に 20 本を超えると、デモでも映像が出なくなった | 上限 2 で 4 つの授業を作る。修正前は 3 つ目から `skipped`、修正後は 4 つとも `ready` | モックでは数えない。本物のモードの上限は変わらない |
| B6 | **修正済み。** 台本の**保存**に失敗すると、台本ができていても授業全体が失敗になっていた（B1 の台本版） | 保存で `OSError` を起こすテスト。修正前は `status=failed`、修正後は `status=ready` | `_plan` で `OSError` をログに残し、できた台本で続ける。保管されないので、次の人の分は作り直しになる |
| B7 | **修正済み。** 授業の設計（Gemini）と HeyGen の接続に、1 日の予算が無かった | 上限を小さくして 429 になるテスト（`test_cost_limits.py`） | 予算を 2 つ足した（4 章） |

### 確かめていないこと

- 本物の Gemini・Omni・Gemini 音声合成・HeyGen・Ollama・実在の MCP サーバーとの通信、その品質・時間・費用。
- この資料の作成では、ブラウザの画面と Docker は動かしていません。

## 8. 再現コマンド

### テスト

![テストの内訳](img/impl_tests.png)

```powershell
cd backend;  .venv\Scripts\python.exe -m pytest -q    # 276 件
cd frontend; npm test                                 # 127 件
```

### 図と数字

```powershell
cd backend
.venv\Scripts\python.exe scripts\measure_implementation.py   # 測る → docs/img/implementation_facts.json
py scripts\make_implementation_figures.py                    # 描く → docs/img/impl_*.png
```

- 1 行目は、サーバーと画面の両方の依存と、PATH にある Node 24 が必要です。テストも走らせます。外部の API は呼びません。
- 2 行目は、matplotlib が入った Python で動かします（サーバーの依存には入っていません）。
- 段階の表だけを見るなら、`frontend` で `node scripts/dump-flow.mjs` を実行します。

関連: [アーキテクチャ図](architecture.md) ・ [セキュリティの基準](security-baseline.md) ・ [未実装・未検証の一覧](remaining-work.md) ・ [本番の準備](production-preparation.md)
