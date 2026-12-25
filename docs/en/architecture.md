🌐 **English** | [日本語](../architecture.md)

# Architecture

Modules, APIs, environment variables and known limits are in the [implementation summary](implementation_summary.md).

Diagram labels and prose are in English. (The Japanese page has the same diagrams.)

## 1. System overview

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

- API keys (Gemini, HeyGen) are held only by the backend and never sent to the browser.
- A student can send only a **unit ID** — free-text topics are not accepted. This shrinks the prompt-injection surface.
- With no keys configured, the same flow runs end to end in mock mode.

## 2. Lesson state machine

This is `Phase` in `frontend/src/lessonFlow.ts`, drawn as-is. It is a pure function with no UI or network dependency, and it is unit-tested.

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

## 3. Lesson generation sequence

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

## 4. Curriculum DB and retrieval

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

![Curriculum distribution](../img/curriculum_coverage.png)

The bundled curriculum has 6 subjects, **51 units, 161 chunks** (Japanese language 8, math 9, science 9, social studies 10, English 8, "university experience" 7; 9 video-based units and 42 slide-based).

![Retrieval self-check](../img/retrieval_selfcheck.png)

Result of searching all 51 units in character-overlap mode (`backend/scripts/make_figures.py`, pinned by `backend/tests/test_retrieval_selfcheck.py`):

| Metric | No own-unit bonus | Default (+0.1) |
|---|---|---|
| Top-1 chunk belongs to the selected unit | 0.94 | **1.00** |
| Top-4 contains at least one chunk of the selected unit | 1.00 | 1.00 |
| Share of top-4 chunks from the selected unit | 0.64 | 0.74 |
| All top-4 chunks from the same subject | 1.00 | 1.00 |

> ⚠️ **This is a lenient check.** The query is the unit's own title and summary, so its own material is easy to hit.
> Whether *other* units' chunks are retrieved usefully, and retrieval with Gemini embeddings, were not evaluated (an API key is required).
