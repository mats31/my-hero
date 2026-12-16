"""Client for FLUX 3.1 Video on the BFL API, with a spending guard and a ledger.

The API is asynchronous: a POST returns a task id and a `polling_url`; the clip
is ready when polling returns `status: "Ready"`, and the signed download URL
expires after an hour. Every request here is checked against a credit ceiling
before it is sent, and written to `ledger/bfl_spend.jsonl` after.

One request is one of three workflows, chosen by which field is present:
- nothing but a prompt: text to video
- `start_frame`: the clip opens on that exact image
- `references`: up to 8 images, videos or audio tracks that steer identity,
  motion or sound without appearing on screen as given
`start_frame` and `references` cannot be combined (HTTP 422).
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import mimetypes
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "ledger" / "bfl_spend.jsonl"
BUDGET = ROOT / "ledger" / "budget.json"
API = "https://api.bfl.ai/v1"

# Credits per second of output at list price (docs.bfl.ai pricing, read 2026-12-14).
RATES = {
    ("fast", False): {"hd": 10, "fhd": 20, "qhd": 26, "uhd": 39},
    ("quality", False): {"hd": 12, "fhd": 22, "qhd": 28, "uhd": 41},
    ("fast", True): {"hd": 11, "fhd": 21, "qhd": 28, "uhd": 42},
    ("quality", True): {"hd": 13, "fhd": 23, "qhd": 30, "uhd": 44},
}
# Launch promotion: (end, multiplier). After the last one, list price applies.
PROMOS = [
    (dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc), 0.50),
    (dt.datetime(2027, 1, 6, tzinfo=dt.timezone.utc), 0.75),
]

TERMINAL = {"Ready", "Error", "Request Moderated", "Content Moderated", "Task not found"}


class BudgetError(RuntimeError):
    pass


def _key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("BFL_API_KEY")
    if not key:
        raise RuntimeError("BFL_API_KEY is missing from .env")
    return key


def credits() -> float:
    """Current balance. This endpoint is free."""
    resp = requests.get(f"{API}/credits", headers={"x-key": _key()}, timeout=30)
    resp.raise_for_status()
    return float(resp.json()["credits"])


def estimate(mode: str, resolution: str, duration: int, with_references: bool) -> float:
    """Expected cost in credits, promotion included. The API's own `cost` is the truth."""
    list_price = RATES[(mode, with_references)][resolution] * duration
    now = dt.datetime.now(dt.timezone.utc)
    for end, factor in PROMOS:
        if now < end:
            return list_price * factor
    return float(list_price)


def spent() -> float:
    if not LEDGER.exists():
        return 0.0
    total = 0.0
    for line in LEDGER.read_text().splitlines():
        if line.strip():
            total += float(json.loads(line).get("cost") or 0.0)
    return total


def reconcile(opening_balance: float | None = None) -> dict:
    """Ledger total against what the balance says has left the account. The credits bought
    so far are noted in ledger/budget.json (`credits_bought`)."""
    if opening_balance is None:
        opening_balance = float(json.loads(BUDGET.read_text()).get("credits_bought", 0.0)) if BUDGET.exists() else 0.0
    balance = credits()
    return {"ledger": spent(), "balance": balance, "by_balance": round(opening_balance - balance, 4)}


def cap() -> float:
    """Ceiling set by the owner in `ledger/budget.json`, in credits. Zero until one is set."""
    if not BUDGET.exists():
        return 0.0
    return float(json.loads(BUDGET.read_text()).get("cap_credits", 0.0))


def _rel(path: Path) -> str:
    """Paths are written to the ledger relative to the repository: it is published."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return Path(path).name


def data_uri(path: Path) -> str:
    """Local files travel inline: the API has no upload service."""
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def _log(entry: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def generate_video(
    prompt: str,
    dest: Path,
    *,
    label: str,
    start_frame: Path | None = None,
    references: list[tuple[str, Path]] | None = None,
    mode: str = "fast",
    resolution: str = "hd",
    duration: int = 5,
    aspect_ratio: str = "1:1",
    poll_s: float = 4.0,
    timeout_s: float = 1500.0,
) -> dict:
    """Submit one clip, wait for it, save the mp4 next to a JSON record.

    `references` is a list of (type, path) with type in image, video, audio.
    Returns the ledger entry. Raises BudgetError before sending anything if the
    estimated cost would cross the approved ceiling.
    """
    if start_frame and references:
        raise ValueError("start_frame and references are mutually exclusive")

    expected = estimate(mode, resolution, duration, bool(references))
    already, ceiling = spent(), cap()
    if already + expected > ceiling + 1e-6:
        raise BudgetError(
            f"Refusing to submit '{label}': {already:.1f} spent + {expected:.1f} expected "
            f"would exceed the approved ceiling of {ceiling:.1f} credits."
        )

    payload: dict = {
        "prompt": prompt,
        "mode": mode,
        "resolution": resolution,
        "duration": duration,
        "aspect_ratio": aspect_ratio,
    }
    if start_frame:
        payload["start_frame"] = data_uri(start_frame)
    if references:
        payload["references"] = [{"type": t, "base64": data_uri(p)} for t, p in references]

    headers = {"x-key": _key(), "Content-Type": "application/json"}
    balance_before = credits()
    t0 = time.time()
    submit = requests.post(f"{API}/flux-3.1-video", headers=headers, json=payload, timeout=120)
    if not submit.ok:
        raise RuntimeError(f"Submit failed ({submit.status_code}): {submit.text[:1500]}")
    task = submit.json()

    entry: dict = {
        "time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "label": label,
        "endpoint": "flux-3.1-video",
        "task_id": task.get("id"),
        "mode": mode,
        "resolution": resolution,
        "duration": duration,
        "aspect_ratio": aspect_ratio,
        "workflow": "start_frame" if start_frame else "references" if references else "text",
        "inputs": {
            "start_frame": _rel(start_frame) if start_frame else None,
            "references": [[t, _rel(p)] for t, p in references or []],
        },
        "prompt": prompt,
        "expected_cost": expected,
        "cost": task.get("cost"),
        "status": "Submitted",
    }

    result: dict = {}
    try:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            time.sleep(poll_s)
            poll = requests.get(task["polling_url"], headers={"x-key": _key()}, timeout=60)
            try:
                result = poll.json()
            except ValueError:
                continue
            if result.get("status") in TERMINAL:
                break
        entry["status"] = result.get("status", "Timeout")
        entry["seconds"] = round(time.time() - t0, 1)
        if entry["status"] == "Ready":
            video = requests.get(result["result"]["sample"], timeout=300)
            video.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(video.content)
            entry["file"] = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
        else:
            entry["error"] = json.dumps(result)[:1500]
    finally:
        # The balance is the ground truth for what a request cost, including a failed one.
        try:
            balance_after = credits()
            entry["balance_before"] = balance_before
            entry["balance_after"] = balance_after
            # The balance endpoint lags by up to a minute, so one request's balance
            # delta can show nothing, or the previous request's charge. The cost the
            # API announces at submit is the figure the guard counts; `reconcile()`
            # checks the ledger total against the balance once it has settled.
            entry["balance_delta"] = round(balance_before - balance_after, 4)
            if entry["status"] != "Ready":
                entry["cost_reported"] = entry["cost"]
                entry["cost"] = 0.0  # failed and moderated requests are not charged
            elif entry["cost"] is None:
                entry["cost"] = expected
        except requests.RequestException:
            pass
        _log(entry)
        if entry.get("file"):
            dest.with_suffix(".json").write_text(json.dumps(entry, indent=2, ensure_ascii=False))
    return entry
