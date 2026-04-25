# Remote Site Blocker (Android → Windows, different networks)

A small **parental control plane** that blocks social media on your kid's
Windows PC until they finish a task you set, and lets you control everything
from your Android phone over any network.

Three pieces:

1. **Controller server** — a tiny FastAPI app (run on Render / Railway / Fly /
   any VPS). Stores policy + tasks per device.
2. **Windows agent** — runs on the kid's PC, polls the controller every few
   seconds, and edits `C:\Windows\System32\drivers\etc\hosts`. Auto-starts at
   boot via a scheduled task running as `SYSTEM`.
3. **PWA** in `web/` — a static, mobile-friendly app you can host on **Netlify**
   and add to your Android home screen. It talks to the controller over HTTPS
   so the phone and PC don't need to be on the same network.

> Use only on systems you own/administer. The agent must run with
> Administrator rights so it can edit the hosts file and flush DNS.

---

## How task-gated blocking works

1. **Parent** opens the PWA → enters task description ("Finish homework page 24")
   and optionally extra domains to block while it's pending.
2. Controller marks task `pending` and the agent immediately blocks YouTube +
   the default kid-blocklist (Instagram, TikTok, X, Reddit, Facebook, Snapchat).
3. **Kid** opens the PWA in *kid mode* with a separate `KID_TOKEN`, taps
   *I finished — submit*, and adds a note. Status flips to `submitted`.
4. **Parent** taps *Approve*. Status flips to `approved`, agent unblocks within
   `POLL_INTERVAL` seconds.
5. *Clear* wipes the task without approving (e.g. cancelled).

The kid token can only submit a task — it can't unblock anything on its own.

---

## 1) Run the controller

### Local

```bash
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

CONTROL_TOKEN='parent-secret' \
KID_TOKEN='kid-secret' \
CORS_ORIGINS='https://your-pwa.netlify.app' \
uvicorn server.main:app --host 0.0.0.0 --port 8000
```

### Hosting (so phone + PC reach it from any network)

Deploy to any host that runs Python with HTTPS. Easiest free-tier options:

- **Render** — Build: `pip install -r requirements.txt`, Start:
  `uvicorn server.main:app --host 0.0.0.0 --port $PORT`
- **Railway** / **Fly.io** — same idea, set the env vars below.

Required env vars:

| Var             | Required | Purpose                                            |
|-----------------|----------|----------------------------------------------------|
| `CONTROL_TOKEN` | yes      | Parent token (full control)                        |
| `KID_TOKEN`     | optional | Kid-only token (can submit a task only)            |
| `CORS_ORIGINS`  | optional | Comma-separated origins allowed by the PWA        |
| `STATE_FILE`    | optional | Where to persist state JSON (default `state.json`) |

> Netlify is **static-only** — it won't run the FastAPI controller. Host the
> controller on Render/Railway/Fly and point the PWA at it.

---

## 2) Run the Windows agent

### One-time install

Open **PowerShell as Administrator** in the repo root:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Auto-start at Windows boot (recommended)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_startup.ps1 `
    -ControlUrl   "https://your-controller.example.com" `
    -ControlToken "parent-secret" `
    -DeviceId     "my-windows-pc"
```

This creates a Scheduled Task `YtblockAgent` that runs as `SYSTEM` at every
boot with highest privileges, restarts on failure, and is logged via Task
Scheduler. To remove:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_startup.ps1
```

### Manual run (for testing)

```powershell
$env:CONTROL_URL   = "https://your-controller.example.com"
$env:CONTROL_TOKEN = "parent-secret"
$env:DEVICE_ID     = "my-windows-pc"
py -m agent.windows_agent
```

---

## 3) Deploy the PWA to Netlify

The PWA in `web/` is fully static — no build step.

1. Push this repo to GitHub.
2. In Netlify: **Add new site → Import from Git**.
3. Set **Base directory** to `web` (or set `Publish directory` to `web`).
   The included `web/netlify.toml` handles caching headers and SPA fallback.
4. Open the deployed site on Android, fill in:
   - **Controller URL** — your Render/Railway URL
   - **Device ID** — the same one passed to the agent
   - **Token** — `CONTROL_TOKEN` (parent) or `KID_TOKEN` (kid)
5. Tap the role button (Parent / Kid).
6. Use Chrome's *Add to Home screen* to install as a PWA.

Settings are stored in `localStorage` so you only enter them once.

---

## API quick reference

All endpoints expect `Authorization: Bearer <token>`.

| Method + path                          | Token      | Purpose                                          |
|----------------------------------------|------------|--------------------------------------------------|
| `GET  /health`                         | none       | Health check                                     |
| `GET  /api/device/{id}/status`         | parent/kid | Effective policy + task state                    |
| `GET  /api/device/{id}/policy`         | parent     | Raw policy                                       |
| `POST /api/device/{id}/policy`         | parent     | Set raw policy                                   |
| `POST /api/device/{id}/task`           | parent     | Create task (auto-blocks)                        |
| `POST /api/device/{id}/task/submit`    | parent/kid | Kid marks task done                              |
| `POST /api/device/{id}/task/approve`   | parent     | Approve → unblock                                |
| `POST /api/device/{id}/task/clear`     | parent     | Clear task                                       |
| `GET  /api/device/{id}/next`           | parent     | Agent poll endpoint (returns effective domains)  |

Task object:

```json
{
  "description": "Finish homework page 24",
  "status": "pending | submitted | approved | none",
  "submission_note": "Done, photo sent",
  "created_at": 0, "submitted_at": 0, "approved_at": 0
}
```

---

## Security notes

- Use long random tokens. The kid token must be different from the parent token.
- Always serve the controller over HTTPS.
- Restrict `CORS_ORIGINS` to your Netlify domain in production.
- Anyone with the parent token can fully control the device — treat it like a
  password.
- The hosts-file approach blocks DNS lookups; it doesn't stop a kid who can
  edit the hosts file as Administrator. Combine with a non-admin Windows
  account for the kid for real enforcement.
