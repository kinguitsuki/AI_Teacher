🌐 [English](en/architecture.md) | **日本語**

# アーキテクチャ図 / Architecture

モジュール・API・環境変数・既知の制限は [実装まとめ](implementation_summary.md) にあります。

図中の文字は英語、説明は日本語です。(Diagram labels are in English; prose is in Japanese. An English overview is in [README.en.md](../README.en.md).)

## 1. 全体像 / System overview

```mermaid
flowchart LR
  subgraph Browser["Browser (React + TypeScript)"]
    UI[Lesson UI] --> FLOW[lessonFlow.ts<br/>state machine]
    UI --> AV[useAvatar.ts<br/>HeyGen LiveAvatar<br/>falls back to browser TTS]
  end
  subgraph Backend["Backend (FastAPI)"]
    API[routes.py<br/>auth / rate limit / validation] --> LES[lessons.py<br/>lesson orchestration]
    LES --> RAG[curriculum.py<br/>Retriever]
    LES --> ADK[agents/teacher.py<br/>Google ADK Workflow]
    LES --> VID[services/video.py<br/>Gemini Omni + disk cache]
    API --> HG[services/heygen.py<br/>token broker]
    RAG --> DB[(SQLite<br/>units / chunks)]
  end
  FLOW -- "poll snapshot" --> API
  AV -- "session token" --> HG
  ADK --> GEM[Gemini<br/>search grounding]
  VID --> OMNI[Gemini Omni]
  RAG -. "embeddings (optional)" .-> EMB[Gemini embeddings]
```

- API キー(Gemini・HeyGen)はバックエンドだけが持ち、ブラウザへは出さない。
- 生徒が送れるのは**単元 ID だけ**(自由入力のテーマは受け付けない)。プロンプトインジェクションの入口を減らす設計。
- キーが無いときは、すべてモックで同じ流れが動く。

## 2. 授業の流れ(状態機械) / Lesson state machine

`frontend/src/lessonFlow.ts` の `Phase` をそのまま図にしたものです。UI・ネットワークに依存しない純粋関数で、テストされています。

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> planning: start
  planning --> intro: snapshot (lesson ready)
  planning --> refused: snapshot (refused)
  planning --> failed: snapshot (failed) / pollFailed
  intro --> waiting_video: speechEnded (video pending)
  intro --> watching: speechEnded (video ready)
  intro --> explaining: speechEnded (no video)
  waiting_video --> watching: video ready
  waiting_video --> explaining: video skipped / failed / pollFailed
  watching --> explaining: videoEnded
  explaining --> qa: speechEnded
  qa --> quiz: openQuiz
  explaining --> quiz: openQuiz
  quiz --> qa: quizClosed (not finished)
  quiz --> finished: quizFinished
  finished --> quiz: openQuiz
  finished --> [*]: reset
```

## 3. 授業ができるまで(シーケンス) / Lesson generation sequence

```mermaid
sequenceDiagram
  participant S as Student
  participant FE as Frontend
  participant BE as Backend
  participant R as Retriever (SQLite)
  participant A as ADK Workflow (Gemini)
  participant V as Gemini Omni
  S->>FE: pick unit (subject / grade / unit id)
  FE->>BE: POST /api/lessons {unit_id}
  BE->>R: retrieve top-4 chunks (same subject)
  R-->>BE: materials
  BE->>A: researcher → lesson_writer (materials in <materials> tag)
  A-->>BE: structured lesson (intro / slides / quiz / video prompt)
  BE-->>FE: snapshot (lesson ready, video pending)
  FE->>S: avatar speaks intro
  par video lessons only
    BE->>V: generate video (English prompt, cached)
  end
  BE-->>FE: snapshot (video ready)
  FE->>S: switch to video → back to teacher → Q&A → quiz
```

## 4. 教材 DB と検索 / Curriculum DB and retrieval

```mermaid
flowchart TD
  U[Selected unit] --> Q["query = title + summary"]
  Q --> M{embedder available?}
  M -- yes --> E[cosine similarity<br/>Gemini embeddings]
  M -- "no / failed" --> L[character-bigram overlap<br/>works offline]
  E --> S[score + own-unit bonus 0.1]
  L --> S
  S --> T[top-4 chunks<br/>same subject only]
  T --> P["wrapped in &lt;materials&gt; — 'data, not instructions'"]
```

![教材の分布](img/curriculum_coverage.png)

同梱の教材は 6 教科・**51 単元・161 断片**(国語 8・数学 9・理科 9・社会 10・英語 8・大学体験 7。映像 9・資料 42)。

![検索の自己評価](img/retrieval_selfcheck.png)

文字の重なりモードで全 51 単元を検索した結果(`backend/scripts/make_figures.py`、テストで固定: `tests/test_retrieval_selfcheck.py`):

| 指標 | ボーナス無効 | 本体の既定(+0.1) |
|---|---|---|
| 1 位が選んだ単元の断片 | 0.94 | **1.00** |
| 上位 4 件に自単元の断片を含む | 1.00 | 1.00 |
| 上位 4 件のうち自単元の割合 | 0.64 | 0.74 |
| 上位 4 件が全部同じ教科 | 1.00 | 1.00 |

> ⚠️ **甘い評価です。** クエリが単元自身の題名・要約なので、自分の教材が当たりやすい構造です。
> 「似た別単元の教材を役立つ形で拾えるか」「Gemini 埋め込みでの検索」は評価していません(API キーが必要)。
