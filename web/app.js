const STORAGE_KEY = "ytblock.settings.v1";

const els = {
  apiBase: document.getElementById("apiBase"),
  device: document.getElementById("device"),
  token: document.getElementById("token"),
  roleBadge: document.getElementById("roleBadge"),
  taskStatus: document.getElementById("taskStatus"),
  taskDescBox: document.getElementById("taskDescBox"),
  taskDesc: document.getElementById("taskDesc"),
  extraDomains: document.getElementById("extraDomains"),
  submissionNote: document.getElementById("submissionNote"),
  domains: document.getElementById("domains"),
  out: document.getElementById("out"),
};

const state = { role: "parent" };

function loadSettings() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const s = JSON.parse(raw);
    els.apiBase.value = s.apiBase || "";
    els.device.value = s.device || "my-windows-pc";
    els.token.value = s.token || "";
    state.role = s.role || "parent";
  } catch (_) {}
}

function saveSettings() {
  const s = {
    apiBase: els.apiBase.value.trim(),
    device: els.device.value.trim(),
    token: els.token.value.trim(),
    role: state.role,
  };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
}

function setRole(role) {
  state.role = role === "kid" ? "kid" : "parent";
  els.roleBadge.textContent = state.role;
  document.querySelectorAll("[data-only-role]").forEach((el) => {
    el.hidden = el.dataset.onlyRole !== state.role;
  });
  saveSettings();
  refresh();
}

function baseUrl() {
  const b = els.apiBase.value.trim().replace(/\/+$/, "");
  if (!b) throw new Error("Set the controller URL first");
  return b;
}

async function api(path, method = "GET", body) {
  const token = els.token.value.trim();
  const url = baseUrl() + path;
  const r = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data;
  try { data = await r.json(); }
  catch (_) { data = { status: r.status, text: await r.text() }; }
  els.out.textContent = JSON.stringify(data, null, 2);
  if (!r.ok) throw new Error(JSON.stringify(data));
  return data;
}

function deviceId() {
  const d = els.device.value.trim();
  if (!d) throw new Error("Set the device ID first");
  return encodeURIComponent(d);
}

function linesOf(textarea) {
  return textarea.value.split("\n").map((s) => s.trim()).filter(Boolean);
}

async function refresh() {
  try {
    const res = await api(`/api/device/${deviceId()}/status`);
    const p = res.policy || {};
    els.domains.value = (p.custom_domains || []).join("\n");
    const t = res.task || { status: "none" };
    els.taskStatus.textContent = t.status;
    els.taskStatus.className = "badge " + t.status;
    els.taskDescBox.textContent = t.description
      ? `Task: ${t.description}` + (t.submission_note ? `  — kid note: ${t.submission_note}` : "")
      : "No active task.";
  } catch (_) { /* shown in pre */ }
}

async function blockYouTube(flag) {
  await api(`/api/device/${deviceId()}/policy`, "POST", {
    block_youtube: flag,
    custom_domains: linesOf(els.domains),
  });
  refresh();
}

async function applyDomains() {
  const cur = await api(`/api/device/${deviceId()}/policy`);
  await api(`/api/device/${deviceId()}/policy`, "POST", {
    block_youtube: !!cur?.policy?.block_youtube,
    custom_domains: linesOf(els.domains),
  });
  refresh();
}

async function createTask() {
  const desc = els.taskDesc.value.trim();
  if (!desc) return;
  await api(`/api/device/${deviceId()}/task`, "POST", {
    description: desc,
    extra_domains: linesOf(els.extraDomains),
  });
  els.taskDesc.value = "";
  els.extraDomains.value = "";
  refresh();
}

async function submitTask() {
  await api(`/api/device/${deviceId()}/task/submit`, "POST", {
    note: els.submissionNote.value.trim(),
  });
  els.submissionNote.value = "";
  refresh();
}

async function approveTask() { await api(`/api/device/${deviceId()}/task/approve`, "POST", {}); refresh(); }
async function clearTask() { await api(`/api/device/${deviceId()}/task/clear`, "POST", {}); refresh(); }

document.querySelectorAll("button[data-role]").forEach((b) => {
  b.addEventListener("click", () => setRole(b.dataset.role));
});
document.getElementById("saveBtn").addEventListener("click", () => { saveSettings(); refresh(); });
document.getElementById("refreshBtn").addEventListener("click", refresh);
document.getElementById("blockYtBtn").addEventListener("click", () => blockYouTube(true));
document.getElementById("unblockYtBtn").addEventListener("click", () => blockYouTube(false));
document.getElementById("applyDomainsBtn").addEventListener("click", applyDomains);
document.getElementById("createTaskBtn").addEventListener("click", createTask);
document.getElementById("submitTaskBtn").addEventListener("click", submitTask);
document.getElementById("approveBtn").addEventListener("click", approveTask);
document.getElementById("clearBtn").addEventListener("click", clearTask);

loadSettings();
setRole(state.role);

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  });
}
