🌐 **English** | [日本語](../security-baseline.md)

# Security Baseline (Dependency and Vulnerability Review)

Review date: 2026-10-28
Target stack: Frontend Vite + React (SPA) / Backend Python + FastAPI + Google ADK / HeyGen LiveAvatar / Gemini API (Gemini and Veo)

When adding or updating a dependency, check that it meets this baseline.

---

## 1. Adopted versions (minimums)

| Category | Package | Minimum version | Latest at review time | Rationale |
|---|---|---|---|---|
| Runtime | Python | **3.14.9** (or 3.13.17 / 3.15.1) | 3.15.1 | CVE-2026-19445; the bundled pip addresses eMudhra |
| Runtime | Node.js | **24.22.1** (or 22.23.4 / 26.12.1) | — | October 2026 security releases (Brotli RCE CVE-2026-111497 and 10 fixes in total) |
| Python | pip | **26.2.2** | 26.2.2 | eMudhra intermediate CA key leak |
| Python | certifi | **2026.10.19** | 2026.10.23 | Same as above |
| Python | uv | **0.13.5** | — | Same as above (fixed in 0.13.4; 0.13.5 rejects chains that contain the leaked intermediate keys) |
| Python | google-adk | **2.7.0** (2.6.1–2.6.3 may be unfixed) | 2.13.0 | CVE-2026-79696 (CVSS 10, unauthenticated RCE via `adk web`), CVE-2026-4810 |
| Python | starlette | **1.3.1** | 1.10.0 | CVE-2026-48710 BadHost, CVE-2026-54283, CVE-2026-48818 (Windows UNC SSRF), CVE-2026-48817 |
| Python | python-multipart | **0.0.31** | — | CVE-2026-53539 and others (DoS, parameter smuggling) |
| Python | fastapi | A release that allows starlette 1.3.1 or later | 0.162.0 | No known advisories for fastapi itself |
| Python | google-genai / pydantic / uvicorn | Pin the latest | 2.33.0 / 2.14.1 / 0.54.0 | No known advisories |
| npm | vite | **8.3.7** | 8.3.8 | GHSA-p4f5-76q4-ffq7 (CVE-2026-140097; CRITICAL; affects 8.3.0 to 8.3.6; minimum raised on 2026-12-25), CVE-2026-112942 to CVE-2026-112947 (October), CVE-2026-53571, CVE-2026-39363/39364/39365 |
| npm | react / react-dom | 19.3.x | 19.3.1 | RSC-related vulnerabilities do not apply to an SPA setup (see below) |
| npm | rollup (via vite) | **4.59.0** | — | CVE-2026-27606 (arbitrary file write) |
| npm | esbuild (via vite) | **0.28.1** | — | Arbitrary file read on the dev server on Windows |
| npm | @heygen/liveavatar-web-sdk | Pin the latest | 0.0.19 | No known advisories. However, it is below 1.0, so there is a risk of API changes |
| npm | livekit-client | Pin the latest | 2.23.0 | No known advisories |

> `@heygen/streaming-avatar` is **deprecated**. Use `@heygen/liveavatar-web-sdk`.

---

## 2. Key points per vulnerability and mitigations for this stack

### 2.1 eMudhra (emSign) intermediate CA key leak [affects the development environment; top priority]
- It was found that the private keys of 8 eMudhra intermediate CA certificates can be recovered from the public certificates (disclosed 2026-10-20 to 21). This makes it possible to forge HTTPS certificates.
- **pip has its own certificate bundle, separate from the OS**, so Windows Update does not fix it. Updates are required per venv and per container image.
- The Python `ssl` module's denylist support (CVE-2026-115557) has been merged into the main branch. Whether it has been backported to each release series needs to be confirmed in the official information.
- Mitigation: bring Python, pip, certifi, and uv up to at least the minimum versions above. Recreate venvs with the new Python. Even if a certificate error appears, **do not disable verification**.

### 2.2 Google ADK — CVE-2026-79696 (CVSS 10)
- On a host where `adk web` is running and pytest is installed, code can be executed without authentication. The cause was that code references in YAML agent configuration were guarded with a denylist.
- 2.7.0 changed this to block the entire standard library. However, third-party packages can still be loaded (the maintainers also state that this "only narrows the attack surface").
- Mitigation:
  - `adk web` is for **local development only**. Do not expose it on anything other than `127.0.0.1`. Do not start it in production (Cloud Run).
  - Do not include test dependencies such as pytest in the production image.
  - **Do not load YAML or configuration received from users or external sources as agent definitions.** Define agents in code.

### 2.3 Starlette / FastAPI — BadHost (CVE-2026-48710) and others
- `request.url` is built from the `Host` header, so custom middleware that authorizes based on the path can be bypassed.
- Mitigation:
  - Perform authorization **with `Depends()` / `Security()`, not with path checks in middleware**.
  - If middleware must inspect the path, use `scope["path"]` instead of `request.url.path`.
  - Normalize the Host in front of Cloud Run (with a custom domain, restrict the allowed hosts on the load balancer side).
- Using `StaticFiles` on Windows allows SSRF / NTLM theft via UNC paths (CVE-2026-48818). Serve the frontend from static hosting, not from FastAPI's StaticFiles.

### 2.4 Vite — frequent dev-server vulnerabilities [directly relevant to Windows development machines]
- In 2026 alone, there have been repeated issues such as `server.fs.deny` bypass, arbitrary file read via WebSocket, and command execution in `launch-editor` (Windows).
- For CVE-2026-39364, **large-scale scanning has been observed** that steals `.env` from exposed dev servers (F5 Labs and others).
- Many of them are **Windows-specific** (CVE-2026-53571, CVE-2026-112942/112943, CVE-2026-53632), which applies to this project's development environment.
- Mitigation:
  - vite 8.3.7 or later (8.3.8 adopted). The previous minimum (8.3.3) and adopted version (8.3.4) are affected by GHSA-p4f5-76q4-ffq7 (remote code execution on a dev server exposed to the network; affects 8.3.0 to 8.3.6), so both were raised.
  - **Do not expose the dev server to the network with `--host` or `server.host`** (even if you want to check on a phone on the same Wi-Fi, build and use `vite preview`, or use a tunnel temporarily).
  - In production, serve only the static artifacts from `vite build`. Do not use the dev server in production.
  - Put only values that are safe to publish for the frontend (with the `VITE_` prefix) in `.env`. **Do not put API keys in the frontend's repository directory.**

### 2.5 Next.js / React Server Components (for reference: the rationale for not adopting them)
- Disclosed 2026-10-14: RCE in SVG image optimization (CVE-2026-96889, 9.5), RCE in `use cache` (9.5), DoS in Server Actions (8.2). Fixed versions are 16.4.1 / 15.5.28.
- On the React side, RSC-related (`react-server-dom-*`) vulnerabilities also continue (CVE-2025-55182 RCE 10.0, CVE-2026-23864, CVE-2026-23870 DoS).
- This stack is an SPA, so they do not apply. Confirm in CI that **`react-server-dom-*` is not installed**.

### 2.6 Node.js October 2026 security releases
- 10 fixes (4 High). The most important is an out-of-bounds write in the Brotli decoder (CVE-2026-111497).
- Node.js 20 and earlier are EOL and get no fixes. The local machine is fixed with v24.22.1.
- Node is used only for the frontend build, so it is not part of the production attack surface.

### 2.7 npm / PyPI supply-chain attacks
- In 2026, Shai-Hulud-family worms occurred repeatedly (May; Miasma in June; ChainDrop in August, affecting 400+ keyv-related packages). They steal maintainers' credentials and self-propagate.
- The June attack executed code at install time via `binding.gyp`, not via preinstall/postinstall.
- Mitigation:
  - Always commit the lockfiles (`package-lock.json` / `uv.lock`), and use `npm ci` / `uv sync --frozen` in CI.
  - Keep added dependencies to a minimum. When adding one, avoid versions published only recently (within a few days).
  - Update dependencies not all at once but while reviewing the diffs.
  - Run `npm audit` and `pip-audit` in CI.

---

## 3. Rules for API keys and application design

| Target | Rule |
|---|---|
| Gemini API key (Gemini / Veo) | Keep it **in the backend only**. Do not call the Gemini API directly from the frontend. Use Secret Manager on Cloud Run |
| HeyGen API key | Backend only. Give the frontend only a **short-lived session token** issued by the backend |
| Prompt injection | Do not pass student input (text, voice) as-is to Veo or external tools. Use it only after Gemini has judged that it is within an educational scope |
| Generation cost | Veo / HeyGen are pay-as-you-go. Set rate limits and a per-session generation cap (DoS translates directly into financial damage) |
| Generated content | Avoid depicting real people. Generate historical scenes as crowds, townscapes, and reconstructed imagery |

---

## 4. Current state of the local development environment (addressed 2026-10-28)

| Item | Current state | Verdict | Notes |
|---|---|---|---|
| Node.js | v24.22.1 | OK | — |
| npm | 11.19.1 | OK | — |
| Python | **3.14.9** (official python.org installer) | OK | SHA-256 and the PSF Authenticode signature verified. Launch with `py -3.14`. OpenSSL 3.5.9 |
| pip (3.14) | 26.2.2 (bundled certifi 2026.10.19) | OK | — |
| uv | **0.13.5** (`%USERPROFILE%\.local\bin`) | OK | SHA-256 of the GitHub release verified. 0.13.6 was skipped because it was only just published (10/27) |
| npm | **12.2.1** (previously 11.19.1) | OK | Published 10/15. Meets the requirements of Node 24.22.1 |
| Git | 2.55.0 | Deferred | The latest, 2.56.0, was published 10/26; wait because it is newly published |
| Python 3.11.9 (python.org version) | **Uninstalled** | OK | Package lists saved to `%USERPROFILE%\python311-backup\` (global 88, Educational_Bot 134, tf-cifar10-practice 54) |
| Python 3.11.9 (Microsoft Store version) | **Uninstalled** | OK | First recreated the venvs of `ClinicBI_suzuki_res` / `ClinicBI_ver2` / `LLM_Practice` with 3.14.9, and confirmed they work with tests and imports |
| Venvs that were broken because they referenced 3.11 | `Educational_Bot` / `Kaggle\CASNU2026-Molecule\test01` / `tf-cifar10-practice` | Deleted | Recreate them when needed (package lists are saved in `%USERPROFILE%\python311-backup\`) |

**Note: Python distributed by uv cannot be used.** The python-build-standalone installed by `uv python install` is unsigned, so it is blocked by Smart App Control on Windows 11 (os error 4551). For this reason, the project's uv configuration sets `python-downloads = "never"` and uses the python.org build of 3.14.

---

## 5. Versions actually adopted in the scaffold, and how they are enforced (2026-10-28)

### 5.1 Main locked versions

| Category | Package | Version | Notes |
|---|---|---|---|
| Python | google-adk | 2.12.0 | CVE-2026-79696 fixed. `SequentialAgent` is deprecated, so `Workflow` is used |
| Python | google-genai | 2.30.1 | Has `client.interactions` (Omni video generation) |
| Python | fastapi / starlette | 0.141.1 / 1.8.0 | fastapi is not pinned directly because it conflicts with ADK's dependency range (opentelemetry); it is pinned via `uv.lock` |
| Python | python-multipart / certifi | 0.0.32 / 2026.10.23 | Meets the baseline |
| Python | **authlib** | **1.9.1** | Indirect dependency of ADK. 1.8.0 has **1 Critical and 2 High** issues (JWS/JWT signature verification bypass). The fix was published 10/14 and was blocked by the date restriction, so it was raised as an exception |
| npm | vite / react / typescript / vitest | 8.3.8 / 19.3.0 / 7.0.2 / 5.0.4 | `npm audit`: 0 findings (2026-10-28, with vite 8.3.4). vite was updated to 8.3.8 (published 2026-11-11) on 2026-12-25; an OSV check found no known vulnerabilities |
| npm | @heygen/liveavatar-web-sdk | **0.0.19 (fully pinned)** | A version range would pick up the empty `1.0.x` package from 2025-10 (no dependencies, no publisher record). The actual SDK is `0.0.x` |

### 5.2 Mechanical enforcement

- `backend/pyproject.toml`: `exclude-newer = "2026-10-14T00:00:00Z"` (does not resolve versions published less than 14 days ago).
  Exceptions are listed explicitly in `exclude-newer-package` (certifi and authlib; both because of security fixes).
- `backend/pyproject.toml`: `constraint-dependencies` enforces the minimum versions of starlette / python-multipart / certifi / authlib on indirect dependencies as well.
- `backend/uv.lock` and `frontend/package-lock.json`: pinned with hashes. Docker uses `uv sync --frozen --no-dev`.
- `frontend/.npmrc`: `save-exact`, `ignore-scripts` (do not run install-time scripts), `min-release-age=14`, `engine-strict`.

### 5.3 Cross-check of all dependencies against OSV (54 PyPI + 104 npm)

- Result: **only 1** known vulnerability (after the authlib fix above). `npm audit` reports 0.
- **Accepted risk**: MODERATE in `opentelemetry-api 1.42.1` (GHSA-xcq7-p3pf-p88h, unbounded parsing of `tracestate`).
  - ADK 2.12.0 / 2.13.0 cap it at 1.42.1 / 1.44, so it cannot be raised to the fixed version 1.45.1.
  - It is not reachable in this application: neither ADK nor our own code has any processing that extracts trace context from incoming headers (`extract` / propagator),
    and no packages that instrument HTTP (`opentelemetry-instrumentation-*`) are installed.
  - When to re-check: when updating ADK. If OpenTelemetry HTTP instrumentation is enabled, first upgrade to the fixed version.

### 5.4 Note on this development machine: TLS inspection

- On this PC, **Norton's "Web/Mail Shield" decrypts and inspects HTTPS traffic** (issuer `Norton Web/Mail Shield Root`,
  registered in both the Windows user and machine stores). Traffic to PyPI, npm, and GitHub is also visible through this certificate.
- Impact: the host's pip / npm / uv work because they trust the Windows store, but containers do not trust it and fail with `UnknownIssuer`.
- Handling: **do not disable** certificate verification. In Docker builds, trust it only at build time with `--secret id=extra_ca,src=<root certificate>`
  (confirmed that it is not included in the final image).
- Note: the lockfile hashes were obtained through this path at the first resolution. Subsequent `npm ci` / `uv sync --frozen` can detect tampering by hash.

## 6. Sources
- Next.js: article by the tech outlet "Into the Program", 2026-10-17 (originally based on the official Next.js advisory and the 16.4.1 release notes)
- Vite: GitHub Advisory Database <https://github.com/advisories?query=ecosystem%3Anpm+vite>, <https://github.com/advisories/GHSA-v2wj-q39q-566r>, <https://advisories.gitlab.com/npm/vite/CVE-2026-53571/>, <https://www.f5.com/labs/articles/cloud-takeover-mass-scanning-for-exposed-vite-endpoints-cve-2026-39364>
- Python: <https://www.python.org/downloads/release/python-3148/>, <https://rocket-boys.co.jp/security-measures-lab/python_emsign_emudhra_emergency_releases_cve_2026_115557_20261025/>
- eMudhra: <https://gihyo.jp/article/2026/10/emudhra-ca-key-compromise-dev-tools-fixes>
- Google ADK: <https://forsmile.jp/en/articles/google-adk-python-cve-2026-79696-code-injection-20260909>, <https://advisories.gitlab.com/pypi/google-adk/CVE-2026-4810/>
- Starlette: <https://badhost.org/>, GitHub Advisory Database (starlette / python-multipart)
- React: <https://www.netlify.com/changelog/2026-05-08-react-nextjs-security-vulnerabilities/>, <https://vercel.com/changelog/summary-of-cve-2026-23864>
- Node.js: <https://nodejs.org/en/blog/vulnerability/october-2026-security-releases>
- npm supply chain: <https://www.elastic.co/security-labs/shai-hulud-chaindrop-npm-supply-chain>, <https://snyk.io/blog/node-gyp-supply-chain-compromise-self-propagating-npm-worm-binding-gyp/>
- Latest versions: PyPI / npm registries (retrieved 2026-10-28)

## 7. Design decisions for uploads (lesson scenarios) (2026-10-29)

These are the findings and decisions made when accepting lesson scenarios (PDF / text) from schools and educational institutions for "original lessons".

### Do not add a PDF parsing library
- The candidate **pypdf** has had vulnerabilities published in OSV almost every month in 2026 — "long-running processing", "memory exhaustion", and "infinite loop" triggered by crafted PDFs
  (mostly MODERATE; HIGH ones were fixed in 6.14.1 / 6.18.0 / 6.21.2).
- The fix for the latest HIGH (GHSA-6c7f-9265-g8fw, long-running processing) is in **6.21.2 (published 2026-10-21)**. Versions that meet this project's
  "published at least 14 days ago" criterion still contain this HIGH. Even if we broke the criterion and installed the latest version, vulnerabilities of the same kind
  are likely to keep appearing.
- Parsing an untrusted PDF at the upload entry point is itself a DoS surface.
- → **The server does not parse PDFs.** It checks only the first few bytes and the size, and passes the file as an attachment to Gemini's native PDF reading
  (no added dependencies, and it also fits the policy of "centering on Google AI"). Markdown (.md) is read by our own code.
- **Only PDF and .md** are accepted (narrowed on 2026-10-29 by dropping images and .txt). This reduces entry points and also the surface that handles images (per-format detection, attaching to Gemini). Paper lesson plans and answer sheets are to be provided as PDF. Files whose extension and content disagree (such as a `.md` whose content is a PDF) are rejected.

### Safeguards on receipt
- The type is determined from the content (file name and Content-Type are not trusted). The limits are 5MB / 20,000 characters.
- Multipart parsing (writing to temporary files) proceeds before the route's handler runs, so `BodyLimitMiddleware` (applied to every route) looks at both
  the declared size (Content-Length) and the size actually received, and cuts the request off midway.
  The limit is 5MB plus multipart overhead for the upload route, and 512KB for all other routes (JSON). nginx is set to 6MB.
- The scenario is "data". It is wrapped in `<scenario>`, with an explicit statement that it cannot change the safety rules or the output format. The output is validated as before.
- Nothing is stored. Once the lesson has been created, it is discarded from memory and from the ADK session (`forget=True`).
- On the public demo, always set an access code (`DEMO_ACCESS_CODE`) (uploads translate directly into Gemini costs).
  In real mode, if `ALLOWED_HOSTS` contains anything other than localhost, the app does not start without it (exception: `ALLOW_OPEN_ACCESS=true`).
- Wrong access codes and admin tokens are limited to 10 per minute per client (`ACCESS_CODE_FAILURES_PER_MINUTE`). Once the limit is reached, even the correct value gets a 429.

### Not yet addressed (issues if we build it)
- Accounts per school / institution, and storage, sharing, and version management of scenarios.
- Handling of personal information contained in PDFs (a notice to users is shown on the screen).

## 8. Design decisions for MCP integration (2026-10-29)

These are the findings and decisions made when using materials from external learning services (MCP servers) as lesson material in the "MCP integration" feature.

### SDK (`mcp`)
- Adopted: **`mcp==2.3.0`** (published 2026-10-02. The latest transitive dependency is `truststore` 0.10.5 = 2026-10-12; all are at least 14 days old).
- In 2026-10, multiple vulnerabilities in the Python SDK were published (fixed in 1.30.0 / **2.2.0**). The following two relate directly to this feature:
  - **CVE-2026-116685**: the HTTP client follows redirects to a different origin, **leaking authentication headers and the request body**. This is important because this feature sends a Bearer token. 2.2.0 follows redirects only within the same origin.
  - **CVE-2026-116686**: the client fetches the `$ref` URL specified by the server (SSRF). Fixed in 2.2.0.
  - Others: token audience validation on the server side (116684), and sessions that never expire (59951). This app uses MCP only as a **client** (the demo server runs in-process).
- → **Do not use anything below 2.2.0.** Keep it fully pinned (`==`). When updating, choose a version that was published at least 14 days ago.
- With this version, the `Client` default (`auto`: tries the newer method first) failed with a dropped connection against a local MCP server.
  The traditional initialization procedure (`legacy`) succeeded, so try them in the order **`legacy` → if that fails, `auto`**.

### Connection targets and calls
- **The connection targets are only those the operator writes in the configuration file.** There is no path for passing a URL from the screen (students) (SSRF prevention).
  The configuration is validated at startup (`https` only; `http` is allowed only for development `localhost`; no credentials in the URL; the shapes of id, environment variable name, and tool name are restricted).
- **Only one tool is called: the configured search tool.** Instructions inside the returned text cannot cause other tools to be called (the model is not allowed to choose tools).
- The token is not written in the configuration file; only the **name of an environment variable** is. The value is not shown in logs or on screen. The name is also not shown in the message used when it is unset.
- A connection is opened and closed for each search (stateless). It times out at 20 seconds. The session-termination notification (DELETE) on close is not sent
  (some servers take 5 seconds if we wait for it. A search happens only once, and the session is left to expire on the server side).
- Search and lesson creation are protected by the access code and rate limiting (because they translate directly into external communication and Gemini costs).

### Handling of returned data
- External data is not trusted: it is truncated to a title of 80 characters, a body of 3,000 characters, and 8 items, and control characters are removed. It is placed in `<materials>` with an explicit statement that it is "not instructions" (same as existing teaching materials).
- Only the title and a summary (160 characters) are shown on screen. The body is held by `MaterialShelf` (in memory, 15 minutes, up to 400 items), and **a lesson is created from a "result ID"**.
  There is no path for sending a body from the screen (sending one returns 422). Text written by a student cannot get mixed into a lesson as material.
- The safety filter (`looks_unsafe`) is applied to the search query, the title, and the body.
- Failures of the integration target (connection, timeout, protocol violation) are recorded only in the log with details, and the screen shows a fixed message (502).

### Not yet addressed (issues if we build it)
- **Real services** (Studysapuri, Benesse, etc.). No official MCP server was found. Each company's offering, contract, and terms of use would need to be checked.
- Integration targets that use OAuth authentication (currently only Bearer tokens). Tools other than search (such as fetching materials). Per-target usage limits.
