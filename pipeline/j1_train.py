"""J1: follow the LoRA training on the rented machine and bring its results home.

    python -m pipeline.j1_train start     start the full run (config workflows/lora/clay_lora.yaml)
    python -m pipeline.j1_train watch     copy samples and checkpoints here as they appear;
                                          ends when the training process ends

Results land in runs/j1/lora/output/. They are copied during the run, not after it,
so that nothing is lost if the machine is stopped by its timer.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from pipeline import runpod

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "runs/j1/lora/output"
NAME = "clay-puppet-lora"


def pull() -> bool:
    st = runpod.state()
    LOCAL.mkdir(parents=True, exist_ok=True)
    shell = " ".join(runpod.ssh_cmd()[:-1])
    r = subprocess.run(["rsync", "-az", "--exclude", "optimizer.pt", "--exclude", "*.tmp", "-e", shell,
                        f"root@{st['host']}:/workspace/output/{NAME}/", str(LOCAL) + "/"], capture_output=True, text=True, timeout=1500)
    return r.returncode == 0


def start() -> None:
    st = runpod.state()
    shell = " ".join(runpod.ssh_cmd()[:-1])
    subprocess.run(["rsync", "-az", "-e", shell, str(ROOT / "workflows/lora") + "/", f"root@{st['host']}:/workspace/lora/"], check=True, timeout=120)
    r = runpod.run("bash /workspace/lora/remote_train.sh /workspace/lora/clay_lora.yaml train", stdin=runpod._env("HF_TOKEN") + "\n", timeout=60)
    print(r.stdout, r.stderr[-300:])


def watch(every: int = 120) -> None:
    misses = 0
    while True:
        try:
            r = runpod.run("kill -0 $(cat /workspace/train.pid) 2>/dev/null && echo ALIVE || echo DEAD; "
                           "tr '\\r' '\\n' < /workspace/train.log | grep -E '^" + NAME + ":' | tail -1 | cut -c1-160", timeout=60)
            ok = r.returncode == 0 and r.stdout[:5] in ("ALIVE", "DEAD\n"[:5])
        except subprocess.TimeoutExpired:
            ok = False
        if not ok:
            misses += 1
            if misses >= 6:
                print("machine unreachable for six checks in a row; giving up", flush=True)
                sys.exit(2)
            time.sleep(every)
            continue
        misses = 0
        pulled = pull()
        print(time.strftime("%H:%M:%S"), r.stdout.strip().replace("\n", " | "), "" if pulled else "(copy failed)", flush=True)
        if r.stdout.startswith("DEAD"):
            pull()
            tail = runpod.run("tr '\\r' '\\n' < /workspace/train.log | grep -v -E '^$|CUDACachingAllocator' | tail -8 | cut -c1-200", timeout=60)
            print(tail.stdout, flush=True)
            return
        time.sleep(every)


if __name__ == "__main__":
    {"start": start, "watch": watch}[sys.argv[1]]()
