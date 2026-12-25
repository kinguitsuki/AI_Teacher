🌐 **English** | [日本語](../TODO.md)

# Remaining tasks (deadline 2026-11-30)

## A. APIs needed for Gemini (one key: `GOOGLE_API_KEY` from Google AI Studio)

| # | API | Use | Model (default) | Free tier |
|---|-----|-----|-----------------|-----------|
| 1 | `generateContent` (ADK, with `google_search`) | Lesson design | `gemini-3.8-flash` (`LESSON_MODEL`) | Few calls needed |
| 2 | `generateContent` | Conversation with the student | `gemini-3.5-flash-lite` (`CHAT_MODEL`) | Available |
| 3 | `generateContent` with a PDF attachment | Reading the script of an original lesson | Same as 1 | Available (submitted content may be used for training) |
| 4 | Embeddings (`embed_content`) | Retrieval for the lesson-material RAG | `gemini-embedding-001` | Available |
| 5 | Interactions API | Video lessons (only `media=video`) | `gemini-omni-1.2-flash` | Probably not usable (paid) |

- Item 5 is not needed if you only use slide lessons.
- The `.env` example in `accounts-setup.md` (2.5 series) and the defaults in `config.py` (3.x series) do not match. Align them one way or the other.

## B. Billing and accounts (blockers)

- [ ] Codex billing setup (not done)
- [ ] Install Codex CLI (steps below)
- [ ] Create a key in Google AI Studio → check the free tier of the models to be used
- [ ] Decide whether to use video (Omni). If yes, enable Gemini API billing
- [ ] HeyGen LiveAvatar account and key (optional; sandbox first)

### Steps to install Codex CLI

Current state: the `codex` command does not exist (not installed).

1. Check Node.js with `node -v`.
2. `npm i -g @openai/codex`
3. Reopen the terminal and check with `codex --version`.
4. Run `codex` and choose a login method.
   - ChatGPT login: requires a paid plan such as Plus/Pro. Do this after billing is complete.
   - API key: pay-as-you-go. No ChatGPT plan needed.
5. Native Windows is experimental. If it does not work, install it in WSL2.
6. If Norton's TLS inspection causes a certificate error, point `NODE_EXTRA_CA_CERTS` at Norton's root certificate (do not disable TLS verification).

## C. Items not yet verified on a real environment (can be verified once keys are in place)

- [ ] Gemini + ADK search grounding and the output quality of lessons
- [ ] The `embed_content` call and the model name
- [ ] Reading a PDF script (tabular lesson plans, fidelity)
- [ ] Calling Omni video generation
- [ ] A real HeyGen session (restricted mode, `user.transcription`, timing of `attach`)
- [ ] Asking questions by voice (real microphone and speech recognition)

## D. Toward submission

- [ ] Sort out and commit the uncommitted changes (`develop`)
- [ ] Check the origin and terms of use of the face image in the local environment (`s10.jpg`, bundled with LivePortrait)
- [ ] Record the demo video (`docs/local-environment.md`)
- [ ] End-to-end check with real keys (`docker-compose.real.yml`)

## E. Out of scope (stated in the README as not implemented)

- Sharing accounts and scenarios per school or institution
- Showing the trend of weak points from accumulated history
- MCP connection to real learning services
