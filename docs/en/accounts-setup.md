🌐 **English** | [日本語](../accounts-setup.md)

# What to Register and What to Configure

Even without registering anything, you can try the screens and the whole lesson flow in **mock mode**.
When you want to run with real AI, register in the order below (higher is higher priority).

| # | Service | Necessity | What it enables | Cost |
|---|--------|--------|------------|------|
| 1 | Google AI Studio | **Required** (to run with the real thing) | Lesson design, conversation with the teacher, material search | Free tier available (to be confirmed) |
| 2 | HeyGen LiveAvatar | Optional | The avatar teacher (voice and mouth movement) | Free plan available |
| 3 | MCP integration targets | Optional | Lessons from the material of external learning services | Depends on the target |

---

## 1. Google AI Studio (Gemini API key)

1. Log in to https://aistudio.google.com.
2. On the **API key management page, https://aistudio.google.com/api-keys**, create, copy, and delete keys (if a key leaks, delete it here and create a new one).
3. Copy `backend/.env.example` to `backend/.env` and write the following.

```
GOOGLE_API_KEY=(the copied key)
# If LESSON_MODEL and CHAT_MODEL are not written, the defaults in backend/app/config.py (gemini-3.8-flash and gemini-3.5-flash-lite) are used.
# When you do write them, first check which model names are available in AI Studio.
```

- Once you set `GOOGLE_API_KEY`, the mock is turned off and the app runs in real mode.
- The model names can be changed with environment variables (no code change is needed). The defaults are `gemini-3.8-flash` (lessons) and `gemini-3.5-flash-lite` (conversation).
- **Checking the free tier**: In AI Studio's "Rate limits", check the free-tier limits (requests per minute and per day) for the models you use.
  If a model you use is paid-only or has been retired, change `LESSON_MODEL` to a model name that is available.
- The free tier allows few requests. One lesson makes several calls, so if you get a 429 error, wait a little.

### Notes when using the free tier

- **Video (`gemini-omni-1.2-flash`) is quite likely unavailable on the free tier.** First try units of the "learn from material" type.
- Content sent on the free tier may be used by Google to improve its models.
  **For original lessons and weakness analysis, do not attach answer sheets or lesson plans (anything containing personal information such as names).**
- Keep the key in the **backend only** (`backend/.env`). Values that start with `VITE_` are exposed to the frontend, so do not put the key there.
- `.env` is already in `.gitignore`. Do not commit it.

---

## 2. HeyGen LiveAvatar (the avatar teacher) [optional]

Even if this is not set up, the teacher speaks with the browser's voice (only the avatar video is not shown).

1. Create an account at https://app.liveavatar.com and issue an API key.
   - **Plan and pricing management page: https://platform.heygen.com/pricing** (check remaining credits and change plans here).
2. Write the following in `backend/.env`.

```
HEYGEN_API_KEY=(the issued key)
```

- The default is the **sandbox** (`HEYGEN_SANDBOX=true`): it does not consume credits, the avatar is a single fixed one, and a session ends after about 1 minute. Try it as is first.
- Add the following only when using a production avatar. The free plan gives 10 credits per month (about 5 minutes in FULL mode).

```
HEYGEN_SANDBOX=false
HEYGEN_AVATAR_ID=(the ID of the avatar to use)
HEYGEN_VOICE_ID=(optional)
```

- When using a pre-registered voice_agent, use `HEYGEN_VOICE_AGENT_ID` (`avatar_persona` is deprecated).

---

## 3. MCP integration targets [optional]

A feature that searches the material of an external learning service and turns it into a lesson. **The operator (you) decides the integration targets in a configuration file** (a URL cannot be passed from the screen).

1. Copy `backend/mcp-connectors.example.json` to `backend/mcp-connectors.json` and write the connection targets.
2. Write the following in `backend/.env`.

```
MCP_CONNECTORS_PATH=mcp-connectors.json
EXAMPLE_MCP_TOKEN=(the integration target's token)
```

- Use the same environment variable name for the token as the `auth_env` in the definition file. Do not write the token value in the definition file.
- When unspecified, the mock uses the demo integration target, and real mode has no integration.

---

## 4. Run it (Windows / PowerShell)

```powershell
# Backend
cd backend
uv sync
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend (in another terminal)
cd frontend
npm ci
npm run dev
```

- When uv is not on PATH: `$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"`
- The "demo access code" at the bottom of the screen is needed only when `DEMO_ACCESS_CODE` is set. If you are only trying it locally, you can leave it empty.

## 5. Verify it works

1. Start without `GOOGLE_API_KEY` and confirm that a lesson runs to the end in the mock.
2. Set `GOOGLE_API_KEY`, restart, and start a lesson on a "learn from material" unit.
3. If you get a 429 error, you have hit the free-tier limit. Wait a while, or switch the model to a Flash-family model.

## Summary: the minimal `.env`

```
GOOGLE_API_KEY=(the AI Studio key)
# If LESSON_MODEL and CHAT_MODEL are not written, the defaults in backend/app/config.py (gemini-3.8-flash and gemini-3.5-flash-lite) are used.
# When you do write them, first check which model names are available in AI Studio.
```
