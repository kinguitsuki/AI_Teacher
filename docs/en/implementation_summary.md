🌐 **English** | [日本語](../implementation_summary.md)

# Implementation summary

An overview to read before the code. The numbers and orderings were measured by running the code and its tests ([how](#8-reproducing-this)).

> **Not verified**: the real Gemini, Omni, HeyGen and Ollama have never been called. Everything described here was confirmed only with mocks and fakes.

Contents: [1 Overview](#1-overview) ・ [2 Lesson flow](#2-lesson-flow) ・ [3 Layers a request passes](#3-layers-a-request-passes) ・ [4 Limits and environment variables](#4-limits-and-environment-variables) ・ [5 API list](#5-api-list) ・ [6 Design decisions](#6-design-decisions) ・ [7 Known limits and problems found](#7-known-limits-and-problems-found) ・ [8 Reproducing this](#8-reproducing-this)

## 1. Overview

```mermaid
flowchart LR
  subgraph FE["Browser: frontend/src"]
    APP["App.tsx"] --> ULF["useLessonFlow.ts<br/>+ lessonFlow.ts state machine"]
    APP --> POLL["useLessonPolling.ts<br/>asks every 2 seconds"]
    ULF --> AVA["useAvatar.ts / speech.ts<br/>teacher voice and face"]
    APP --> LS[("localStorage / IndexedDB<br/>mistake notebook, scores, favorites")]
  end
  subgraph BE["Server: backend/app"]
    RT["main.py + security.py<br/>routes.py"] --> STORE["lessons.py LessonStore<br/>lesson state in memory only"]
    STORE --> RET["curriculum.py Retriever"]
    STORE --> PLAN["agents/teacher.py<br/>researcher → lesson_writer"]
    STORE --> VID["services/video.py"]
    RT --> CHAT["agents/teacher.py<br/>chat_teacher"]
    RT --> TTS["services/speech.py"]
    RT --> HEY["services/heygen.py"]
    RT --> MCP["mcp_sources.py"]
  end
  subgraph DISK["Disk"]
    DB[("SQLite curriculum")]
    LIB[("library/ scripts, videos")]
    CACHE[(".cache/ videos, audio")]
  end
  subgraph EXT["External APIs, not verified"]
    GEM["Gemini + Google Search"]
    OMNI["Gemini Omni"]
    GTTS["Gemini TTS"]
    LIVE["HeyGen LiveAvatar"]
    EXTM["MCP servers"]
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
  AVA -. "connects directly with a short-lived token" .-> LIVE
  MCP --> EXTM
```

Without keys, mocks replace the "External APIs" part and the rest runs the same code.

### Three ways it runs

| Choice on screen | How the server decides | Who writes the lesson | Video | Teacher's voice |
|---|---|---|---|---|
| Demo (initial state) | `X-Runtime-Mode: demo`. **Also used when the header is missing** | `DEMO_LLM_MODEL` on Ollama, or `agents/mock.py` if it cannot connect | Fixed sample | Browser speech |
| Production | `X-Runtime-Mode: production` and `GOOGLE_API_KEY` is set | Gemini (ADK) | Omni | HeyGen, or Gemini TTS |
| "Local" within production | `env=local` and `LOCAL_ENABLED=true` | `LOCAL_LLM_MODEL` on Ollama | None | Pre-rendered clips, or browser speech |

If you choose Production without `GOOGLE_API_KEY`, the mock answers.

### What each module does

| Server | Role |
|---|---|
| `main.py` | Assembles the parts. Only `build_services` decides between mock and real |
| `config.py` | Defines 63 environment variables and their defaults |
| `security.py` / `budget.py` / `guard.py` | Rate limit and access code / daily budgets / input cleanup and a simple unsafe-phrase check |
| `routes.py` / `schemas.py` | API entry points / input and output shapes |
| `lessons.py` | Progress of one lesson (script → video), including locks, budgets and the library |
| `lesson_rules.py` | Final check of model output: slide and question caps, answer index |
| `curriculum.py` | Curriculum DB (SQLite) and retrieval |
| `scenario.py` / `mcp_sources.py` / `notebook.py` / `saved.py` | Material from outside (uploaded files / MCP / mistake notebook / favorites) |
| `agents/` | `teacher.py` (ADK), `openai_compat.py` (Ollama), `mock.py`, instructions in `prompts.py`, execution in `runtime.py` |
| `services/` | Video, voice, HeyGen, lip-sync clips, library |
| `admin.py` | Pre-generation from the admin screen |

| Browser | Role |
|---|---|
| `lessonFlow.ts` | The pure function `step()` that decides the lesson phase |
| `lessonSession.ts` | Marks one lesson. Drops replies that arrive after leaving, and holds progress during a question (`hold`) |
| `hooks/useLessonFlow.ts` | Makes the teacher speak as `step()` says, then sends the next event |
| `hooks/useLessonPolling.ts` | Fetches the lesson status every 2 seconds and gives up after 5 failures in a row |
| `hooks/useAvatar.ts` / `speech.ts` | Switches between HeyGen, server audio and browser speech |
| `notebook.ts` / `testHistory.ts` / `savedLessons.ts` | Data kept only in the browser |

## 2. Lesson flow

### Phases in the browser

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> planning: start (begin)
  planning --> intro: snapshot with script
  planning --> refused: snapshot refused
  planning --> failed: snapshot failed / pollFailed
  intro --> waiting_video: intro spoken, video not ready
  intro --> watching: intro spoken, video ready
  intro --> explaining: intro spoken, no video
  waiting_video --> watching: snapshot with video
  waiting_video --> explaining: snapshot no video / pollFailed
  watching --> explaining: videoEnded
  explaining --> qa: explanation spoken
  explaining --> quiz: openQuiz
  qa --> quiz: openQuiz
  quiz --> qa: quizClosed before finishing
  quiz --> finished: quizFinished
  finished --> quiz: openQuiz
  quiz --> finished: quizClosed after finishing once
```

From any phase, `reset` goes to `idle` and `start` goes to `planning`. If the server reports a failure during the intro or while waiting for the video, the phase becomes `failed`.

![Table of phases and events](../img/impl_flow_table_en.png)

This table was made by running `step()` over every combination. Most cells are gray because late and duplicate events are ignored by design.

Each "finished speaking" event says which speech ended. Otherwise, skipping the video during "The video is ready" would make the end of that line look like the end of the explanation.

### Status on the server

`_run` in `lessons.py` works in the background, and the browser reads the result from `GET /api/lessons/{id}`.

```mermaid
stateDiagram-v2
  state "status (lesson)" as S {
    [*] --> planning
    planning --> refused: unsafe phrase / model disallows
    planning --> failed: LessonRejected and others
    planning --> planned: script done
    planned --> ready: video step finished
    planned --> failed: unexpected exception
  }
  state "video_status (video)" as V {
    [*] --> pending
    pending --> skipped: slide lesson / video off / budget used up
    pending --> generating: started
    pending --> video_ready: stored copy found
    generating --> video_ready: done
    generating --> video_failed: generation or save failed
  }
```

In the actual values, `video_ready` and `video_failed` are `ready` and `failed`. A unit whose script and video are both in the library is returned as `ready` from the start.

## 3. Layers a request passes

![Layers a request passes](../img/impl_defense_layers_en.png)

The order was confirmed by breaking two rules at once and seeing which response came back.

| Rules broken together | Status | Layer that refused first |
|---|---|---|
| Fake Host + oversized body | 400 | Host check |
| Oversized body + rate limit reached | 413 | Body size |
| Malformed JSON + rate limit reached | 429 | Rate limit (refused before the body is read) |
| Rate limit reached + wrong code | 429 | Rate limit (not counted as a wrong code) |
| Wrong code + malformed field | 401 | Access code |
| Correct code + malformed field | 422 | Input check |
| Correct code after repeated wrong codes | 429 | Failure limit |

What this shows:

- **The rate limit comes before the access code.** The other way round, brute-force attempts would not be counted.
- **The rate limit comes before the body is read.** FastAPI reads the body before running `Depends()`, so `RateLimitFirstRoute` counts the request first. Malformed JSON counts as one request. A 413 for the declared size ends earlier still and is not counted.
- **Every error the app returns carries the security response headers.** This includes the 500 for an unexpected exception. The 400 that uvicorn returns for a request it cannot read as HTTP never reaches the app, so it is not covered.
- **The order of budget and lock depends on the route.** Questions go budget → lock. Videos go lock → stored copy → budget, so a video someone else just finished costs no budget.
- **A question's budget is not returned when the answer fails.** With a limit of 1, the first request returned 502 and the second 429.

## 4. Limits and environment variables

![Default limits](../img/impl_limits_en.png)

### How budgets are counted

| Budget | Unit | Applies to | When used up |
|---|---|---|---|
| `MAX_LESSONS_PER_DAY` | One newly designed lesson (research and writing together) | Real mode only (local is not counted) | 429. In the admin screen, it appears in that unit's message |
| `MAX_AVATAR_SESSIONS_PER_DAY` | One HeyGen token issued (sandbox included) | When a HeyGen key is set (local and demo are not counted) | 429, and the browser voice takes over |
| `MAX_VIDEOS_PER_DAY` | One video (2 for lessons with a second half) | Real mode only | The lesson continues without video |
| `MAX_CHATS_PER_DAY` | One question | Real mode only (local is not counted) | 429 |
| `MAX_SPEECH_PER_DAY` | One newly synthesized sentence | Real mode only | 429, and the browser voice takes over |

A lesson slot is reserved when the request is accepted. Lessons that use a stored script are not counted, and a slot is returned when a simultaneous request for the same unit could share one script. A failed design is not returned, because the API was already called.

The day changes in the server's own time zone (`date.today()`). On a UTC server, budgets reset at 9:00 a.m. Japan time.

### Rate limit and polling

The browser asks for the status every 2 seconds, which is 60 ÷ 2 = about 30 requests per minute for one student. The default is set so that two students on one client address fit.

> `RATE_LIMIT_PER_MINUTE` = (60 ÷ 2) × 2 students + 30 headroom = **90**

The headroom of 30 is for requests other than polling, such as page loads, questions and speech.

![Rate limit and polling](../img/impl_rate_limit_polling_en.png)

- At the earlier default of 30, if two students who looked like one client waited at the same time, a page gave up after about 39 seconds. At 90, both keep going.
- Even at 90, two students give up after about a minute if 40 or more other requests were already counted when waiting began. With five students waiting at once, a page gives up after about 45 seconds.
- Wrong access codes are counted separately (`ACCESS_CODE_FAILURES_PER_MINUTE`, 10 per minute), so the brute-force protection is unchanged.
- On the other hand, the number of lessons one client can create per minute also rose from 30 to 90. The brake on cost is the daily budget (`MAX_LESSONS_PER_DAY`, default 50).
- Behind nginx with `TRUSTED_PROXIES` empty, everyone looks like one client. This is the default in `docker-compose.yml`.
- As a guide, use **30 × students waiting at once + 30 headroom**. `docker-compose.real.yml` uses 600.

This is a simulation. It does not happen if the lesson is ready sooner. How long real lesson generation takes has not been measured.

### Environment variables

"Reason" lists only what the code comments say. "—" means the code gives no reason.

**Cost and safety**

| Variable | Default | Reason | Effect of changing it |
|---|---|---|---|
| `GOOGLE_API_KEY` | None | Mock when absent | Setting it turns on real mode, and billing starts |
| `MOCK_MODE` | None (decided by the key) | — | `true` forces mock even with a key. `false` refuses to start without a key |
| `DEMO_ACCESS_CODE` | None | — | Setting it requires a code for high-cost APIs |
| `ALLOW_OPEN_ACCESS` | `false` | Prevents publishing without a code | `true` allows real mode to be public without a code |
| `ACCESS_CODE_FAILURES_PER_MINUTE` | 10 | Against brute force | Higher makes guessing easier. Lower locks out honest users sooner |
| `ADMIN_TOKEN` | None | — | Setting it enables the admin screen (real mode with a library) |
| `RATE_LIMIT_PER_MINUTE` | 90 | Polling by 2 students (60) + 30 headroom | Lower makes pages give up while waiting. Higher also allows more lessons per minute |
| `TRUSTED_PROXIES` | Empty | Anyone can forge forwarding headers | `X-Forwarded-For` from the listed proxies is trusted, so users can be told apart |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Against forged Host headers | Adding a non-localhost name makes the code mandatory in real mode |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | — | Add to it when the page and API are on different domains |
| `ENABLE_DOCS` | `false` | — | `true` exposes `/docs` and `/openapi.json` |
| `MAX_LESSONS_PER_DAY` | 50 | Brake on usage billing | Raising it raises the maximum cost. 0 creates no new lessons |
| `MAX_AVATAR_SESSIONS_PER_DAY` | 20 | At most 20 × 5 minutes = 100 minutes | Same. 0 never connects to HeyGen |
| `MAX_VIDEOS_PER_DAY` | 20 | Brake on usage billing | Raising it raises the maximum cost |
| `MAX_CHATS_PER_DAY` | 1000 | Same | Same |
| `MAX_SPEECH_PER_DAY` | 2000 | Same | Same |

**Lessons, video and voice (Google)**

| Variable | Default | Reason | Effect of changing it |
|---|---|---|---|
| `LESSON_MODEL` | `gemini-3.8-flash` | Quality first | Changes script quality, cost and time |
| `CHAT_MODEL` | `gemini-3.5-flash-lite` | Speed and low cost first | Changes answer quality and speed |
| `AGENT_TIMEOUT_SECONDS` | 120 | — | If raised, also raise the browser's question timeout (130 s) |
| `VIDEO_ENABLED` | `true` | — | `false` makes no video; lessons continue without it |
| `VIDEO_MODEL` | `gemini-omni-1.2-flash` | Successor of Veo 3.1 | Also changes the cache key, so videos are made again |
| `VIDEO_RESOLUTION` | `720p` | — | Same |
| `VIDEO_DURATION_SECONDS` | None (API default) | Price is proportional to seconds | 3 to 15. Changing it makes videos again |
| `VIDEO_TIMEOUT_SECONDS` | 300 | — | Too short means more lessons without video |
| `VIDEO_REFERENCE_IMAGE_PATH` | `demo-assets/teacher-reference.png` | — | Used only for the "teacher video" made from the admin screen |
| `VIDEO_CACHE_DIR` | `.cache/videos` | — | If deleted, videos are made again (billed) |
| `TTS_ENABLED` | `true` | — | `false` uses browser speech |
| `TTS_MODEL` | `gemini-3.8-flash-tts` | — | Also changes the audio cache key |
| `TTS_VOICE` | `Charon` | A calm male voice | Same |
| `TTS_TIMEOUT_SECONDS` | 60 | — | If raised, also raise the browser's timeout (65 s) |
| `TTS_CACHE_DIR` | `.cache/speech` | — | If deleted, audio is made again (billed) |

**Curriculum, memory and storage**

| Variable | Default | Reason | Effect of changing it |
|---|---|---|---|
| `CURRICULUM_DB_PATH` | `.cache/curriculum.sqlite3` | — | Changes the location |
| `CURRICULUM_SEED_PATH` | None (bundled material) | — | Loads your own material. Used only when the DB is empty |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | — | The next search rebuilds embeddings for that subject |
| `RETRIEVAL_TOP_K` | 4 | — | Higher gives more material and longer input |
| `MAX_CHAT_TURNS` | 10 | — | Applies only to Gemini chat. Ollama is fixed at 4 turns |
| `MAX_STORED_LESSONS` | 200 | — | On overflow the oldest lessons go first, and pages showing them get 404 |
| `MAX_RESTORED_LESSONS` | 200 | Reopening favorites must not push out lessons in progress | Same, for favorites |
| `LIBRARY_DIR` | `library` | Make once and reuse | Empty disables the library and the admin screen |
| `ORIGINAL_LESSON_LIBRARY` | `false` | Lesson content would stay on disk | `true` reuses lessons made from the same file |
| `MCP_CONNECTORS_PATH` | None | Only the operator chooses connections | Lets real mode use external learning services |
| `MOCK_VIDEO_DELAY_SECONDS` | 3.0 | Imitates preparation time | Changes how long the mock video takes |

**HeyGen**

| Variable | Default | Reason | Effect of changing it |
|---|---|---|---|
| `HEYGEN_API_KEY` | None | — | Without it, no avatar is used |
| `HEYGEN_SANDBOX` | `true` | Uses no credits | `false` uses the production avatar and spends credits |
| `HEYGEN_AVATAR_ID` | None | — | Ignored in the sandbox, which has one fixed avatar |
| `HEYGEN_VOICE_ID` | None | — | Selects the voice |
| `HEYGEN_VOICE_AGENT_ID` | None | `avatar_persona` is deprecated | Takes priority when set |
| `HEYGEN_MAX_SESSION_SECONDS` | 300 | — | Maximum length of one session |
| `HEYGEN_API_BASE` | `https://api.liveavatar.com` | — | Changes the endpoint |

**Local AI and demo appearance**

| Variable | Default | Reason | Effect of changing it |
|---|---|---|---|
| `LOCAL_ENABLED` | `true` | — | `false` removes the "Local" choice |
| `LOCAL_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | — | Changes the endpoint for both demo and local |
| `LOCAL_LLM_MODEL` | `qwen3.5-9b-ja` | Ollama's default context length is too short | Changes the model |
| `LOCAL_LLM_API_KEY` | None | — | For endpoints that need authentication |
| `LOCAL_LLM_TIMEOUT_SECONDS` | 300 | — | If raised, also raise the browser's timeout (310 s) |
| `LOCAL_LESSON_CACHE_DIR` | `.cache/local-lessons` | Keeps scripts matched to pre-rendered clips | Empty gives a different lesson each time |
| `DEMO_LLM_ENABLED` | `true` | — | `false` makes the demo always use the sample lesson |
| `DEMO_LLM_MODEL` | `qwen3.5-4b-ja` | — | Changes the demo model |
| `TEACHER_PHOTO_PATH` | `demo-assets/teacher.jpg` | — | Teacher photo in the demo. An illustration if absent |
| `TEACHER_VIDEO_PATH` | `demo-assets/omni-ref-test.mp4` | — | Greeting video. 404 if absent |
| `LIPSYNC_FACE_PATH` | None | — | Teacher's face in local mode |
| `LIPSYNC_URL` | None | Clips are made in advance | Endpoint for `prerender_clips.py` |
| `LIPSYNC_VOICE` | `Microsoft Haruka Desktop` | — | Voice for lip-sync clips |
| `CLIP_DIR` | `.cache/clips` | — | Where lip-sync clips are stored |

## 5. API list

Every path starts with `/api`. In the "Guard" column, **code** = rate limit + access code, **rate** = rate limit only, **admin** = admin token (rate limit included).

| API | Guard | Input | Output |
|---|---|---|---|
| `GET /health` | None | — | `status`, `mock` |
| `GET /environments` | rate | — | Available environments, and why one is unavailable |
| `GET /curriculum` | rate | — | Units by subject |
| `GET /images/{name}` | rate | An `.svg` name | Curriculum image |
| `POST /lessons` | code | `unit_id`, `purpose` (lesson / unit_test), `env` | 202 and `LessonView` |
| `POST /original-lessons` | code | File (PDF, .md, .xlsx, up to 5 MB), `media`, `minutes`, `purpose`, `env`, `focus` | Same |
| `POST /notebook-lessons` | code | 1 to 5 missed questions, `media`, `env` | Same |
| `POST /mcp-lessons` | code | `item_id` from a search, `media`, `purpose`, `env` | Same |
| `POST /saved-lessons` | rate | A saved lesson's content | 201 and `LessonView` (no model call) |
| `GET /lessons/{id}` | rate | Lesson ID | `LessonView` (called every 2 seconds) |
| `GET /lessons/{id}/video`, `/video2` | rate | Same | MP4, first and second half |
| `GET /lessons/{id}/teacher-video` | rate | Same | MP4 of the teacher's greeting |
| `POST /lessons/{id}/chat` | code | `message` (up to 500 characters), `mode` (think / direct) | `reply` |
| `POST /speech` | code | `text` (up to 400 characters) | WAV. 404 in mock mode |
| `POST /avatar/session` | code | `env` | A short-lived HeyGen token, or `mock: true` |
| `GET /avatar/video`, `/avatar/portrait` | rate | — | Teacher video and photo placed by the operator |
| `GET /clips/{key}` | rate | 64-digit hash | Lip-sync clip |
| `GET /mcp/connectors` | rate | — | Connector names (no URLs) |
| `POST /mcp/search` | code | `connector_id`, `query` (up to 60 characters) | Titles and summaries (no full text) |
| `GET /library/videos`, `/library/videos/{id}/{1 or 2}` | rate | — | List of library videos, and the MP4 |
| `GET /admin/units` | admin | — | What exists for each unit |
| `POST /admin/units/{id}/generate` | admin | `targets`, `force`, `minutes` | 202, or 409 if that unit is already being made |
| `DELETE /admin/units/{id}/{kind}` | admin | lesson / video / teacher_video / speech | 204 |
| `GET /admin/units/{id}/lesson`, `/video`, `/teacher-video` | admin | — | Script, MP4 |

The main fields of `LessonView` are `status`, `video_status`, `lesson` (intro, explanation, slides, quiz), `video_url`, `references` (material used), `sources` (search citations) and `message`.

## 6. Design decisions

| Decision | Reason | What it costs |
|---|---|---|
| Students send only a unit ID | Fewer ways for instructions to slip in through free text | No lesson on an arbitrary topic (uploads, MCP and the notebook are separate entries) |
| Separate agents for research and writing | Combining the search tool with structured output disables the tool | Two model calls |
| Speak the intro while the video is made | Turns waiting time into lesson time | More phases, and late events must be handled |
| Phases decided by a pure function | Testable without a screen | Speaking and network calls need a separate file, `useLessonFlow.ts` |
| Authorization in each route's `Depends()` | Avoids bypass through misread paths (lesson from CVE-2026-48710) | Care is needed not to forget it on a new route |
| The model never writes image URLs | No invented URLs | Only images in the curriculum can be used |
| The mistake notebook stays in the browser | No personal records on the server | It does not follow the student to another device |
| Scripts and videos are reused until deleted | Less cost and waiting | Mistakes also stay until deleted in the admin screen |
| Chat history limited to the last 10 turns | Limits memory and input length | Anything earlier is forgotten |

## 7. Known limits and problems found

### Limits that come from the design

| Limit | What happens |
|---|---|
| Lesson state, chat, rate limits, budgets and locks exist only in process memory | A restart loses lessons and resets budgets to 0 |
| **It cannot run on two or more server instances** | If creation and polling reach different instances, the result is 404. Budgets also multiply. Shared storage would be needed |
| Daily budgets count calls only | They do not cap money or tokens, and one user can use up everyone's share. Set a limit on the billing side too |
| The unsafe-phrase check only matches fixed phrases | Rewording gets through. The real judgment is the model's `allowed` flag |
| There are no accounts | No per-school management, and no records across devices |

### Problems found while writing this (B1 to B7 are all fixed)

| ID | Problem | How it was confirmed | Fix |
|---|---|---|---|
| B1 | **Fixed.** If **saving** a video failed (a full disk, for example), the whole lesson failed even though the script was done | A test that raises `OSError` on save. Before: `status=failed`. After: `status=ready`, `video_status=failed` | `_build_video` now treats `OSError` as a video failure too and continues without video. Details go to the server log |
| B2 | **Fixed.** The default rate limit of 30 was about the same as the polling rate. With two students on one client address, pages gave up when preparation was long | Simulation in section 4, and a test that polls for two students for 5 minutes | The default is now 90 (reasoning in section 4). Raise it further where three or more students look like one client |
| B3 | **Fixed.** Malformed JSON ended with 422 before the rate limit, so it was not counted | A test that sends 3 broken bodies with a limit of 2. Before: 422 all three times. After: the third is 429 | `RateLimitFirstRoute` counts before the body is read. Malformed multipart and the admin API are covered too. One request is counted only once |
| B4 | **Fixed.** Host refusals (400), preflights from a disallowed Origin (400), refusals by declared size (413) and unexpected exceptions (500) lacked the security response headers | A test that checks the headers of 400, 401, 404, 405, 413, 422, 429 and 500 responses | `SecurityHeadersMiddleware` is now outermost. The 500 is created even further out, so a dedicated handler adds the headers |
| B5 | **Fixed.** Mock mode also used the video budget, so after 20 videos in a day even the demo stopped showing video | Making 4 lessons with a limit of 2. Before: `skipped` from the third. After: all 4 are `ready` | Mock mode is not counted. The limit in real mode is unchanged |
| B6 | **Fixed.** If **saving** a script failed, the whole lesson failed even though the script was done (the script version of B1) | A test that raises `OSError` on save. Before: `status=failed`. After: `status=ready` | `_plan` logs the `OSError` and continues with the finished script. Since nothing was stored, the next request designs it again |
| B7 | **Fixed.** Lesson design (Gemini) and HeyGen sessions had no daily budget | Tests that set a small limit and get 429 (`test_cost_limits.py`) | Added two budgets (section 4) |

### Not verified

- Communication with the real Gemini, Omni, Gemini TTS, HeyGen, Ollama and any real MCP server, including quality, time and cost.
- The browser screens and Docker were not run while writing this page.

## 8. Reproducing this

### Tests

![Tests by area](../img/impl_tests_en.png)

```powershell
cd backend;  .venv\Scripts\python.exe -m pytest -q    # 276 tests
cd frontend; npm test                                 # 127 tests
```

### Figures and numbers

```powershell
cd backend
.venv\Scripts\python.exe scripts\measure_implementation.py   # measure → docs/img/implementation_facts.json
py scripts\make_implementation_figures.py                    # draw → docs/img/impl_*.png
```

- The first command needs both the server and frontend dependencies, and Node 24 on PATH. It also runs the tests. It calls no external API.
- The second needs a Python with matplotlib, which is not among the server dependencies.
- For the phase table alone, run `node scripts/dump-flow.mjs` in `frontend`.

Related: [Architecture diagrams](architecture.md) ・ [Security baseline](security-baseline.md) ・ [Not implemented / not verified](remaining-work.md) ・ [Production preparation](production-preparation.md)
