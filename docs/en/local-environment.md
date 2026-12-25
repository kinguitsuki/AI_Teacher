🌐 **English** | [日本語](../local-environment.md)

# Demo Environment and Local Environment

Choose "Demo environment" or "Production environment" in the settings on the top page. The demo environment uses the 4B model. In the production environment, you can switch between the conventional local 9B and the AI configured on the server in "Environment" at the bottom of the top page. **The lesson screen does not show the switch.**

| | Demo (default) | Local (an option within production mode) |
|---|---|---|
| Lesson design and conversation | Qwen 3.5 4B on this PC (Ollama). A sample lesson if it cannot connect | Qwen 3.5 9B on this PC (Ollama) |
| Video | A fixed demo sample (no video generation matched to the lesson content) | Not created (the lesson proceeds without video) |
| Teacher's appearance and voice | The specified photo and the browser's voice | The existing face image and the browser's voice |
| Cost and keys | Free; no external API key needed | Free; no external API key needed |
| PDF scenarios | Cannot be read by the local AI. Markdown and Excel are fine | Cannot be read. Markdown and Excel are fine |

- The environment chosen within production mode is remembered by this PC's browser. The usage mode itself returns to the demo at startup.
- When the local option is unavailable (Ollama is not running or the model is missing), it cannot be selected and the reason is shown. Start it and return to the screen, and it becomes available.
- When only one option can be selected (`LOCAL_ENABLED=false`), the switch itself is not shown.
- The connection target (`LOCAL_LLM_BASE_URL`) is set only by the operator. There is no way to specify it from the screen.

## Lightweight model for the demo (Ollama + Qwen 3.5 4B)

On this PC's RTX 4060 Laptop GPU (8 GB VRAM), the 4B is the demo model. If Ollama is running and the model is present, it is used for creating lessons and for practice conversations with students. Gemini and HeyGen are not called. If it cannot connect to the 4B, a sample lesson is used. If you start Ollama afterward, restart the backend.

```powershell
ollama pull qwen3.5:4b
ollama create qwen3.5-4b-ja -f backend/ollama/qwen3.5-4b-ja.Modelfile
ollama list
```

`DEMO_LLM_MODEL` can be changed in `backend/.env`. With `DEMO_LLM_ENABLED=false`, it always uses the sample lesson. Docker Compose passes `LOCAL_LLM_BASE_URL=http://host.docker.internal:11434/v1` so that it uses Ollama on the host PC. When starting the backend directly, the default is `127.0.0.1`.

Put the demo teacher's photo at `backend/demo-assets/teacher.jpg`. Docker Compose mounts this folder read-only. To use a different image, specify it with `TEACHER_PHOTO_PATH`. If no photo is placed, the existing illustration is shown. The demo does not connect to HeyGen. With the server AI in production mode, HeyGen is used.

## The existing local environment (Qwen 3.5 9B)

With Ollama's default context (4096 tokens), the lesson prompt does not fit. Create a model with a larger context from the original model (no re-download is needed).

```powershell
ollama pull qwen3.5:9b          # not needed if already done (about 6.6GB)
ollama create qwen3.5-9b-ja -f backend/ollama/qwen3.5-9b-ja.Modelfile
```

- Operation was confirmed on a PC with 8 GB of VRAM. In measurements with the 9B, a lesson plan took about 14 seconds after the model was loaded, and a conversation turn about 1.5 seconds. On the first conversation, loading the model took about 38 seconds. With the demo 4B, generating a science lesson followed by a conversation took about 22 seconds, and a conversation alone about 1.2 seconds. These vary with the input and the PC's load. If VRAM is insufficient, lower `num_ctx` in the Modelfile to 8192.
- To use a different model, write `LOCAL_LLM_MODEL=` in `backend/.env`.
- Ollama loads the model automatically when it is used. Only the first time, loading takes several tens of seconds.

## Notes (quality of local lessons)

- Because the models are small, the accuracy of explanations and the naturalness of the Japanese are lower than with Gemini. Have a person check the lesson content before it is shown on screen.
- Google Search is not available. Lessons are grounded only in the material in the material DB.
- The position of the correct answer in quizzes is shuffled mechanically (small models tend to always make the first option correct).

## For the video review

1. Before recording, choose the environment on the top page.
2. Once the lesson starts, the lesson screen shows neither the switch nor the environment.
3. If you want to change the environment partway through a recording, return to the top page with "Choose a different lesson".
