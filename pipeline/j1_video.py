"""J1 experiment: does each style track survive being animated?

One side walk per style, made exactly as the J0 clips that worked: two image
references for identity (side and front view in that style) and the mannequin
clip for timing. Only the style sentence changes between requests.

Usage:
    python -m pipeline.j1_video pixel ink gouache clay
    python -m pipeline.j1_video clay --tag r2
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline import bfl

ROOT = Path(__file__).resolve().parent.parent
STYLES_DIR = ROOT / "runs/j1/styles"
TEMPLATE = ROOT / "runs/j0/blockout3d/walk_side.mp4"
OUT = ROOT / "runs/j1/video"

LOOK = {
    "pixel": (
        "Pixel art game sprite animation with large square pixels, hard pixel edges and a limited "
        "palette, in exactly the drawing style of image 1."
    ),
    "ink": (
        "Flat-colour cartoon sprite animation with thick black brush outlines, one hard shadow tone "
        "and no gradients, in exactly the drawing style of image 1."
    ),
    "gouache": (
        "Gouache-painted sprite animation with matte flat shapes and no outlines, in exactly the "
        "painting style of image 1. The paint texture stays still on the shapes and does not flicker."
    ),
    "clay": (
        "Stop-motion puppet animation of the clay and felt figure from image 1, with exactly the "
        "same materials, moving in small crisp steps."
    ),
}

PROMPT = (
    "Video 1 is the walk timing and body motion only, not its grey mannequin or its grey "
    "background. The character from image 1 (image 2 shows the same character from the front), "
    "with the same face, white braids, indigo hooded cloak, cream tunic, brown boots and brass "
    "lantern, performs exactly the same walk in place as video 1, step for step with the same "
    "timing, in strict side view facing right. Wide full-body shot: the whole character, from the "
    "top of her hood to the soles of her boots, stays inside the frame at all times, centered, at "
    "the same position and scale as the mannequin in video 1, with empty green space above the "
    "hood and below the boots. She carries the lit brass lantern in her far hand, held steady in "
    "front of her with a bent arm; the lantern stays fully visible for the whole clip and sways "
    "slightly. Only her near arm swings. She walks on the spot as if on a treadmill and never "
    "travels across the frame. {look} Plain solid uniform green chroma key background. Static "
    "locked-off camera, no zoom, no pan, no cuts. The plain green background stays perfectly "
    "uniform and unchanged for the whole clip: no floor, no ground line, no cast shadow, no "
    "particles. Constant flat lighting. The lantern flame is lit but gives off no glow or halo. "
    "Audio: soft even footsteps only, no music, no voice."
)


def run(style: str, tag: str = "") -> dict:
    name = f"walk_side_{style}{'_' + tag if tag else ''}"
    refs = [
        ("image", STYLES_DIR / style / "summoner_side_s2.png"),
        ("image", STYLES_DIR / style / "summoner_front_s1.png"),
        ("video", TEMPLATE),
    ]
    return bfl.generate_video(
        PROMPT.format(look=LOOK[style]), OUT / f"{name}.mp4", label=f"j1/{name}",
        references=refs, mode="fast", resolution="hd", duration=5, aspect_ratio="1:1",
    )  # fmt: skip


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("styles", nargs="+", choices=list(LOOK))
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    for style in args.styles:
        entry = run(style, args.tag)
        print(json.dumps({k: entry.get(k) for k in (
            "label", "status", "expected_cost", "cost", "seconds", "file", "error",
        )}, indent=2), flush=True)  # fmt: skip
        if entry["status"] == "Ready" and abs(float(entry["cost"]) - entry["expected_cost"]) > 0.5:
            raise SystemExit(f"Cost mismatch on {entry['label']}. Stopping before any further call.")
