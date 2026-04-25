from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, List

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field


CONTROL_TOKEN = os.getenv("CONTROL_TOKEN", "")
STATE_FILE = Path(os.getenv("STATE_FILE", "./state.json"))

app = FastAPI(title="Remote Site Blocker Controller")
_lock = threading.Lock()


class Policy(BaseModel):
    block_youtube: bool = False
    custom_domains: List[str] = Field(default_factory=list)


class DeviceState(BaseModel):
    policy: Policy = Field(default_factory=Policy)


class State(BaseModel):
    devices: Dict[str, DeviceState] = Field(default_factory=dict)


def _load_state() -> State:
    if not STATE_FILE.exists():
        return State()
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return State(**data)


def _save_state(state: State) -> None:
    STATE_FILE.write_text(state.model_dump_json(indent=2), encoding="utf-8")


def _require_token(authorization: str | None = Header(default=None)) -> None:
    if not CONTROL_TOKEN:
        raise HTTPException(status_code=500, detail="CONTROL_TOKEN not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != CONTROL_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid token")


def _normalized_policy(policy: Policy) -> Policy:
    normalized = []
    for domain in policy.custom_domains:
        d = domain.strip().lower()
        if d and d not in normalized:
            normalized.append(d)
    return Policy(block_youtube=policy.block_youtube, custom_domains=normalized)


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/device/{device_id}/policy", dependencies=[Depends(_require_token)])
def get_policy(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        return device.model_dump()


@app.post("/api/device/{device_id}/policy", dependencies=[Depends(_require_token)])
def set_policy(device_id: str, policy: Policy) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        device.policy = _normalized_policy(policy)
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id, "policy": device.policy.model_dump()}


@app.get("/api/device/{device_id}/next", dependencies=[Depends(_require_token)])
def get_next(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        return {"device_id": device_id, "policy": device.policy.model_dump()}


@app.get("/ui", response_class=HTMLResponse)
def ui(
    device_id: str = Query("my-windows-pc"),
    token: str = Query(""),
) -> str:
    escaped_device = device_id.replace("\"", "")
    escaped_token = token.replace("\"", "")
    return f"""
<!doctype html>
<html>
<head>
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>Remote Site Blocker</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 16px; max-width: 640px; }}
    input, textarea, button {{ width: 100%; margin: 6px 0; padding: 10px; font-size: 16px; }}
    .row {{ display:flex; gap:8px; }}
    .row button {{ width: 50%; }}
    pre {{ background:#f3f3f3; padding:12px; white-space:pre-wrap; }}
  </style>
</head>
<body>
  <h2>Remote Site Blocker</h2>
  <label>Device ID</label>
  <input id=\"device\" value=\"{escaped_device}\" />
  <label>Token</label>
  <input id=\"token\" value=\"{escaped_token}\" />

  <div class=\"row\">
    <button onclick=\"setYouTube(true)\">Block YouTube</button>
    <button onclick=\"setYouTube(false)\">Unblock YouTube</button>
  </div>

  <label>Custom domains (one per line)</label>
  <textarea id=\"domains\" rows=\"8\" placeholder=\"instagram.com\nwww.instagram.com\"></textarea>

  <button onclick=\"pushCustom()\">Apply Custom Domain List</button>
  <button onclick=\"loadCurrent()\">Refresh Current Policy</button>

  <pre id=\"out\"></pre>

<script>
async function api(path, method, body) {{
  const token = document.getElementById('token').value.trim();
  const r = await fetch(path, {{
    method,
    headers: {{
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${{token}}`
    }},
    body: body ? JSON.stringify(body) : undefined
  }});
  const data = await r.json();
  document.getElementById('out').textContent = JSON.stringify(data, null, 2);
  return data;
}}

function currentDomains() {{
  return document.getElementById('domains').value
    .split('\n')
    .map(x => x.trim())
    .filter(Boolean);
}}

async function setYouTube(flag) {{
  const device = document.getElementById('device').value.trim();
  await api(`/api/device/${{encodeURIComponent(device)}}/policy`, 'POST', {{
    block_youtube: flag,
    custom_domains: currentDomains()
  }});
}}

async function pushCustom() {{
  const device = document.getElementById('device').value.trim();
  const current = await api(`/api/device/${{encodeURIComponent(device)}}/policy`, 'GET');
  await api(`/api/device/${{encodeURIComponent(device)}}/policy`, 'POST', {{
    block_youtube: !!current?.policy?.block_youtube,
    custom_domains: currentDomains()
  }});
}}

async function loadCurrent() {{
  const device = document.getElementById('device').value.trim();
  const res = await api(`/api/device/${{encodeURIComponent(device)}}/policy`, 'GET');
  const domains = (res?.policy?.custom_domains || []).join('\n');
  document.getElementById('domains').value = domains;
}}
</script>
</body>
</html>
"""
