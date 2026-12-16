"""Run template: the grey mannequin of `blockout3d`, running in place.

Same idea as the walk template: one clock for the three views, planted feet that slide back
at a constant speed (so the model copies a foot that does not skate), a carrying arm that
stays bent. What makes it a run and not a fast walk:

- each foot is on the ground for 38 % of the cycle, so both are in the air between steps;
- the body is lowest when a foot is under it and highest in the air (a walk is the opposite);
- the trunk leans forward, the free arm is bent at the elbow and swings wide;
- the heel kicks up behind after the push.

The cycle is 16 frames at 24 a second: 1.5 strides a second. Sixteen because the page keeps
one frame in two, which leaves the classic eight-frame run.

    python -m pipeline.blockout_run runs/j3/run_template
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import cv2
import numpy as np

from pipeline.blockout import CX, FOREARM, GROUND_Y, HEAD_R, HIP_H, TORSO, UPPER_ARM, _smooth, two_bone
from pipeline.blockout3d import FOOT_W, HIP_W, SHOULDER_W, VIEWS, draw, render

CYCLE_FRAMES = 16
STRIDE = 210  # ground covered by a planted foot
STANCE = 0.38  # share of the cycle a foot spends on the ground
LIFT = 95  # how high the heel kicks behind
HIP = HIP_H - 14  # a runner sits a little lower, on bent legs
LAND = 0.35  # the foot lands this share of the stride ahead of the body, and pushes off the rest behind
LEAN = 0.2


def foot_target(phase: float) -> tuple[float, float, float]:
    """Ankle position (x, y) and foot pitch for a phase in [0, 1)."""
    phase %= 1.0
    if phase < STANCE:
        t = phase / STANCE
        push = max(0.0, (t - 0.7) / 0.3)
        return CX + STRIDE * (LAND - t), GROUND_Y - 22 - 22 * push, -0.15 * max(0.0, 1 - t / 0.2) + 0.6 * push
    t = (phase - STANCE) / (1.0 - STANCE)
    x = STRIDE * (LAND - 1 + _smooth(t))
    y = GROUND_Y - 22 - 22 * (1 - t) ** 2 - LIFT * math.sin(math.pi * t**0.75)
    pitch = 0.6 * (1 - t) + 0.5 * math.sin(math.pi * t) * (1 - t) - 0.15 * t
    return CX + x, y, pitch


def pose(phase: float, prop: str = "left") -> dict[str, tuple[float, float, float]]:
    """Joints as (lat, h, s), like `blockout3d.pose`."""
    bob = -12 * math.cos(4 * math.pi * (phase - STANCE / 2))
    hip_h = 22 + HIP + bob
    sway = 6 * math.sin(2 * math.pi * (phase - STANCE / 2))
    twist = 0.26 * math.sin(2 * math.pi * phase + 0.9)
    hip = (sway, hip_h, -14.0)
    neck = (sway * 0.5, hip_h + TORSO * math.cos(LEAN), hip[2] + TORSO * math.sin(LEAN))
    j: dict[str, tuple[float, float, float]] = {"hip": hip, "neck": neck, "head": (neck[0], neck[1] + HEAD_R * 0.82, neck[2] + 20)}
    for side, sign, offset in (("r", -1.0, 0.0), ("l", 1.0, 0.5)):
        ax, ay, pitch = foot_target(phase + offset)
        kx, ky = two_bone((CX + hip[2], GROUND_Y - hip_h), (ax, ay))
        s_a, h_a = ax - CX, GROUND_Y - ay
        j[f"hip_{side}"] = (sway + sign * HIP_W, hip_h, hip[2])
        j[f"knee_{side}"] = (sway * 0.5 + sign * (HIP_W + 2), GROUND_Y - ky, kx - CX)
        j[f"ankle_{side}"] = (sign * FOOT_W, h_a, s_a)
        j[f"toe_{side}"] = (sign * (FOOT_W + 8), h_a - 14 - 58 * math.sin(pitch), s_a + 58 * math.cos(pitch))
        j[f"heel_{side}"] = (sign * FOOT_W, h_a - 14 + 20 * math.sin(pitch), s_a - 20 * math.cos(pitch))

        shoulder = (neck[0] + sign * SHOULDER_W * math.cos(twist), neck[1] - 26, neck[2] - 4 - sign * SHOULDER_W * math.sin(twist))
        if prop == {"l": "left", "r": "right"}[side]:
            upper = 0.30 + 0.06 * math.sin(4 * math.pi * phase)
            fore = 1.0 + 0.08 * math.sin(4 * math.pi * phase + 0.6)
            spread = 22.0
        else:
            upper = -0.95 * math.sin(2 * math.pi * (phase + offset) + 0.9)
            fore = upper + 1.25  # the elbow stays bent
            spread = 16.0
        elbow = (shoulder[0] + sign * spread, shoulder[1] - UPPER_ARM * math.cos(upper), shoulder[2] + UPPER_ARM * math.sin(upper))
        hand = (elbow[0] + sign * 4, elbow[1] - FOREARM * math.cos(fore), elbow[2] + FOREARM * math.sin(fore))
        j[f"shoulder_{side}"], j[f"elbow_{side}"], j[f"hand_{side}"] = shoulder, elbow, hand
    return j


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--prop", default="left", choices=["left", "right", "none"])
    args = ap.parse_args()
    rows = []
    for view in VIEWS:
        clip = render(args.out_dir / f"run_{view}.mp4", view, args.prop, pose_fn=pose, cycle=CYCLE_FRAMES)
        rows.append(np.hstack([cv2.resize(draw(i / 8, view, args.prop, pose), (240, 240)) for i in range(8)]))
        print(clip)
    cv2.imwrite(str(args.out_dir / "run_views_strip.png"), np.vstack(rows))
