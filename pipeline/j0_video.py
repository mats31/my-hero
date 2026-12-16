"""J0 experiment: one hero, one walk direction, three ways to ask FLUX 3.1 Video.

A. start_frame   the clip opens on the exact side-view still
B. references    the side view and the turnaround sheet steer identity
C. motion        as B, plus the mannequin walk as a video reference for timing
F. front walk    the C method seen from the front, with a mannequin that carries a prop
K. back walk     the same from behind

Every clip: 5 seconds, hd, 1:1 (960 x 960), fast mode.
Nothing is sent unless `ledger/budget.json` holds an approved ceiling.

Usage:
    python -m pipeline.j0_video A        # one approach
    python -m pipeline.j0_video A B C    # several, in order
    python -m pipeline.j0_video C --mode quality --tag q1
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline import bfl

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "runs/j0/ref"
SIDE = REF / "hero_side.png"
SHEET = REF / "hero_sheet.png"
BLOCKOUT = ROOT / "runs/j0/blockout/walk_side.mp4"
OUT = ROOT / "runs/j0/video"
REF2 = ROOT / "runs/j0/ref2"  # front and back views redrawn from the side view
BLOCKOUT3D = ROOT / "runs/j0/blockout3d"

SHOT = (
    "Static locked-off camera, strict side view, no zoom, no pan, no cuts. "
    "The plain green background stays perfectly uniform and unchanged for the whole clip: "
    "no floor, no ground line, no cast shadow, no particles. Constant flat lighting. "
    "The lantern flame is lit but gives off no glow or halo. "
    "Audio: soft even footsteps only, no music, no voice."
)

PROMPTS = {
    "A": (
        "The character walks in place toward the right, as if on a treadmill: a steady, even "
        "walk cycle of two steps per second, legs stepping clearly, the free arm swinging, the "
        "lantern swaying slightly in her hand, the cloak moving with each step. She stays centered "
        "at the same size and never travels across the frame. Hand-painted 2D game sprite animation, "
        "same drawing style in every frame. " + SHOT
    ),
    "B": (
        "Hand-painted 2D game sprite animation of the character from image 1, with the same face, "
        "white braids, indigo hooded cloak, cream tunic, brown boots and brass lantern; image 2 is "
        "her turnaround sheet. Full body, strict side view facing right, centered with margin above "
        "the head and below the feet. She walks in place toward the right, as if on a treadmill: a "
        "steady, even walk cycle of two steps per second, legs stepping clearly, the free arm "
        "swinging, the lantern swaying slightly, the cloak moving with each step. She never travels "
        "across the frame. Plain solid uniform green chroma key background. " + SHOT
    ),
    "C": (
        "Video 1 is the walk timing and body motion only, not its grey mannequin or its grey "
        "background. The character from image 1 (image 2 is her turnaround sheet), with the same "
        "face, white braids, indigo hooded cloak, cream tunic, brown boots and brass lantern, "
        "performs exactly the same walk in place as video 1, step for step with the same timing, "
        "in strict side view facing right, full body, centered at the same position and scale as "
        "the mannequin. Hand-painted 2D game sprite animation. She never travels across the frame. "
        "Plain solid uniform green chroma key background. " + SHOT
    ),
}

_MOTION = (
    "Video 1 is the walk timing and body motion only, not its grey mannequin or its grey "
    "background. The character from image 1 (image 2 shows the same character from the side), "
    "with the same face, white braids, indigo hooded cloak, cream tunic, brown boots and brass "
    "lantern, performs exactly the same walk in place as video 1, step for step with the same "
    "timing, {view}. Wide full-body shot: the whole character, from the top of her hood to "
    "the soles of her boots, stays inside the frame at all times, centered, at the same position "
    "and scale as the mannequin in video 1, with empty green space above the hood and below the "
    "boots. She carries the lit brass lantern in her left hand, "
    "{hand}, held steady with a bent arm; the lantern stays fully visible for the whole clip and "
    "sways slightly. Only her other arm swings. She walks on the spot as if on a treadmill: she "
    "never comes closer to the camera or moves away from it, never grows or shrinks, never "
    "travels across the frame. Hand-painted 2D game sprite animation. Plain solid uniform green "
    "chroma key background. "
)
PROMPTS["F"] = _MOTION.format(
    view="in strict front view, facing the camera", hand="on the right side of the frame"
) + SHOT.replace("strict side view", "strict front view")
PROMPTS["K"] = _MOTION.format(
    view="in strict back view, seen from behind and facing away from the camera",
    hand="on the left side of the frame",
).replace("the same face, white braids, ", "the same ") + SHOT.replace("strict side view", "strict back view")


def run(approach: str, mode: str, tag: str) -> dict:
    view = {"F": "front", "K": "back"}.get(approach, "side")
    name = f"walk_{view}_{approach}_{mode}{'_' + tag if tag else ''}"
    kwargs: dict = {}
    if approach == "A":
        kwargs["start_frame"] = SIDE
    elif approach == "B":
        kwargs["references"] = [("image", SIDE), ("image", SHEET)]
    elif approach == "C":
        kwargs["references"] = [("image", SIDE), ("image", SHEET), ("video", BLOCKOUT)]
    elif approach == "F":
        kwargs["references"] = [("image", REF2 / "hero_front.png"), ("image", SIDE), ("video", BLOCKOUT3D / "walk_front.mp4")]
    elif approach == "K":
        kwargs["references"] = [("image", REF2 / "hero_back.png"), ("image", SIDE), ("video", BLOCKOUT3D / "walk_back.mp4")]
    else:
        raise ValueError(approach)
    return bfl.generate_video(
        PROMPTS[approach], OUT / f"{name}.mp4", label=f"j0/{name}",
        mode=mode, resolution="hd", duration=5, aspect_ratio="1:1", **kwargs,
    )  # fmt: skip


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("approaches", nargs="+", choices=["A", "B", "C", "F", "K"])
    ap.add_argument("--mode", default="fast", choices=["fast", "quality"])
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    for a in args.approaches:
        entry = run(a, args.mode, args.tag)
        print(json.dumps({k: entry.get(k) for k in (
            "label", "status", "expected_cost", "cost", "seconds", "file", "balance_after", "error",
        )}, indent=2))  # fmt: skip
        if entry["status"] == "Ready" and abs(float(entry["cost"]) - entry["expected_cost"]) > 0.5:
            raise SystemExit(
                f"Cost mismatch on {entry['label']}: expected {entry['expected_cost']}, "
                f"charged {entry['cost']}. Stopping before any further call."
            )
