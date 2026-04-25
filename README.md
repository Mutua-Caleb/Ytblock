# Remote Site Blocker (Android → Windows, different networks)

This project gives you a **remote block/unblock control plane**:

- A small **controller server** (run on any public VPS, Railway, Render, Fly.io, etc.)
- A **Windows agent** that runs on your PC and polls for commands
- A mobile-friendly **web UI** you can open from Android to block/unblock YouTube or any site

> ⚠️ This is for systems you own/administer. The Windows agent must run with Administrator rights to edit the hosts file.

## How it works

1. You open `/ui` on your phone and press **Block YouTube**, **Unblock YouTube**, or set custom domains.
2. The controller stores a desired policy per device.
3. Your Windows agent (running in background) polls the controller every few seconds.
4. If policy changed, the agent updates `C:\Windows\System32\drivers\etc\hosts` and flushes DNS.

Because both phone and PC talk to the same remote controller over HTTPS, they can be on different networks.

---

## Features

- Prebuilt YouTube blocklist (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`, `youtube-nocookie.com`)
- Arbitrary custom domains
- Per-device auth token
- Idempotent hosts-file management with managed marker block
- Lightweight API + UI in FastAPI

---

## 1) Run controller server

### Requirements

- Python 3.11+

### Install

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Start

```bash
uvicorn server.main:app --host 0.0.0.0 --port 8000
```

Env vars:

- `CONTROL_TOKEN` (required): secret used by UI/API and agent
- `STATE_FILE` (optional, default `./state.json`)

Example:

```bash
CONTROL_TOKEN='super-secret-token' uvicorn server.main:app --host 0.0.0.0 --port 8000
```

Open UI:

- `http://<server-host>:8000/ui`

---

## 2) Run Windows agent

### Requirements

- Python 3.11+
- Run terminal as Administrator

### Install

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Start agent

```powershell
$env:CONTROL_URL = "https://your-controller.example.com"
$env:CONTROL_TOKEN = "super-secret-token"
$env:DEVICE_ID = "my-windows-pc"
py -m agent.windows_agent
```

Optional env:

- `POLL_INTERVAL` (default: `5` seconds)

---

## API quick reference

Auth header for protected routes:

```http
Authorization: Bearer <CONTROL_TOKEN>
```

- `POST /api/device/{device_id}/policy` set policy
- `GET /api/device/{device_id}/policy` get policy
- `GET /api/device/{device_id}/next` agent poll for latest policy

Policy JSON:

```json
{
  "block_youtube": true,
  "custom_domains": ["instagram.com", "www.instagram.com"]
}
```

---

## Android usage

1. Deploy controller publicly with HTTPS.
2. On Android browser, open `https://<controller>/ui?device_id=my-windows-pc&token=super-secret-token`.
3. Use buttons/forms to push policy updates.

Tip: save the URL to home screen.

---

## Security notes

- Use a strong random token and HTTPS only.
- Treat UI URL with token as sensitive.
- You can place this behind your own auth proxy (Cloudflare Access, Authelia, etc.).

---

## Future upgrades

- Background Windows service (NSSM / pywin32 service)
- JWT device registration
- Multiple device management dashboard
- Optional DNS/firewall-based blocking
