"""Render sprite atlases as a looping preview clip, side by side.

Each atlas plays its cycle on a dark backdrop above a ground line whose tick
marks scroll at the atlas's measured ground speed, so a foot that slides shows
at once. This is how a loop is judged without opening the browser.

Usage:
    python -m pipeline.preview OUT.mp4 ATLAS.json [ATLAS.json ...] [--seconds 8] [--labels A B C] [--steps 1 2 3]
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

BACKDROP = np.array([38, 30, 34], np.float32)  # BGR
GROUND = np.array([58, 48, 52], np.float32)
TICK = np.array([110, 96, 100], np.float32)


def load(atlas_path: Path) -> tuple[dict, list[np.ndarray]]:
    atlas = json.loads(atlas_path.read_text())
    sheet = cv2.imread(str(atlas_path.with_name(atlas["image"])), cv2.IMREAD_UNCHANGED)
    cells = [sheet[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]] for f in atlas["frames"]]
    return atlas, cells


def panel(atlas: dict, cells: list[np.ndarray], t: float, height: int, width: int, label: str, step: int = 1) -> np.ndarray:
    img = np.empty((height, width, 3), np.float32)
    img[:] = BACKDROP
    hero_h = int(height * 0.72)
    ground_y = int(height * 0.86)
    img[ground_y:] = GROUND
    # Tick marks scroll left at the ground speed (cell heights per second, scaled to this panel).
    speed = (atlas.get("groundSpeed") or 0.0) * hero_h
    spacing = hero_h * 0.5
    offset = (-speed * t) % spacing
    x = offset
    while x < width:
        cv2.line(img, (int(x), ground_y), (int(x) - 14, height), TICK.tolist(), 2, cv2.LINE_AA)
        x += spacing

    # `step` holds each drawing for several frames ("on twos", "on threes"), as hand animation does.
    cell = cells[(int(t * atlas["fps"] + 1e-6) // step * step) % atlas["frameCount"]]
    s = hero_h / cell.shape[0]
    a = cell[..., 3:4].astype(np.float32) / 255.0
    pre = np.dstack([cell[..., :3].astype(np.float32) * a, a * 255.0])
    # Pixel art is enlarged without smoothing, as the browser does.
    interp = cv2.INTER_NEAREST if atlas.get("pixelated") else cv2.INTER_AREA
    small = cv2.resize(pre, (max(2, int(cell.shape[1] * s)), hero_h), interpolation=interp)
    top = ground_y - int(hero_h * atlas["anchor"]["y"])
    left = int(width / 2 - atlas["anchor"].get("x", 0.5) * small.shape[1])  # the feet, not the box, on the centre line
    region = img[top : top + hero_h, left : left + small.shape[1]]
    alpha = small[..., 3:4] / 255.0
    region[:] = small[..., :3] + region * (1 - alpha)

    img = np.clip(img, 0, 255).astype(np.uint8)
    text = f"{label}  {atlas['frameCount'] // step} frames"
    cv2.putText(img, text, (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (215, 205, 210), 1, cv2.LINE_AA)
    return img


def render(dest: Path, atlases: list[Path], labels: list[str], seconds: float = 8.0, height: int = 640, fps: int = 24, steps: list[int] | None = None) -> None:
    loaded = [load(p) for p in atlases]
    steps = steps or [1] * len(loaded)
    width = int(height * 0.8) // 2 * 2
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width * len(loaded)}x{height}", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17", str(dest),
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(int(seconds * fps)):
        t = i / fps
        row = np.hstack([panel(a, c, t, height, width, lab, st) for (a, c), lab, st in zip(loaded, labels, steps)])
        proc.stdin.write(row.tobytes())
    proc.stdin.close()
    proc.wait()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dest", type=Path)
    ap.add_argument("atlases", type=Path, nargs="+")
    ap.add_argument("--labels", nargs="*")
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--steps", type=int, nargs="*", help="hold each drawing for this many frames, one value per atlas")
    args = ap.parse_args()
    names = args.labels or [p.parent.name for p in args.atlases]
    render(args.dest, args.atlases, names, args.seconds, steps=args.steps)
    print(args.dest)
