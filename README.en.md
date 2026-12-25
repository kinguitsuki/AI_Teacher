# AI Teacher — an AI tutor that teaches, shows, and asks (English overview)

> Japanese is the primary documentation: [README.md](README.md). This page is an English summary for readers who do not read Japanese.

A web app where a student picks a **subject → grade → unit**, and a talking avatar teacher gives a lesson.
Google **ADK / Gemini** designs the lesson and checks facts with search grounding; **Gemini Omni** generates a short video for science and
history units; **HeyGen LiveAvatar** is the face and voice. Built for the Google AI Challenge.

## Design points

| Point | What it does |
|---|---|
| **Units, not free text** | The student sends only a *unit ID*; the lesson is built from a curated curriculum DB (SQLite). Fewer prompt-injection entry points. |
| **RAG over a curriculum DB** | Top-4 material chunks from the same subject are retrieved and passed to the lesson writer inside a `<materials>` tag marked "data, not instructions". Gemini embeddings when a key is set; character-bigram overlap otherwise (works offline). |
| **A tutor that does not take away thinking** | `think` mode (default) answers a request for the answer with a hint and a question — but gives the correct answer immediately if the student asks again or says "I don't know". `direct` mode answers first. Motivated by [Bastani et al., PNAS 2025](docs/learning-science.md). |
| **Unit tests, mistake notebook, review loop** | Self-study mode (8 questions, no video cost) → wrong answers go to a notebook → remedial lesson → retest. Motivated by the testing effect and spaced practice. |
| **"University experience" subject** | Seven units where high-school students read the key paper (Transformer, DNA double helix, prospect theory, testing effect, Shannon, Nash, paper-reading intro) — with a "limits and critical reading" step. Sources and verification status: [docs/university-papers.md](docs/university-papers.md). |
| **Runs without API keys** | Every flow works in mock mode (mock video, browser speech). A local Ollama model (Qwen 4B) can write lessons for the demo. |
| **Security baseline** | Host/CORS checks, access code, rate limits, input validation, pinned dependencies with hashes, non-root read-only containers. See [docs/security-baseline.md](docs/security-baseline.md). |

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser (React + TypeScript)"]
    UI[Lesson UI] --> FLOW[lessonFlow.ts<br/>state machine]
    UI --> AV[HeyGen LiveAvatar<br/>falls back to browser TTS]
  end
  subgraph Backend["Backend (FastAPI)"]
    API[routes: auth, rate limit, validation] --> LES[lesson orchestration]
    LES --> RAG[Retriever] --> DB[(SQLite: units, chunks)]
    LES --> ADK[Google ADK workflow<br/>researcher → lesson_writer]
    LES --> VID[Gemini Omni video + cache]
    API --> HG[HeyGen token broker]
  end
  FLOW -- poll --> API
  ADK --> GEM[Gemini + search grounding]
```

More diagrams (state machine of a lesson, generation sequence, retrieval): [docs/architecture.md](docs/architecture.md).

## Data and retrieval check

The bundled curriculum has **6 subjects, 51 units, 161 chunks** (42 slide-based units, 9 video-based).

![curriculum](docs/img/curriculum_coverage.png)
![retrieval](docs/img/retrieval_selfcheck.png)

Self-check of the offline (character-bigram) retriever over all 51 units, using each unit's title + summary as the query
(`backend/scripts/make_figures.py`, pinned by `backend/tests/test_retrieval_selfcheck.py`):

| Metric | no own-unit bonus | default (+0.1) |
|---|---|---|
| Top-1 chunk belongs to the selected unit | 0.94 | **1.00** |
| Top-4 contains ≥1 chunk of the selected unit | 1.00 | 1.00 |
| Share of top-4 from the selected unit | 0.64 | 0.74 |
| All top-4 from the same subject | 1.00 | 1.00 |

**Caveat:** this is a lenient check (the query contains the unit's own words). Retrieval with Gemini embeddings and usefulness of *other* units' chunks were not evaluated (needs an API key).

## Run it (no keys needed)

```powershell
cd backend; uv sync; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend; npm ci; npm run dev      # http://127.0.0.1:5173
```

Docker demo with a local model: `docker compose up -d --build` → http://127.0.0.1:8080 (details in the Japanese README).

## Verification status — stated plainly

| Item | Status |
|---|---|
| Whole lesson flow in a real browser (mock mode), local and Docker | Verified |
| ADK wiring with a fake model; security behaviours | Covered by tests (180 backend + 80 frontend tests per the project; **not re-run on the machine used for this documentation pass** — only the retrieval self-check tests were) |
| **Real Gemini / ADK grounding and output quality** | **Not verified** (needs an API key) |
| **Gemini embeddings retrieval, Gemini PDF-scenario reading, Omni video generation, HeyGen live session, real microphone** | **Not verified** |
| Learning outcomes with real students | **Not evaluated.** [docs/learning-science.md](docs/learning-science.md) lists the research that motivated the design — it is motivation, not proof that this app works. |

## Research background

[docs/learning-science.md](docs/learning-science.md): Bastani et al. 2025, Roediger & Karpicke 2006, Cepeda et al. 2006, Dunlosky et al. 2013, VanLehn 2011, Bloom 1984, Kapur 2008, Sweller 1988, Mayer 2009, Lewis et al. 2020 — with how deeply each citation was verified.
