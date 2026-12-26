🌐 **English** | [日本語](../remaining-work.md)

# Unimplemented, Unverified, and Proposed Items

Last updated: 2026-11-22. The deadline is 2026-11-30 23:59. This document lists **what could not be done because API keys were missing** and **what was left out for lack of time**. None of these are "extra features"; most of them are verification and tuning.

## A. Things that can only be verified on real services (API keys required)

This is the biggest gap. All verification so far has been limited to mocks and tests. Once the keys are in place, **go through this section in the first few hours**.

| # | What to check | What to look for | Where to adjust |
|---|---|---|---|
| A1 | Lesson design with Gemini + ADK | Accuracy of explanations, amount of content per slide, wording suited to the grade level, whether it sounds natural when read aloud | `backend/app/agents/prompts.py` (lesson instructions) |
| A2 | **"Think for yourself first" behavior** (added this time) | Whether the counter-questions are on target, whether it avoids asking back twice in a row, whether it answers correctly when told "just tell me the answer", whether hints stay factually correct | `ANSWER_MODE_THINK` in `prompts.py` |
| A3 | **Quality of unit-test questions** (added this time) | Whether each question has exactly one correct answer, whether the wrong options are plausible rather than off-target, whether at least half of the questions are "thinking questions". **Solve every question yourself and check that no answer key is wrong.** | The "purpose is unit_test" section of `prompts.py` |
| A4 | Calls for material retrieval (embeddings) | `embed_content` and the model name (`EMBEDDING_MODEL`). Whether material relevant to the unit is actually retrieved (`RETRIEVAL_TOP_K`, default 4) | `backend/app/config.py`, the material data |
| A5 | Reading PDF lesson plans | Table-format lesson plans; fidelity to the scenario | Prompts, `scenario.py` |
| A6 | Video (Omni) calls | Whether it behaves as specified. Cost (a third-party article puts it at about $0.10 per second at 720p; needs confirmation) | `services/video.py` |
| A7 | Real HeyGen sessions | Whether it avoids responding on its own in restricted mode, whether `user.transcription` arrives, the timing of `attach` | `services/heygen.py`, `hooks/useAvatar.ts` |
| A8 | **Interrupting questions × HeyGen microphone** (added this time) | Whether the microphone picks up the avatar's own voice and makes it ask itself a question | `askTeacher` in `App.tsx` |
| A9 | Asking questions by voice (real microphone and speech recognition) | Recognition accuracy, permission dialogs | `hooks/useSpeechInput.ts` |
| A10 | Wait time | How many seconds it takes to generate a lesson. Whether the "preparing" animation can cover the wait | `LESSON_MODEL`, the upper limit on lesson length |
| A11 | **Quality of the new lessons (28 units) and the "University Experience" lessons** (added this time) | Whether the model adds numbers or results that are not in the material. Whether the source of each paper comes across in the lesson and appears on the last slide. Whether the questions make students think about "what can and cannot be claimed". Difficulty of the questions for the harder high-school-level units | `prompts.py` ("when the material has a 【Source】"), `assets/curriculum.json` |

## B. Visual checks in the browser (I have not seen the screen)

The UI added this time has been checked only up to type checking, the build, and logic tests. **It has not been opened and checked in a browser.**

- Slide ←→ keys, swipe on smartphones, the "preparing" animation (`SlideBoard.tsx`)
- Question chips, the answer-style switch, the "Tell me the answer" button (`AskBar.tsx`)
- The score ring in the quiz results (`QuizDialog.tsx`)
- The layout of the "Take the unit test" button and the display of the previous and best scores (`CurriculumPicker.tsx`)
- The "Learning record" on the home screen (`LearningStats.tsx`)
- Dark mode, smartphone width (700px or less), `prefers-reduced-motion`

### Remaining points to watch (added 2026-12-25)

- **The CSP `connect-src` is broad.** `frontend/nginx.conf` allows all of `https:` and `wss:` (because the HeyGen / LiveKit connection targets vary). Once the actual targets are known, narrow it to those domains.
- **Lip-synced videos in the local environment may play without sound.** The video is played with `muted` (`LessonStage.tsx`), and speech synthesis is not called for lines that have a video (`speak` in `useLessonFlow.ts`). **This comes from reading the code only; it has not been checked on a real machine.**

## C. Not implemented (proposals)

| Item | Description | Why it was not included |
|---|---|---|
| Unit tests for original lessons | Generate a test for a unit from a teacher-written lesson plan. The existing "exam-prep test" (selecting a purpose) is the closest thing today | The "exam-prep test" presupposes weakness analysis of an answer sheet, so its input means something different from a test built from a lesson plan. Prompt design and verification are needed |
| Curricula of other countries | The current material DB covers Japan only. It is designed so that units for other countries can be added by swapping the JSON (`CURRICULUM_SEED_PATH`) | Preparing the actual material is separate work. In the presentation, we say "the design does not depend on the country" |
| Click-to-jump on the progress bar | Click a completed stage to go back | Requires changing the lesson flow (state machine), with a risk of regressions |
| Jump to the related slide during a lesson | From a question missed in a quiz, go back to the related slide | There is no data mapping questions to slides |
| 30-second demo (auto-play) | Show the whole process automatically with mocks | The steps in `docs/pitch.md` can stand in for it |
| Showing weakness trends | Accumulate history and show how it changes | Requires designing authentication and storage (already noted in the README). Currently only the previous and best score per unit, and aggregate totals, are shown |
| Per-school / per-institution accounts and scenario sharing | Operator-side feature | Requires designing authentication and storage |
| MCP connection to real learning services | No official MCP could be found | Each company would need to publish an entry point (URL, authentication, search tool). Contracts and terms of use would also need to be checked |
| Unit tests for interruptions | Automated tests for the interruption handling in `App.tsx` | The logic lives inside `App.tsx` and there is no UI test infrastructure. The state needs to be extracted first |

## C2. About the material (number of lessons and papers)

- The material grew from 21 units to **49 units** (Japanese 8, Mathematics 9, Science 9, Social Studies 8, English 8, University Experience 7). Each subject has harder, high-school-level units (differentiation, addition theorems, sequences; chemical equilibrium, equations of motion; classical Japanese honorifics, critical essays; the subjunctive, participial constructions; supply and demand, GDP, and so on).
- **All of the new units are slide-based lessons.** Video (Omni) costs money and time, so no unit other than the existing 8 has video. To make a unit a video lesson, just set its `media` in `curriculum.json` to `video` (the `VIDEO_ENABLED` and limit settings are also required).
- **It is not aligned to any textbook.** The content is summaries written from scratch for this repository. Numerical examples were calculated and checked, but **they have not been checked against textbooks or the Courses of Study (the national curriculum guidelines)**. For real use, replace the material with textbook-aligned material (`CURRICULUM_SEED_PATH`). Review of the content by teachers is also needed.
- **For the "University Experience" papers, the bibliographic details and central claims were cross-checked against web search results. The full text of the papers has not been read in every case.** What was and was not confirmed is in [university-papers.md](university-papers.md). Items marked "based on knowledge" must be **checked against the original paper before submission**.
- Units that are missing from an existing DB are added at startup (`CurriculumStore.seed_missing`), so new units also reach environments that use a persisted DB. If the operator has loaded their own material (`CURRICULUM_SEED_PATH`), nothing is added.
- Curricula of other countries have not been added yet (see section C above).

## D. Preparing for submission and publication

- [ ] **Commit this round of changes** (on `develop`; not yet committed)
- [ ] Record the demo video (`docs/local-environment.md`)
- [ ] Confirm the origin and terms of use of the face image for the local environment (`s10.jpg`, bundled with LivePortrait)
- [ ] End-to-end check with real keys (`docker-compose.real.yml`). `mock: false` at `/api/health?runtime=production`
- [ ] If publishing: HTTPS (required for the microphone and HeyGen), a domain, `ALLOWED_HOSTS` / `ALLOWED_ORIGINS`, `DEMO_ACCESS_CODE`, single-instance operation (lesson state is held in memory and is lost on restart). For the procedure, see `docs/production-preparation.md`
- [ ] If children's answer sheets are handled: guidance on data handling. With the free tier of Gemini, submitted content may be used to improve the models
- [ ] Check the "based on knowledge" items for the "University Experience" papers against the original papers ([university-papers.md](university-papers.md))
- [ ] Select the "AI tools" option in the application form (see the [README](../../README.en.md))

## E. Cost estimate (one week of tuning)

These figures come from third-party summary articles and are **not confirmed on the official pricing pages**. Check before enabling billing.

| Item | Estimate | Notes |
|---|---|---|
| Gemini (lessons, conversation, retrieval) | A few to a dozen or so dollars | `gemini-3.8-flash` is $0.75 input / $3.75 output (per 1 million tokens). **It is described as an introductory price through the end of 2026, and may double in 2027.** The rough figures of about $0.02 per lesson and about $0.001 per question are based on token counts that I assumed. The extra charge for search is not confirmed |
| HeyGen LiveAvatar | The sandbox (free) is enough for tuning. For checks on real services, Starter ($19, 150 credits ≈ 75 minutes) | Full mode costs 2 credits per minute |
| Video (Omni) | Not used during tuning (`VIDEO_ENABLED=false`) | If used, set `MAX_VIDEOS_PER_DAY` low |

Settings that guard against runaway usage: `DEMO_ACCESS_CODE`, `RATE_LIMIT_PER_MINUTE`, `MAX_LESSONS_PER_DAY` (default 50), `MAX_AVATAR_SESSIONS_PER_DAY` (default 20), `MAX_VIDEOS_PER_DAY`, `MAX_CHATS_PER_DAY` (default 1000), `MAX_SPEECH_PER_DAY` (default 2000), `HEYGEN_MAX_SESSION_SECONDS`. Billing alerts are notifications and do not necessarily stop usage automatically.

What these settings alone do not prevent:

- **The daily limits return to 0 on restart** (they are counted in-process). Adding instances multiplies the limits by the number of instances.
- **The daily limits count calls only.** They do not count money or tokens. Set a firm limit on the billing side.

## F. Notes on running the tests (on this PC)

- **Run the frontend tests from PowerShell.** When `npm test` was run from the Bash tool, the whole suite failed on some runs and passed on others (cause not identified; it passes consistently from PowerShell).
- **Change the temporary directory for backend pytest with `--basetemp`.** If the default `%TEMP%\pytest-of-<user>` is not writable, tests that use `tmp_path` fail with PermissionError.
  `.venv\Scripts\python.exe -m pytest --basetemp=<writable location>`
- Current results: 267 backend tests and 127 frontend tests (18 files) pass (type checking and the build also pass).
