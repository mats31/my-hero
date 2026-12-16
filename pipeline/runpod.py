"""Runpod client for the one rented machine this project needs, with a spend guard.

Runpod bills a Pod by the second from the moment it is created until it is stopped.
Three things keep the bill under the ceiling set in `ledger/gpu_budget.json`:

1. Every Pod is created with `stopAt`, a time at which Runpod stops it by itself.
   If this program or the whole computer dies, the Pod still stops.
2. Before creating a Pod or moving its stop time, the guard adds what is already
   spent to the worst case of the new stop time, and refuses if that passes the ceiling.
3. Every session is written to `ledger/gpu_spend.jsonl` (rate, start, end).

The API key here cannot read the balance, so spend is computed from the hourly
rate the API returns for the Pod, times the seconds it ran. Storage is added at
the published rate. The real figure is on Runpod's billing page.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.runpod.io/v2"
LEDGER = ROOT / "ledger/gpu_spend.jsonl"
BUDGET = ROOT / "ledger/gpu_budget.json"
STATE = ROOT / "runs/j1/lora/pod.json"  # the Pod currently alive, if any
KEY_FILE = ROOT / ".secrets/runpod_ed25519"
DISK_USD_PER_GB_HOUR = 0.10 / 730  # container and volume disk, running Pod


class BudgetError(RuntimeError):
    pass


def _env(name: str) -> str:
    if name in os.environ:
        return os.environ[name]
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise SystemExit(f"{name} is not set")


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        API + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + _env("RUNPOD_API_KEY"), "Content-Type": "application/json", "User-Agent": "curl/8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as f:
            raw = f.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code} {e.read().decode()[:400]}") from None


def now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- ledger

def sessions() -> list[dict]:
    return [json.loads(l) for l in LEDGER.read_text().splitlines() if l.strip()] if LEDGER.exists() else []


def session_cost(s: dict, until: datetime | None = None) -> float:
    start = datetime.fromisoformat(s["start"])
    end = datetime.fromisoformat(s["end"]) if s.get("end") else (until or now())
    hours = max(0.0, (end - start).total_seconds() / 3600)
    return hours * (s["usd_per_hour"] + s["disk_gb"] * DISK_USD_PER_GB_HOUR)


def spent(until: datetime | None = None) -> float:
    return sum(session_cost(s, until) for s in sessions())


def cap() -> float:
    return float(json.loads(BUDGET.read_text())["cap_usd"])


def _write(rows: list[dict]) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text("".join(json.dumps(r) + "\n" for r in rows))


def guard(stop_at: datetime, usd_per_hour: float, disk_gb: int, open_start: datetime | None = None) -> float:
    """Worst-case total if the Pod runs until `stop_at`. Raises if it passes the ceiling."""
    closed = sum(session_cost(s) for s in sessions() if s.get("end"))
    start = open_start or now()
    worst = closed + max(0.0, (stop_at - start).total_seconds() / 3600) * (usd_per_hour + disk_gb * DISK_USD_PER_GB_HOUR)
    if worst > cap():
        raise BudgetError(f"worst case {worst:.2f} USD would pass the ceiling of {cap():.2f} USD")
    return worst


# ---------------------------------------------------------------- pod

def create(name: str, gpu: str, image: str, volume_gb: int, disk_gb: int, hours: float, max_usd_per_hour: float, cloud: str = "SECURE") -> dict:
    if STATE.exists():
        raise SystemExit(f"a Pod is already recorded in {STATE}; stop it first")
    stop_at = now() + timedelta(hours=hours)
    guard(stop_at, max_usd_per_hour, volume_gb + disk_gb)  # refuse before spending anything
    pub = KEY_FILE.with_suffix(".pub").read_text().strip()
    pod = call("POST", "/pods", {
        "name": name,
        "image": image,
        "cloud": cloud,
        "gpu": {"id": gpu, "count": 1},
        "disk": disk_gb,
        "mounts": {"persistent": {"size": volume_gb, "path": "/workspace"}},
        "ports": ["22/tcp"],
        "env": {"PUBLIC_KEY": pub, "SSH_PUBLIC_KEY": pub},
        "stopAt": stamp(stop_at),
    })
    rate = float(pod.get("cost") or max_usd_per_hour)
    row = {"pod": pod["id"], "gpu": gpu, "cloud": cloud, "usd_per_hour": rate, "disk_gb": volume_gb + disk_gb, "start": now().isoformat(), "end": None}
    _write(sessions() + [row])
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"id": pod["id"], "usd_per_hour": rate, "disk_gb": volume_gb + disk_gb, "stopAt": stamp(stop_at)}, indent=2))
    if rate > max_usd_per_hour:
        stop(terminate=True)
        raise BudgetError(f"Pod costs {rate} USD/h, above the {max_usd_per_hour} allowed; terminated at once")
    return pod


def state() -> dict:
    if not STATE.exists():
        raise SystemExit("no Pod recorded")
    return json.loads(STATE.read_text())


def get() -> dict:
    return call("GET", f"/pods/{state()['id']}")


def extend(hours_from_now: float) -> str:
    """Move the automatic stop time. Checked against the ceiling first."""
    st = state()
    open_row = [s for s in sessions() if s["pod"] == st["id"] and not s.get("end")][-1]
    stop_at = now() + timedelta(hours=hours_from_now)
    guard(stop_at, st["usd_per_hour"], st["disk_gb"], datetime.fromisoformat(open_row["start"]))
    call("PATCH", f"/pods/{st['id']}", {"stopAt": stamp(stop_at)})
    st["stopAt"] = stamp(stop_at)
    STATE.write_text(json.dumps(st, indent=2))
    return st["stopAt"]


def stop(terminate: bool = True) -> None:
    """Terminate (default) deletes the Pod and its disks: nothing is billed afterwards."""
    st = state()
    call("POST", f"/pods/{st['id']}/action", {"action": "terminate" if terminate else "stop"})
    rows = sessions()
    for r in rows:
        if r["pod"] == st["id"] and not r.get("end"):
            r["end"] = now().isoformat()
    _write(rows)
    if terminate:
        STATE.unlink()


def wait_ssh(timeout_s: int = 900) -> tuple[str, int]:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        pod = get()
        direct = (pod.get("ssh") or {}).get("direct")
        if pod.get("status") == "RUNNING" and direct:
            host, port = direct.get("host") or direct.get("ip"), int(direct["port"])
            if subprocess.run(ssh_cmd(host, port) + ["true"], capture_output=True, timeout=40).returncode == 0:
                st = state(); st.update(host=host, port=port); STATE.write_text(json.dumps(st, indent=2))
                return host, port
        time.sleep(10)
    raise TimeoutError(f"Pod not reachable by SSH after {timeout_s} s; last status {pod.get('status')}, ssh {pod.get('ssh')}")


def ssh_cmd(host: str | None = None, port: int | None = None) -> list[str]:
    if host is None:
        st = state(); host, port = st["host"], st["port"]
    known = ROOT / ".secrets/known_hosts"
    return ["ssh", "-i", str(KEY_FILE), "-p", str(port), "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={known}",
            "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", "-o", "LogLevel=ERROR", f"root@{host}"]


def run(command: str, stdin: str | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(ssh_cmd() + [command], input=stdin, capture_output=True, text=True, timeout=timeout)


if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        print(f"spent so far (computed): {spent():.2f} USD of {cap():.2f}")
        if STATE.exists():
            p = get(); print({k: p.get(k) for k in ("id", "status", "cost", "stopAt", "dataCenterId", "cudaVersion")})
        else:
            print("no Pod alive")
    elif cmd == "extend":
        print("stops at", extend(float(sys.argv[2])))
    elif cmd == "terminate":
        stop(terminate=True); print("terminated;", f"spent {spent():.2f} USD")
    elif cmd == "ssh":
        print(" ".join(ssh_cmd()))
