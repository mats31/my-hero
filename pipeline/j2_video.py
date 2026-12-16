"""J2: one walk clip per hero and direction, from the hero's checked still views.

Made as the clips that worked at J0 and J1: two image references for identity
(the view being animated first, the front view second) and the grey mannequin
clip for the timing. The prompt is written from the hero sheet.

    python -m pipeline.j2_video cook side
    python -m pipeline.j2_video cook side --tag r2      # a second roll, kept beside the first
    python -m pipeline.j2_video librarian side --motion run   # J3: the run, same method, its own template

Each call is paid (27.5 credits at the launch rate of December 2026, 55 at list price;
`--dry` prints the expected cost). The BFL client
refuses to send anything that would cross the ceiling in `ledger/budget.json`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline import bfl, sprites

ROOT = Path(__file__).resolve().parent.parent
HEROES = ROOT / "runs" / "j2" / "heroes"
TEMPLATES = ROOT / "runs" / "j0" / "blockout3d"

# What changes between the walk and the run: the mannequin clip copied, its cycle length in
# frames, and the words for the motion. The run template is made by `pipeline.blockout_run`.
MOTIONS = {
    "walk": {
        "templates": TEMPLATES, "period": 24, "noun": "walk", "going": "walking", "spot": "walks on the spot",
        "steps": "moving in small crisp steps", "audio": "soft even footsteps",
    },
    "run": {
        "templates": ROOT / "runs" / "j3" / "run_template", "period": 16, "noun": "run", "going": "running",
        "spot": "runs on the spot", "audio": "quick light footsteps",
        "steps": "moving in quick crisp steps, leaning forward, both feet off the ground between steps",
    },
}

FACING = {
    "side": "in strict side view facing right",
    "front": "seen from the front, walking towards the viewer",
    "back": "seen from behind, walking away from the viewer",
}
SECOND_REFERENCE = {
    "side": "image 2 shows the same character from the front",
    "front": "image 2 shows the same character from the side",
    "back": "image 2 shows the same character from the front",
}
# The arm that carries the object stays still, so the object does not smear or vanish during
# the arm swing (J0). Which hand it is comes from the still: the first version of this text
# asked for "the far hand" in the side view, the model ignored it and followed the picture,
# which is the only reason the object stayed in the same hand as in the front view (J2 review).
CARRY = "exactly as in image 1, in the same hand, with that arm bent and held steady. Only the other arm swings"


def prompt(bible: dict, view: str, motion: str = "walk") -> str:
    m = MOTIONS[motion]
    # The second reference of a back view is the front view, where the object is on the other
    # side of the picture. One back clip of six copied that side and swapped hands, so the side
    # is now spelled out.
    where = ""
    if view == "back" and bible.get("prop_side") in ("left", "right"):
        where = f" The {bible['prop']} is on the {'right' if bible['prop_side'] == 'left' else 'left'} side of the picture, as in image 1, not as in image 2, and never changes hands: the other hand is empty for the whole clip."
    look = f"{bible['head']}, {bible['top']}, {bible['bottom']}, {bible['feet']}"
    return (
        f"Video 1 is the {m['noun']} timing and body motion only, not its grey mannequin or its grey "
        f"background. The character from image 1 ({SECOND_REFERENCE[view]}), a clay and felt "
        f"stop-motion puppet with the same face, {look} and {bible['prop']}, performs exactly the "
        f"same {m['noun']} in place as video 1, step for step with the same timing, "
        f"{FACING[view].replace('walking', m['going'])}. "
        "Wide full-body shot: the whole character, from the top of the head to the soles of the "
        "feet, stays inside the frame at all times, centered, at the same position and scale as "
        "the mannequin in video 1, with empty green space above the head and below the feet. "
        f"The character carries the {bible['prop']} {CARRY}; the {bible['prop']} stays fully "
        f"visible for the whole clip.{where} The character {m['spot']} as if on a treadmill and "
        "never travels across the frame. Stop-motion puppet animation of the clay and felt figure "
        f"from image 1, with exactly the same materials, {m['steps']}. Plain solid "
        "uniform green chroma key background. Static locked-off camera, no zoom, no pan, no cuts. "
        "The plain green background stays perfectly uniform and unchanged for the whole clip: no "
        "floor, no ground line, no cast shadow, no particles. Constant flat lighting. "
        f"Audio: {m['audio']} only, no music, no voice."
    )


def build_atlas(slug: str, view: str, tag: str = "", motion: str = "walk") -> dict:
    """Cut-out, loop and packing for one clip. Free, and repeatable when the cut-out code changes."""
    folder = HEROES / slug
    name = f"{motion}_{view}{'_' + tag if tag else ''}"
    # Repairs decided after looking at a clip, kept beside the hero: {"walk_back": {"mirror": true}}
    fixes = json.loads((folder / "fixes.json").read_text()) if (folder / "fixes.json").exists() else {}
    # The mannequin's cycle is 24 frames for the walk, 16 for the run; the loop is cut on that period.
    return sprites.build(
        folder / "video" / f"{name}.mp4", folder / "atlas", name, period=MOTIONS[motion]["period"], cell_h=512, phase_lock=True,
        profile=view == "side", mirror=bool(fixes.get(name, {}).get("mirror")),
    )  # fmt: skip


def run(slug: str, view: str, tag: str = "", motion: str = "walk") -> dict:
    folder = HEROES / slug
    bible = json.loads((folder / "bible.json").read_text())
    other = "side" if view == "front" else "front"
    name = f"{motion}_{view}{'_' + tag if tag else ''}"
    entry = bfl.generate_video(
        prompt(bible, view, motion), folder / "video" / f"{name}.mp4", label=f"{'j2' if motion == 'walk' else 'j3'}/{slug}/{name}",
        references=[("image", folder / f"{view}.png"), ("image", folder / f"{other}.png"),
                    ("video", MOTIONS[motion]["templates"] / f"{motion}_{view}.mp4")],
        mode="fast", resolution="hd", duration=5, aspect_ratio="1:1",
    )  # fmt: skip
    if entry["status"] == "Ready":
        atlas = build_atlas(slug, view, tag, motion)
        entry["atlas"] = {k: atlas.get(k) for k in ("frameCount", "groundSpeed", "cell")}
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("slug")
    parser.add_argument("view", choices=list(FACING))
    parser.add_argument("--tag", default="")
    parser.add_argument("--motion", default="walk", choices=list(MOTIONS))
    parser.add_argument("--dry", action="store_true", help="print the prompt and the expected cost, send nothing")
    args = parser.parse_args()
    if args.dry:
        bible = json.loads((HEROES / args.slug / "bible.json").read_text())
        print(prompt(bible, args.view, args.motion))
        print("expected cost:", bfl.estimate("fast", "hd", 5, True), "| spent:", bfl.spent(), "| ceiling:", bfl.cap())
    else:
        result = run(args.slug, args.view, args.tag, args.motion)
        print(json.dumps({k: result.get(k) for k in ("label", "status", "expected_cost", "cost", "seconds", "file", "error", "atlas")}, indent=2))


def frames_sheet(slug: str, view: str, tag: str = "", count: int = 6) -> Path:
    """Raw frames spread over the clip, side by side, to look at before trusting the numbers."""
    import cv2
    import numpy as np

    name = f"walk_{view}{'_' + tag if tag else ''}"
    frames, _ = sprites.read_frames(HEROES / slug / "video" / f"{name}.mp4")
    picks = [frames[i] for i in np.linspace(0, len(frames) - 1, count).astype(int)]
    row = np.hstack([cv2.resize(f, (480, 480), interpolation=cv2.INTER_AREA) for f in picks])
    dest = HEROES / slug / "video" / f"{name}_frames.jpg"
    cv2.imwrite(str(dest), row[:, :, :3] if row.shape[2] == 4 else row, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return dest
