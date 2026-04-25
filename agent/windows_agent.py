from __future__ import annotations

import ctypes
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import requests

YOUTUBE_DOMAINS = [
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
]

HOSTS_PATH = Path(r"C:\Windows\System32\drivers\etc\hosts")
START_MARKER = "# >>> REMOTE_SITE_BLOCKER_MANAGED >>>"
END_MARKER = "# <<< REMOTE_SITE_BLOCKER_MANAGED <<<"


@dataclass
class Config:
    control_url: str
    token: str
    device_id: str
    poll_interval: int = 5


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def blocked_lines(domains: list[str]) -> list[str]:
    lines = []
    for d in domains:
        d = d.strip().lower()
        if not d:
            continue
        lines.append(f"127.0.0.1 {d}")
        lines.append(f"::1 {d}")
    return lines


def apply_hosts_policy(domains: list[str]) -> None:
    existing = HOSTS_PATH.read_text(encoding="utf-8", errors="ignore")
    start = existing.find(START_MARKER)
    end = existing.find(END_MARKER)

    if start != -1 and end != -1 and end > start:
        end += len(END_MARKER)
        without_block = (existing[:start] + existing[end:]).strip() + "\n"
    else:
        without_block = existing.rstrip() + "\n"

    lines = blocked_lines(domains)
    managed = START_MARKER + "\n"
    managed += "\n".join(lines) + ("\n" if lines else "")
    managed += END_MARKER + "\n"

    new_content = without_block.rstrip() + "\n\n" + managed
    HOSTS_PATH.write_text(new_content, encoding="utf-8")

    subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, check=False)


def fetch_policy(cfg: Config) -> dict:
    url = f"{cfg.control_url.rstrip('/')}/api/device/{cfg.device_id}/next"
    r = requests.get(
        url,
        headers={"Authorization": f"Bearer {cfg.token}"},
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("policy", {})


def run() -> None:
    cfg = Config(
        control_url=os.environ["CONTROL_URL"],
        token=os.environ["CONTROL_TOKEN"],
        device_id=os.environ.get("DEVICE_ID", "my-windows-pc"),
        poll_interval=int(os.environ.get("POLL_INTERVAL", "5")),
    )

    if os.name != "nt":
        raise RuntimeError("This agent is Windows-only")

    if not is_admin():
        raise RuntimeError("Run as Administrator so hosts file can be edited")

    print(f"[agent] started for device={cfg.device_id} polling every {cfg.poll_interval}s")

    last_applied: tuple[bool, tuple[str, ...]] | None = None

    while True:
        try:
            p = fetch_policy(cfg)
            block_youtube = bool(p.get("block_youtube", False))
            custom_domains = [str(x).strip().lower() for x in p.get("custom_domains", []) if str(x).strip()]

            target = set(custom_domains)
            if block_youtube:
                target.update(YOUTUBE_DOMAINS)

            signature = (block_youtube, tuple(sorted(target)))
            if signature != last_applied:
                apply_hosts_policy(sorted(target))
                last_applied = signature
                print(f"[agent] applied policy: youtube={block_youtube}, domains={sorted(target)}")

        except Exception as exc:
            print(f"[agent] error: {exc}")

        time.sleep(cfg.poll_interval)


if __name__ == "__main__":
    run()
