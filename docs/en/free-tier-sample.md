🌐 **English** | [日本語](../free-tier-sample.md)

# Creating a Sample Lesson with Free Models

Instead of the models intended for production (lessons: `gemini-3.8-flash` / conversation: `gemini-3.5-flash-lite` / video: `gemini-omni-1.2-flash`), this describes how to check the quality of the lesson content and the video prompts using **publicly available models that have a free tier**.

## 1. Key and models (backend/.env)

```
GOOGLE_API_KEY=(the key obtained from Google AI Studio. Do not paste it into chat)
LESSON_MODEL=gemini-2.5-flash
CHAT_MODEL=gemini-2.5-flash-lite
VIDEO_ENABLED=false
```

- `VIDEO_ENABLED=false`: Does not call video generation (Omni; it is likely unavailable on the free tier) and runs the lesson without video.
- To see which models have a free tier, check "Rate limits" in AI Studio (this changes over time). If there is none, switch to another Flash-series model.
- Content sent to the free tier may be used by Google to improve its models. Do not enter personal information such as answer sheets or names.
- The free tier allows few requests. One lesson triggers two calls (research and design) plus search (google_search). If you get a 429, wait a little.

## 2. Create one lesson and inspect it (no video is generated)

```powershell
cd backend
.venv\Scripts\python.exe -m scripts.sample_lesson                        # list of units
.venv\Scripts\python.exe -m scripts.sample_lesson sci-photosynthesis     # video lesson (prints the text of the video prompt)
.venv\Scripts\python.exe -m scripts.sample_lesson math-pythagoras --out sample.json   # slide lesson
```

What is displayed: introduction, explanation, key points, slides, quiz, the **video prompt (the text sent to Omni)**, and the **inspection result**.

What the inspection (`review_lesson`) looks at:
- Whether there are symbols that do not suit reading aloud (`**`, URLs, mathematical symbols), and whether any sentence is too long.
- Whether the introduction ends with a question to the student, and whether there are exactly 3 key points.
- Whether the correct answers in the quiz are all in the same position, and whether explanations are present.
- Video: whether the prompt is 30–110 words and in English only. Slides: whether there are at least 3, and whether the explanation is not just a verbatim reading of bullet points.

## 3. Check on screen

Save `.env`, restart the backend, and select a unit at `http://localhost:5173`.
Even for a video unit, the lesson proceeds without video through "introduction → explanation → questions → quiz".

## 4. Return to the production models

Delete the `LESSON_MODEL` / `CHAT_MODEL` / `VIDEO_ENABLED` lines (or set them to their defaults).
Video (Omni) is paid, so also check the upper limit set by `MAX_VIDEOS_PER_DAY`.

---

## Alternative: Try Hugging Face models such as Qwen

A way to create lessons with open models (such as Qwen) and check prompt quality without using the Gemini free tier.
The production lesson pipeline (ADK + Gemini) is left unchanged; only the prompt for the lesson-design agent is sent to an OpenAI-compatible API.

```
# backend/.env
LLM_API_KEY=hf_...                              # a token that can use Hugging Face "Inference Providers"
LLM_MODEL=Qwen/Qwen3-30B-A3B-Instruct-2507      # check on the model page under "Inference Providers" whether it is available
# LLM_BASE_URL=https://router.huggingface.co/v1  # default. For local Ollama, use http://localhost:11434/v1
```

```powershell
cd backend
.venv\Scripts\python.exe -m scripts.sample_lesson_oss sci-photosynthesis
```

- The research agent (Google search) is not used. Instead, the material in the material DB is used as the "research notes". As a result, facts that search would add are not included.
- The output goes through the same validation (`sanitize_lesson`) and the same inspection (`review_lesson`). If the JSON is malformed, a single repair is requested.
- To run locally (Ollama), set `LLM_BASE_URL` to `http://localhost:11434/v1` and `LLM_MODEL` to the name of a model you have pulled with `ollama pull`. There is no free-tier request limit.
- The number of requests on the Hugging Face free tier, and which models are offered, change over time. A 402/429 is a sign that you have hit the free limit.
