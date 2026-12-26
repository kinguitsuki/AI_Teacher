🌐 **English** | [日本語](../production-preparation.md)

# Production Environment Preparation (Up to Deployment)

Scope: this repository's React/Vite frontend, FastAPI backend, Gemini, and the optional HeyGen and MCP. This document covers accounts, configuration, builds, and local verification only; it does not cover publishing or deployment.

## 1. Decide the public architecture

The current `docker-compose.yml` is **for local verification**. It exposes the frontend only on `127.0.0.1:8080`, and nginx proxies `/api/` to `backend:8080`. It assumes everything runs on the same Docker network. For public release, the least disruptive setup is to put an HTTPS reverse proxy in front of this and deliver the frontend and `/api/` to users from the same origin. Decide the TLS certificate, domain, DNS, hosting provider, and the person responsible for monitoring first.

If you place the frontend and the API on different hosts, set `VITE_API_BASE_URL` from `frontend/.env.example` at build time, and set the API's `ALLOWED_ORIGINS` to the frontend's exact HTTPS origin. **The current `frontend/nginx.conf` hard-codes the forwarding target of `/api/` to `backend:8080`.** For a split-host setup, redesign this setting and the reachability between containers before building.

## 2. Prepare accounts and spending limits

1. Prepare a Google AI Studio API key, and check on the account page whether the models used for lessons, conversation, video, and embeddings are available and what their limits are. See `backend/app/config.py` for the default values, and decide on model names that work on a real machine.
2. Set `VIDEO_ENABLED=true` only if you use video, and decide the number of generations and the billing limit. While verifying, keep `VIDEO_ENABLED=false` and try lessons from material first. The in-app `MAX_VIDEOS_PER_DAY` is an additional limit; a limit on the billing side is also needed.
3. Use HeyGen for the production teacher. Prepare the API key, the avatar ID, and, if needed, the voice agent ID. First try the connection with `HEYGEN_SANDBOX=true`, check the behavior and cost of the production avatar, and then switch to `false`.
4. Only if you use MCP integration, the operator prepares the connection-target JSON and credentials. See `backend/mcp-connectors.example.json`, and do not put token values in the JSON.

## 3. Set secrets and environment variables

Copy `backend/.env.example` to `backend/.env` and fill in the following. Do not commit `.env`. In a public environment, pass these to the backend through the hosting provider's secret-management feature, and do not put secrets in the frontend's `VITE_` variables.

```dotenv
GOOGLE_API_KEY=<secret>
HEYGEN_API_KEY=<secret>
HEYGEN_AVATAR_ID=<production avatar ID>
HEYGEN_SANDBOX=false
MOCK_MODE=false
DEMO_ACCESS_CODE=<a sufficiently long random value>
ALLOWED_HOSTS=<public host name>
ALLOWED_ORIGINS=https://<public host name>
LOCAL_ENABLED=false
VIDEO_ENABLED=false
MAX_LESSONS_PER_DAY=50
MAX_AVATAR_SESSIONS_PER_DAY=20
MAX_VIDEOS_PER_DAY=3
MAX_CHATS_PER_DAY=1000
MAX_SPEECH_PER_DAY=2000
RATE_LIMIT_PER_MINUTE=90
TRUSTED_PROXIES=<IP or CIDR of the nginx directly in front of the backend>
ENABLE_DOCS=false
```

For `ALLOWED_HOSTS`, specify only the host name, without scheme or port. Even in a same-origin setup, put the exact HTTPS origin in use into `ALLOWED_ORIGINS`. Decide the values to suit your environment. `DEMO_ACCESS_CODE` is a shared access code, not per-user authentication. If the intended audience is the general public, provide authentication and usage limits in front of the app separately.

In real mode, if `ALLOWED_HOSTS` contains anything other than localhost, the app does not start without `DEMO_ACCESS_CODE`. Only when users are already restricted in front of the app, for example by authentication, can you lift this with `ALLOW_OPEN_ACCESS=true`. The daily limits (`MAX_*_PER_DAY`) return to 0 on restart and count calls, not money. The avatar can be used for up to `MAX_AVATAR_SESSIONS_PER_DAY` × `HEYGEN_MAX_SESSION_SECONDS`, so choose the value to fit your credits. Set limits on the billing side as well.

### Identifying clients (`TRUSTED_PROXIES`)

Rate limiting and the limit on wrong access codes are counted per client IP. `TRUSTED_PROXIES` is empty by default, and `X-Forwarded-For` is not trusted (because anyone can forge it).

**If it is left empty behind nginx or similar, everyone is counted as nginx's IP.** Everyone shares a single rate-limit allowance, and if someone enters a wrong access code 10 times in a minute, everyone, including people with the correct code, is locked out with a 429 for a while.

- Set it to the IP or CIDR (comma-separated) of the **proxy that connects directly to the backend** (in this setup, the frontend's nginx). The app does not start if the format is invalid. Do not include ranges from which users can reach the backend directly (they could then forge their address).
- `frontend/nginx.conf` does not carry over the `X-Forwarded-For` it receives; it overwrites it with `$remote_addr` (the client as seen by nginx).
- **If you put an HTTPS reverse proxy in front of nginx, `$remote_addr` becomes that proxy's IP.** Even with `TRUSTED_PROXIES` set, everyone still counts as the same client. Add the following to nginx's `server` block so that it uses the client address supplied by the front proxy (this assumes the front proxy sets `X-Forwarded-For` correctly; this configuration is not in the repository and has not been verified).

```nginx
set_real_ip_from <IP or CIDR of the front proxy>;
real_ip_header X-Forwarded-For;
real_ip_recursive on;
```

Setting it with Compose:

1. Find the range: `Subnet` in `docker network inspect ai-teacher_default`. The backend publishes no port, so only containers on the same network can connect to it.
2. Pass the value: with `docker-compose.yml` alone, use the host environment variable `TRUSTED_PROXIES`. When layering `docker-compose.real.yml`, use `backend/.env`.
3. The range can change when the network is recreated. To pin it, layer the following file with `-f`. Change the subnet to one that does not overlap other networks on that machine (startup fails if it overlaps, so it is not part of the default setup).

```yaml
# docker-compose.proxy.yml
networks:
  default:
    ipam:
      config:
        - subnet: 10.203.0.0/24
```

**Compose caveat:** `docker-compose.real.yml` overrides `backend.environment` and pins `ALLOWED_HOSTS` to `localhost,127.0.0.1`. This takes precedence over the item of the same name in `backend/.env`, so do not use it as-is for a public domain. In a production Compose override or in the hosting configuration, specify the public host name explicitly. Keep the frontend's published port in `docker-compose.yml` on loopback, and manage public exposure in front of it with HTTPS.

## 4. Check data and the runtime environment

- `CURRICULUM_DB_PATH` is SQLite. The default `.cache` is on tmpfs in Compose and disappears when the container stops. Sample material is re-loaded into an empty DB, but if you use your own material DB, decide where it is persisted and the backup and restore procedure.
- The state of lessons, conversations, generated video, and rate limiting lives mainly in the process or in temporary storage. It is not shared across restarts or among multiple instances. Public verification with the current architecture assumes a single backend instance. Running multiple instances would require designing shared storage and state management.
- The lesson materials that can be uploaded are PDF, Markdown, and Excel (.xlsx), up to about 5 MB. For Excel, text and numbers in tables are read, and you must specify which unit to use for the lesson. Decide your policy on using material that contains names and the like, and how to notify users. Also check how data sent to speech recognition and external AI is handled.
- Serve the screens that use the microphone and HeyGen over HTTPS. Check on a real machine that the browser shows the permission prompt.
- The CSP in `frontend/nginx.conf` allows connection targets fairly broadly. Narrow it once the actual HeyGen/LiveKit connection targets are known (`connect-src` currently allows all of `https:` and `wss:`).

## 5. Local verification before deployment

Run from the repository root, without displaying or committing secrets.

```powershell
cd frontend
npm ci
npm test
npm run build
cd ..\backend
uv sync --frozen
.venv\Scripts\python.exe -m pytest
cd ..
git status --short
```

For a local integration check with real keys set in `backend/.env`, use `docker compose -f docker-compose.yml -f docker-compose.real.yml up -d --build`. This is a localhost configuration, so it does not serve as a verification of the public deployment. After startup, check for `status: ok` and `mock: false` at `http://127.0.0.1:8080/api/health?runtime=production`. A health request without `runtime` returns the demo. In the screen's settings, switch to "Production environment", enter the access code, and go through a material-based lesson, a question, a quiz, and ending the lesson. Also check the HeyGen connection with the production avatar. If you use video, check video generation once as well. After checking, stop with `docker compose -f docker-compose.yml -f docker-compose.real.yml down`.

The screen always starts in the demo environment. Setting the server's `MOCK_MODE=false` alone does not turn the screen's demo usage into production calls. When verifying, also switch the usage mode in the settings.

## 6. Pre-release checklist

- [ ] The domain, HTTPS, authentication in front of the app, responsible people, and incident contacts are decided
- [ ] Secrets and usage limits are set, and `backend/.env` and keys are not included in the repository
- [ ] The public Host/CORS settings and the nginx forwarding target match the architecture
- [ ] `TRUSTED_PROXIES` is set, and different clients are confirmed to be counted separately
- [ ] The policy for single-instance operation or shared state, and the policy for persisting the material DB, are decided
- [ ] Tests and the build pass, and everything from a material-based lesson to a quiz has been checked on a real machine
- [ ] The production HeyGen avatar's connection, audio, and disconnection have been checked
- [ ] We can inform users how material, audio, and external AI data are handled

Related documents: `docs/security-baseline.md`, `docs/accounts-setup.md`, `backend/.env.example`, `frontend/.env.example`.
