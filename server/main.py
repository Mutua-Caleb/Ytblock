from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Dict, List, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field


CONTROL_TOKEN = os.getenv("CONTROL_TOKEN", "")
KID_TOKEN = os.getenv("KID_TOKEN", "")
STATE_FILE = Path(os.getenv("STATE_FILE", "./state.json"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

DEFAULT_KID_BLOCKLIST = [
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "youtu.be", "www.youtu.be",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
    "instagram.com", "www.instagram.com",
    "tiktok.com", "www.tiktok.com",
    "facebook.com", "www.facebook.com", "m.facebook.com",
    "snapchat.com", "www.snapchat.com",
    "twitter.com", "www.twitter.com", "x.com", "www.x.com",
    "reddit.com", "www.reddit.com",
]

TaskStatus = Literal["none", "pending", "submitted", "approved"]

app = FastAPI(title="Remote Site Blocker Controller")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
_lock = threading.Lock()


class Policy(BaseModel):
    block_youtube: bool = False
    custom_domains: List[str] = Field(default_factory=list)


class Task(BaseModel):
    description: str = ""
    status: TaskStatus = "none"
    created_at: float = 0.0
    submitted_at: float = 0.0
    approved_at: float = 0.0
    submission_note: str = ""


class DeviceState(BaseModel):
    policy: Policy = Field(default_factory=Policy)
    task: Task = Field(default_factory=Task)


class State(BaseModel):
    devices: Dict[str, DeviceState] = Field(default_factory=dict)


class TaskCreate(BaseModel):
    description: str
    extra_domains: List[str] = Field(default_factory=list)


class TaskSubmit(BaseModel):
    note: str = ""


def _load_state() -> State:
    if not STATE_FILE.exists():
        return State()
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return State(**data)


def _save_state(state: State) -> None:
    STATE_FILE.write_text(state.model_dump_json(indent=2), encoding="utf-8")


def _require_token(authorization: Optional[str] = Header(default=None)) -> None:
    if not CONTROL_TOKEN:
        raise HTTPException(status_code=500, detail="CONTROL_TOKEN not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != CONTROL_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid token")


def _require_kid_or_parent(authorization: Optional[str] = Header(default=None)) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token == CONTROL_TOKEN and CONTROL_TOKEN:
        return
    if KID_TOKEN and token == KID_TOKEN:
        return
    raise HTTPException(status_code=403, detail="Invalid token")


def _normalized_domains(domains: List[str]) -> List[str]:
    out: List[str] = []
    for d in domains:
        s = (d or "").strip().lower()
        if s and s not in out:
            out.append(s)
    return out


def _effective_domains(device: DeviceState) -> List[str]:
    target: List[str] = []
    if device.task.status in ("pending", "submitted"):
        for d in DEFAULT_KID_BLOCKLIST:
            if d not in target:
                target.append(d)
    if device.policy.block_youtube:
        for d in DEFAULT_KID_BLOCKLIST[:7]:
            if d not in target:
                target.append(d)
    for d in device.policy.custom_domains:
        if d not in target:
            target.append(d)
    return target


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
        device.policy = Policy(
            block_youtube=policy.block_youtube,
            custom_domains=_normalized_domains(policy.custom_domains),
        )
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id, "policy": device.policy.model_dump()}


@app.post("/api/device/{device_id}/task", dependencies=[Depends(_require_token)])
def create_task(device_id: str, body: TaskCreate) -> dict:
    description = (body.description or "").strip()
    if not description:
        raise HTTPException(status_code=400, detail="description required")
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        device.task = Task(
            description=description,
            status="pending",
            created_at=time.time(),
        )
        if body.extra_domains:
            merged = list(device.policy.custom_domains)
            for d in _normalized_domains(body.extra_domains):
                if d not in merged:
                    merged.append(d)
            device.policy.custom_domains = merged
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id, "device": device.model_dump()}


@app.post("/api/device/{device_id}/task/submit", dependencies=[Depends(_require_kid_or_parent)])
def submit_task(device_id: str, body: TaskSubmit) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        if device.task.status != "pending":
            raise HTTPException(status_code=400, detail=f"task not pending (status={device.task.status})")
        device.task.status = "submitted"
        device.task.submitted_at = time.time()
        device.task.submission_note = (body.note or "").strip()
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id, "task": device.task.model_dump()}


@app.post("/api/device/{device_id}/task/approve", dependencies=[Depends(_require_token)])
def approve_task(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        if device.task.status not in ("submitted", "pending"):
            raise HTTPException(status_code=400, detail=f"no task to approve (status={device.task.status})")
        device.task.status = "approved"
        device.task.approved_at = time.time()
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id, "task": device.task.model_dump()}


@app.post("/api/device/{device_id}/task/clear", dependencies=[Depends(_require_token)])
def clear_task(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        device.task = Task()
        state.devices[device_id] = device
        _save_state(state)
        return {"ok": True, "device_id": device_id}


@app.get("/api/device/{device_id}/status", dependencies=[Depends(_require_kid_or_parent)])
def get_status(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        return {
            "device_id": device_id,
            "policy": device.policy.model_dump(),
            "task": device.task.model_dump(),
            "effective_domains": _effective_domains(device),
        }


@app.get("/api/device/{device_id}/next", dependencies=[Depends(_require_token)])
def get_next(device_id: str) -> dict:
    with _lock:
        state = _load_state()
        device = state.devices.get(device_id, DeviceState())
        return {
            "device_id": device_id,
            "policy": device.policy.model_dump(),
            "task": device.task.model_dump(),
            "effective_domains": _effective_domains(device),
        }


@app.get("/ui", response_class=HTMLResponse)
def ui(
    device_id: str = Query("my-windows-pc"),
    token: str = Query(""),
    role: str = Query("parent"),
) -> str:
    d = device_id.replace('"', "")
    t = token.replace('"', "")
    r = "kid" if role == "kid" else "parent"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Remote Site Blocker</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 0; padding: 16px; max-width: 640px; background:#f7f7fb; color:#1b1b1f; }}
    h2 {{ margin-top: 0; }}
    label {{ display:block; font-weight:600; margin-top:10px; }}
    input, textarea, button, select {{ width: 100%; box-sizing:border-box; margin: 6px 0; padding: 10px; font-size: 16px; border-radius:8px; border:1px solid #d0d3da; }}
    button {{ background:#2d6cdf; color:white; border:none; cursor:pointer; }}
    button.secondary {{ background:#5b6171; }}
    button.danger {{ background:#c53030; }}
    button.success {{ background:#2f855a; }}
    .row {{ display:flex; gap:8px; }}
    .row > * {{ flex:1; }}
    .card {{ background:white; border:1px solid #e3e6ec; border-radius:12px; padding:14px; margin: 12px 0; }}
    .badge {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:12px; background:#eee; }}
    .badge.pending {{ background:#fef3c7; color:#92400e; }}
    .badge.submitted {{ background:#dbeafe; color:#1e40af; }}
    .badge.approved {{ background:#d1fae5; color:#065f46; }}
    pre {{ background:#1b1b1f; color:#dde; padding:12px; border-radius:8px; white-space:pre-wrap; font-size:12px; }}
    .muted {{ color:#666; font-size:13px; }}
  </style>
</head>
<body>
  <h2>Remote Site Blocker <span class="badge" id="roleBadge">{r}</span></h2>

  <div class="card">
    <label>Device ID</label>
    <input id="device" value="{d}" />
    <label>Token (parent or kid)</label>
    <input id="token" value="{t}" type="password" />
    <div class="row">
      <button onclick="setRole('parent')" class="secondary">Parent view</button>
      <button onclick="setRole('kid')" class="secondary">Kid view</button>
    </div>
  </div>

  <div class="card" id="taskCard">
    <h3>Task <span id="taskStatus" class="badge">none</span></h3>
    <div id="taskDescBox" class="muted">No active task.</div>

    <div id="parentTaskControls">
      <label>New task description</label>
      <input id="taskDesc" placeholder="e.g. Finish math homework, clean room" />
      <label>Extra domains to block while task is pending (one per line)</label>
      <textarea id="extraDomains" rows="3" placeholder="instagram.com"></textarea>
      <button onclick="createTask()">Set task &amp; block sites</button>
      <div class="row">
        <button class="success" onclick="approveTask()">Approve task</button>
        <button class="danger" onclick="clearTask()">Clear task</button>
      </div>
    </div>

    <div id="kidTaskControls" style="display:none;">
      <label>Tell parent how you finished it</label>
      <textarea id="submissionNote" rows="3" placeholder="e.g. Homework page 24 done, room photo sent"></textarea>
      <button class="success" onclick="submitTask()">I finished — submit for approval</button>
    </div>
  </div>

  <div class="card" id="policyCard">
    <h3>Manual blocking</h3>
    <div class="row">
      <button onclick="setYouTube(true)">Block YouTube</button>
      <button onclick="setYouTube(false)" class="secondary">Unblock YouTube</button>
    </div>
    <label>Custom domains (one per line)</label>
    <textarea id="domains" rows="6" placeholder="instagram.com"></textarea>
    <button onclick="pushCustom()">Apply custom list</button>
    <button onclick="loadCurrent()" class="secondary">Refresh</button>
  </div>

  <div class="card">
    <h3>Status</h3>
    <pre id="out">(no data)</pre>
  </div>

<script>
const ROLE = {{value: "{r}"}};
function setRole(role) {{
  ROLE.value = role;
  document.getElementById('roleBadge').textContent = role;
  document.getElementById('parentTaskControls').style.display = role === 'parent' ? '' : 'none';
  document.getElementById('kidTaskControls').style.display = role === 'kid' ? '' : 'none';
  document.getElementById('policyCard').style.display = role === 'parent' ? '' : 'none';
  loadCurrent();
}}

async function api(path, method, body) {{
  const token = document.getElementById('token').value.trim();
  const r = await fetch(path, {{
    method,
    headers: {{ 'Content-Type': 'application/json', 'Authorization': `Bearer ${{token}}` }},
    body: body ? JSON.stringify(body) : undefined
  }});
  let data;
  try {{ data = await r.json(); }} catch(_) {{ data = {{ status: r.status, text: await r.text() }}; }}
  document.getElementById('out').textContent = JSON.stringify(data, null, 2);
  if (!r.ok) throw new Error(JSON.stringify(data));
  return data;
}}

function deviceId() {{ return document.getElementById('device').value.trim(); }}

function currentDomains() {{
  return document.getElementById('domains').value.split('\\n').map(x=>x.trim()).filter(Boolean);
}}
function extraDomains() {{
  return document.getElementById('extraDomains').value.split('\\n').map(x=>x.trim()).filter(Boolean);
}}

async function setYouTube(flag) {{
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/policy`, 'POST', {{
    block_youtube: flag, custom_domains: currentDomains()
  }});
  loadCurrent();
}}
async function pushCustom() {{
  const cur = await api(`/api/device/${{encodeURIComponent(deviceId())}}/policy`, 'GET');
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/policy`, 'POST', {{
    block_youtube: !!cur?.policy?.block_youtube, custom_domains: currentDomains()
  }});
  loadCurrent();
}}
async function createTask() {{
  const desc = document.getElementById('taskDesc').value.trim();
  if (!desc) return;
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/task`, 'POST', {{
    description: desc, extra_domains: extraDomains()
  }});
  document.getElementById('taskDesc').value = '';
  document.getElementById('extraDomains').value = '';
  loadCurrent();
}}
async function submitTask() {{
  const note = document.getElementById('submissionNote').value.trim();
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/task/submit`, 'POST', {{ note }});
  document.getElementById('submissionNote').value = '';
  loadCurrent();
}}
async function approveTask() {{
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/task/approve`, 'POST', {{}});
  loadCurrent();
}}
async function clearTask() {{
  await api(`/api/device/${{encodeURIComponent(deviceId())}}/task/clear`, 'POST', {{}});
  loadCurrent();
}}

async function loadCurrent() {{
  try {{
    const res = await api(`/api/device/${{encodeURIComponent(deviceId())}}/status`, 'GET');
    const p = res?.policy || {{}};
    document.getElementById('domains').value = (p.custom_domains || []).join('\\n');
    const t = res?.task || {{ status: 'none' }};
    const badge = document.getElementById('taskStatus');
    badge.textContent = t.status;
    badge.className = 'badge ' + t.status;
    document.getElementById('taskDescBox').textContent = t.description
      ? `Task: ${{t.description}}` + (t.submission_note ? `  — kid note: ${{t.submission_note}}` : '')
      : 'No active task.';
  }} catch (e) {{ /* shown in pre */ }}
}}

setRole(ROLE.value);
</script>
</body>
</html>
"""
