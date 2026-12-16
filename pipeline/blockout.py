"""Render a grey mannequin walking in place, as a perfectly periodic clip.

Why this exists: FLUX 3.1 Video can take a video reference and copy only its
motion ("motion transfer"). If every hero is animated from the same template,
every hero gets the same cycle length and the same loop point, so the sprite
extraction never has to guess where a stride starts or ends.

The figure is a 2D side view facing right. Feet are placed first (a foot on the
ground slides back at constant speed, like on a treadmill, then swings forward),
and the knees are solved from the feet with two-bone inverse kinematics. That
keeps the planted foot honest, which is the property we want the model to copy.

Usage:
    python -m pipeline.blockout runs/j0/blockout/walk_side.mp4
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

FPS = 24
CYCLE_FRAMES = 24  # one full stride (left step + right step) per second
SIZE = 960  # 1:1 "hd" output of FLUX 3.1 Video is 960 x 960
SS = 2  # supersampling factor for clean edges

BG = (128, 128, 128)
NEAR = (225, 225, 225)
FAR = (165, 165, 165)
BODY = (200, 200, 200)
OUTLINE = (40, 40, 40)

# Proportions in pixels at SIZE = 960: a stocky figure about four heads tall,
# close to the sprite proportions the heroes use.
GROUND_Y = 820
HIP_H = 249  # hip height above the ankle, averaged over the cycle
THIGH = 132
SHIN = 132
TORSO = 190
HEAD_R = 92
UPPER_ARM = 92
FOREARM = 88
STRIDE = 170  # ground distance covered by a planted foot
LIFT = 58  # foot clearance during the swing
STANCE = 0.60  # fraction of the cycle a foot spends on the ground
CX = SIZE // 2


def _smooth(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def foot_target(phase: float) -> tuple[float, float, float]:
    """Ankle position (x, y) and foot pitch in radians for a phase in [0, 1)."""
    phase %= 1.0
    if phase < STANCE:
        t = phase / STANCE
        x = STRIDE / 2 - STRIDE * t
        # heel strike at the start of stance, toe-off at the end
        pitch = -0.30 * max(0.0, 1 - t / 0.15) + 0.45 * max(0.0, (t - 0.8) / 0.2)
        return CX + x, GROUND_Y - 22 - 16 * max(0.0, (t - 0.8) / 0.2), pitch
    t = (phase - STANCE) / (1.0 - STANCE)
    x = -STRIDE / 2 + STRIDE * _smooth(t)
    y = GROUND_Y - 22 - 16 * (1 - t) ** 2 - LIFT * math.sin(math.pi * t)
    pitch = 0.45 * (1 - t) - 0.30 * t
    return CX + x, y, pitch


def two_bone(hip: tuple[float, float], ankle: tuple[float, float]) -> tuple[float, float]:
    """Knee position for a leg from hip to ankle, knee bending forward (+x)."""
    dx, dy = ankle[0] - hip[0], ankle[1] - hip[1]
    d = min(math.hypot(dx, dy), THIGH + SHIN - 1e-3)
    a = math.acos((THIGH**2 + d**2 - SHIN**2) / (2 * THIGH * d))
    base = math.atan2(dy, dx)
    ang = base - a  # rotate towards +x (screen y points down)
    return hip[0] + THIGH * math.cos(ang), hip[1] + THIGH * math.sin(ang)


def pose(phase: float) -> dict:
    """All joint positions for one phase of the walk."""
    # The hip is lowest when both feet are down and highest at mid-stance: two bobs per cycle.
    # HIP_H is the hip-to-ankle height: 6 px higher on a straight supporting leg, 6 px lower at contact.
    bob = 6 * math.cos(4 * math.pi * (phase - STANCE / 2))
    hip = (CX - 6.0, GROUND_Y - 22 - HIP_H - bob)
    lean = 0.07
    neck = (hip[0] + TORSO * math.sin(lean), hip[1] - TORSO * math.cos(lean))
    head = (neck[0] + 14, neck[1] - HEAD_R * 0.82)

    out = {"hip": hip, "neck": neck, "head": head}
    for name, offset in (("near", 0.0), ("far", 0.5)):
        ax, ay, pitch = foot_target(phase + offset)
        knee = two_bone(hip, (ax, ay))
        toe = (ax + 58 * math.cos(pitch), ay + 58 * math.sin(pitch) + 14)
        heel = (ax - 20 * math.cos(pitch), ay - 20 * math.sin(pitch) + 14)
        out[f"{name}_leg"] = (knee, (ax, ay), heel, toe)
        # Arms swing opposite to the leg on the same side.
        swing = -0.55 * math.sin(2 * math.pi * (phase + offset) + 0.9)
        shoulder = (neck[0] - 4, neck[1] + 26)
        elbow = (
            shoulder[0] + UPPER_ARM * math.sin(swing),
            shoulder[1] + UPPER_ARM * math.cos(swing),
        )
        bend = swing + 0.35 + 0.25 * max(0.0, math.sin(swing))
        hand = (elbow[0] + FOREARM * math.sin(bend), elbow[1] + FOREARM * math.cos(bend))
        out[f"{name}_arm"] = (shoulder, elbow, hand)
    return out


def _pt(p: tuple[float, float]) -> tuple[int, int]:
    return int(round(p[0] * SS)), int(round(p[1] * SS))


def _limb(img: np.ndarray, pts: list[tuple[float, float]], width: float, color: tuple) -> None:
    for a, b in zip(pts, pts[1:]):
        cv2.line(img, _pt(a), _pt(b), OUTLINE, int((width + 10) * SS), cv2.LINE_AA)
    for a, b in zip(pts, pts[1:]):
        cv2.line(img, _pt(a), _pt(b), color, int(width * SS), cv2.LINE_AA)


def draw(phase: float) -> np.ndarray:
    p = pose(phase)
    img = np.full((SIZE * SS, SIZE * SS, 3), BG, np.uint8)
    # A faint ground line helps the video model read where the floor is.
    cv2.line(img, (0, (GROUND_Y + 18) * SS), (SIZE * SS, (GROUND_Y + 18) * SS), (110, 110, 110), 3 * SS)

    def leg(name: str, color: tuple) -> None:
        knee, ankle, heel, toe = p[f"{name}_leg"]
        _limb(img, [p["hip"], knee, ankle], 58, color)
        _limb(img, [heel, toe], 40, color)

    def arm(name: str, color: tuple) -> None:
        shoulder, elbow, hand = p[f"{name}_arm"]
        _limb(img, [shoulder, elbow, hand], 42, color)

    arm("far", FAR)
    leg("far", FAR)
    _limb(img, [p["hip"], p["neck"]], 118, BODY)
    cv2.circle(img, _pt(p["head"]), int((HEAD_R + 5) * SS), OUTLINE, -1, cv2.LINE_AA)
    cv2.circle(img, _pt(p["head"]), int(HEAD_R * SS), BODY, -1, cv2.LINE_AA)
    # A nose tick so the facing direction is unambiguous.
    nose = (p["head"][0] + HEAD_R + 6, p["head"][1] + 8)
    cv2.circle(img, _pt(nose), 12 * SS, OUTLINE, -1, cv2.LINE_AA)
    leg("near", NEAR)
    arm("near", NEAR)
    return cv2.resize(img, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def render(dest: Path, seconds: int = 5) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = seconds * FPS
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{SIZE}x{SIZE}", "-r", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart",
        str(dest),
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(n):
        proc.stdin.write(draw((i % CYCLE_FRAMES) / CYCLE_FRAMES).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return dest


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "runs/j0/blockout/walk_side.mp4")
    render(out)
    strip = np.hstack([cv2.resize(draw(i / 8), (240, 240)) for i in range(8)])
    cv2.imwrite(str(out.with_name(out.stem + "_strip.png")), strip)
    print(out, f"{out.stat().st_size / 1e6:.2f} MB")
