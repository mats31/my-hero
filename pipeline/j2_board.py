"""J2: the heroes walking in the four played directions, as one clip.

One row per hero: right (the side clip), left (the same clip mirrored), towards the
viewer, away from the viewer. All twelve panels run on the same clock.

    python -m pipeline.j2_board [--step 2]     # --step 2 holds each frame twice (12 pictures a second)
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from pipeline import preview

ROOT = Path(__file__).resolve().parent.parent
HEROES = ROOT / "runs" / "j2" / "heroes"
ORDER = ["shepherdess", "keeper", "librarian", "cook"]
PANELS = [("side", False, "right"), ("side", True, "left (mirrored)"), ("front", False, "front"), ("back", False, "back")]


def render(dest: Path, step: int = 1, seconds: float = 8.0, height: int = 400, fps: int = 24) -> Path:
    width = int(height * 0.8) // 2 * 2
    rows = []
    for slug in ORDER:
        bible = json.loads((HEROES / slug / "bible.json").read_text())
        loaded = []
        for view, mirror, label in PANELS:
            atlas, cells = preview.load(HEROES / slug / "atlas" / f"walk_{view}.json")
            if view != "side":
                atlas = {**atlas, "groundSpeed": 0.0}  # the ground does not run sideways under a front or back walk
            loaded.append((atlas, cells, mirror, label))
        rows.append((bible, loaded))
    head = 44
    size = (width * len(PANELS), (height + head) * len(rows))
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(dest),
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(int(seconds * fps)):
        t = i / fps
        frame = []
        for bible, loaded in rows:
            bar = np.full((head, size[0], 3), (30, 24, 27), np.uint8)
            cv2.putText(bar, f"{bible['name']}, {bible['class']}", (14, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (235, 228, 230), 2, cv2.LINE_AA)
            cv2.putText(bar, f"\"{bible['sentence']}\"", (width * 2 - 150, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (170, 160, 165), 1, cv2.LINE_AA)
            panels = []
            for atlas, cells, mirror, label in loaded:
                p = preview.panel(atlas, cells, t, height, width, "", step)
                p[:44] = preview.BACKDROP.astype(np.uint8)  # drop the panel's own caption
                if mirror:
                    p = p[:, ::-1].copy()
                cv2.putText(p, label, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (170, 160, 165), 1, cv2.LINE_AA)
                panels.append(p)
            frame += [bar, np.hstack(panels)]
        proc.stdin.write(np.vstack(frame).tobytes())
    proc.stdin.close()
    proc.wait()
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", type=int, default=1)
    args = ap.parse_args()
    name = "board_24fps.mp4" if args.step == 1 else f"board_{24 // args.step}fps.mp4"
    print(render(HEROES / name, args.step))
