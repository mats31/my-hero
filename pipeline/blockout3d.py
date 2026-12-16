"""Walk template seen from any side: a grey mannequin with depth, walking in place.

`blockout.py` draws the walk flat, in profile. This version gives every joint a
third coordinate, so one walk can be shown from the side, the front or the back
with the same timing, frame for frame. Because all directions share one clock,
a sprite can turn mid-stride without its legs jumping.

The mannequin can hold a prop: the carrying arm stays bent in front of the body
and only the free arm swings. The first J0 clip lost its lantern because the
flat mannequin swung both arms.

Axes of the mannequin: `s` forward, `h` up, `lat` towards its left.
The camera looks slightly down (PITCH), without perspective, so nothing grows
or shrinks as a foot comes forward.

Usage:
    python -m pipeline.blockout3d OUT_DIR [--prop left|right|none]
"""

from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from pipeline.blockout import (
    CX, CYCLE_FRAMES, FOREARM, FPS, GROUND_Y, HEAD_R, HIP_H, SIZE, SS, STANCE, TORSO, UPPER_ARM,
    foot_target, two_bone,
)  # fmt: skip

BG = (128, 128, 128)
OUTLINE = (40, 40, 40)
PITCH = math.radians(18)
HIP_W = 44  # half distance between the hip joints
SHOULDER_W = 92
FOOT_W = 40

# Facing direction on the ground, as (towards screen right, towards the camera).
VIEWS = {"side": (1.0, 0.0), "front": (0.0, 1.0), "back": (0.0, -1.0)}


def pose(phase: float, prop: str = "left") -> dict[str, tuple[float, float, float]]:
    """Joints as (lat, h, s) for one phase of the walk. `prop` is the carrying side."""
    bob = 6 * math.cos(4 * math.pi * (phase - STANCE / 2))
    hip_h = 22 + HIP_H + bob
    # The pelvis shifts over the supporting leg; the shoulders turn against the hips.
    sway = 11 * math.sin(2 * math.pi * (phase - STANCE / 2))
    twist = 0.16 * math.sin(2 * math.pi * phase + 0.9)
    lean = 0.07
    hip = (sway, hip_h, -6.0)
    neck = (sway * 0.5, hip_h + TORSO * math.cos(lean), -6.0 + TORSO * math.sin(lean))
    j: dict[str, tuple[float, float, float]] = {
        "hip": hip,
        "neck": neck,
        "head": (neck[0], neck[1] + HEAD_R * 0.82, neck[2] + 14),
    }
    # The right side leads at phase 0 (it is the near side of the flat template).
    for side, sign, offset in (("r", -1.0, 0.0), ("l", 1.0, 0.5)):
        ax, ay, pitch = foot_target(phase + offset)
        kx, ky = two_bone((CX + hip[2], GROUND_Y - hip_h), (ax, ay))
        s_a, h_a = ax - CX, GROUND_Y - ay
        j[f"hip_{side}"] = (sway + sign * HIP_W, hip_h, hip[2])
        j[f"knee_{side}"] = (sway * 0.5 + sign * (HIP_W + 2), GROUND_Y - ky, kx - CX)
        j[f"ankle_{side}"] = (sign * FOOT_W, h_a, s_a)
        j[f"toe_{side}"] = (sign * (FOOT_W + 8), h_a - 14 - 58 * math.sin(pitch), s_a + 58 * math.cos(pitch))
        j[f"heel_{side}"] = (sign * FOOT_W, h_a - 14 + 20 * math.sin(pitch), s_a - 20 * math.cos(pitch))

        sh_s = neck[2] - 4 - sign * SHOULDER_W * math.sin(twist)
        shoulder = (neck[0] + sign * SHOULDER_W * math.cos(twist), neck[1] - 26, sh_s)
        if prop == {"l": "left", "r": "right"}[side]:
            # Carrying arm: upper arm a little forward, forearm raised, a faint sway with each step.
            upper = 0.30 + 0.03 * math.sin(4 * math.pi * phase)
            fore = 1.0 + 0.05 * math.sin(4 * math.pi * phase + 0.6)
            spread = 22.0
        else:
            upper = -0.55 * math.sin(2 * math.pi * (phase + offset) + 0.9)
            fore = upper + 0.35 + 0.25 * max(0.0, math.sin(upper))
            spread = 14.0
        elbow = (shoulder[0] + sign * spread, shoulder[1] - UPPER_ARM * math.cos(upper), shoulder[2] + UPPER_ARM * math.sin(upper))
        hand = (elbow[0] + sign * 4, elbow[1] - FOREARM * math.cos(fore), elbow[2] + FOREARM * math.sin(fore))
        j[f"shoulder_{side}"], j[f"elbow_{side}"], j[f"hand_{side}"] = shoulder, elbow, hand
    return j


def project(p: tuple[float, float, float], view: str) -> tuple[float, float, float]:
    """(lat, h, s) to screen x, screen y and nearness to the camera."""
    fx, fz = VIEWS[view]
    lat, h, s = p
    gx = s * fx + lat * fz
    gz = s * fz - lat * fx
    return CX + gx, GROUND_Y - h * math.cos(PITCH) + gz * math.sin(PITCH), gz * math.cos(PITCH) + h * math.sin(PITCH)


def _pt(x: float, y: float) -> tuple[int, int]:
    return int(round(x * SS)), int(round(y * SS))


def draw(phase: float, view: str, prop: str = "left", pose_fn=None) -> np.ndarray:
    """`pose_fn` gives the joints for a phase: the walk by default, another gait if given."""
    j = {k: project(v, view) for k, v in (pose_fn or pose)(phase, prop).items()}
    img = np.full((SIZE * SS, SIZE * SS, 3), BG, np.uint8)
    base = j["hip"][2]

    def shade(near: float) -> tuple[int, int, int]:
        v = int(np.clip(197 + (near - base) * 0.33, 150, 235))
        return (v, v, v)

    parts: list[tuple[float, str, tuple]] = []

    def limb(names: list[str], width: float) -> None:
        pts = [j[n] for n in names]
        parts.append((sum(p[2] for p in pts) / len(pts), "limb", (pts, width)))

    for side in "lr":
        limb([f"hip_{side}", f"knee_{side}"], 58)
        limb([f"knee_{side}", f"ankle_{side}"], 54)
        limb([f"heel_{side}", f"toe_{side}"], 40)
        limb([f"shoulder_{side}", f"elbow_{side}"], 42)
        limb([f"elbow_{side}", f"hand_{side}"], 40)
    # In profile the trunk is a narrow column; from the front it is as wide as the shoulders.
    fx, _ = VIEWS[view]
    limb(["hip", "neck"], 118 if abs(fx) > 0.5 else 170)
    parts.append((j["head"][2], "head", ()))

    for near, kind, data in sorted(parts, key=lambda part: part[0]):
        if kind == "limb":
            pts, width = data
            for a, b in zip(pts, pts[1:]):
                cv2.line(img, _pt(a[0], a[1]), _pt(b[0], b[1]), OUTLINE, int((width + 10) * SS), cv2.LINE_AA)
            for a, b in zip(pts, pts[1:]):
                cv2.line(img, _pt(a[0], a[1]), _pt(b[0], b[1]), shade(near), int(width * SS), cv2.LINE_AA)
        else:
            hx, hy, _ = j["head"]
            cv2.circle(img, _pt(hx, hy), int((HEAD_R + 5) * SS), OUTLINE, -1, cv2.LINE_AA)
            cv2.circle(img, _pt(hx, hy), int(HEAD_R * SS), (205, 205, 205), -1, cv2.LINE_AA)
            # Face marks say which way the mannequin looks: a nose in profile, two eyes from the front, nothing from behind.
            fx, fz = VIEWS[view]
            if fz > 0.5:
                for dx in (-34, 34):
                    cv2.circle(img, _pt(hx + dx, hy + 6), 11 * SS, OUTLINE, -1, cv2.LINE_AA)
                cv2.circle(img, _pt(hx, hy + 34), 8 * SS, OUTLINE, -1, cv2.LINE_AA)
            elif abs(fx) > 0.5:
                cv2.circle(img, _pt(hx + fx * (HEAD_R + 6), hy + 8), 12 * SS, OUTLINE, -1, cv2.LINE_AA)
    return cv2.resize(img, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def render(dest: Path, view: str, prop: str = "left", seconds: int = 5, pose_fn=None, cycle: int = CYCLE_FRAMES) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{SIZE}x{SIZE}", "-r", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart",
        str(dest),
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(seconds * FPS):
        proc.stdin.write(draw((i % cycle) / cycle, view, prop, pose_fn).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--prop", default="left", choices=["left", "right", "none"])
    args = ap.parse_args()
    rows = []
    for view in VIEWS:
        clip = render(args.out_dir / f"walk_{view}.mp4", view, args.prop)
        rows.append(np.hstack([cv2.resize(draw(i / 8, view, args.prop), (240, 240)) for i in range(8)]))
        print(clip)
    cv2.imwrite(str(args.out_dir / "walk_views_strip.png"), np.vstack(rows))
