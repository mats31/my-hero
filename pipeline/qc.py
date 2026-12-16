"""J2: quality control of a hero's walk clips (step 6 of the pipeline).

Three questions are asked of a clip: is it the same character in every direction, does the
loop close, do the feet slide. Two of them are measured, and so is half of the third:

    loop     seam and drift numbers from the loop search (no judgement needed)
    feet     how steadily the planted foot retreats, side view (no judgement needed)
    palette  colours of the cut-out, clip against still, direction against direction
    agent    closed questions to the local vision model on frames of the loop: the ones
             asked of the stills (face, eye count, object, one character, no writing)
             and one per line of the hero sheet (hat, top, legs)

    python -m pipeline.qc cook                # the three directions
    python -m pipeline.qc cook --as keeper    # control: cook's clips against keeper's sheet

Everything is written to `runs/j2/heroes/<slug>/qc.json`. A direction that fails is the
one to roll again (`python -m pipeline.j2_video <slug> <view> --tag r2`).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from pipeline import sprites
from pipeline.hero import PROMPTS, QUESTIONS, prop_side, seen_from_behind
from pipeline.llm import LocalModel

ROOT = Path(__file__).resolve().parent.parent
HEROES = ROOT / "runs" / "j2" / "heroes"
VIEWS = ["side", "front", "back"]

# Limits. Each is set from what the nine J2 clips and the controls measured.
MAX_SEAM = 0.5  # the jump at the loop point, as a share of a normal frame-to-frame change
# Sideways creep over one cycle, in source pixels, before correction. The atlas builder spreads
# the creep over the cycle, so a couple of pixels cost nothing (1.9 px: the corrected loop
# wraps with a step of 0.94 of a normal one). Past about 0.6 % of the frame per cycle the
# figure is travelling, not walking on the spot.
MAX_DRIFT = 6.0
# The step from the last frame of the finished loop back to the first, against the median
# step inside the loop. Twelve good loops: 0.43 to 1.58. The one bad loop made so far: 3.21.
MAX_WRAP = 2.0
MAX_HEIGHT_SWING = 0.10  # the figure's height may breathe this much over the cycle (good clips: 0.03 to 0.06)
MAX_PALETTE = 0.45  # colour distance between two cut-outs of the same hero (0 same, 1 disjoint)
MAX_FOOT_SLIP = 0.012  # mean slip of the planted foot per frame, in body heights
MAX_PEG_REMOVED = 400  # source pixels per frame the spike cleaner may take (the nine clips: 25 to 100); more means it is eating a thin object
MAX_SPILL = 0.12  # share of the figure that was tinted by the backdrop before correction

SHEET_QUESTIONS = {
    # asked on every direction; the expected answer is yes
    "head": "Is the character wearing or showing this on its head: {value}?",
    "top": "Is the character wearing this on its upper body: {value}?",
    "bottom": "Is the character wearing this on its legs: {value}?",
}


def cycle_frames(slug: str, view: str, tag: str = "") -> tuple[list[np.ndarray], list[np.ndarray], dict]:
    """The loop's raw frames, their cut-outs, and the atlas record."""
    name = f"walk_{view}{'_' + tag if tag else ''}"
    atlas = json.loads((HEROES / slug / "atlas" / f"{name}.json").read_text())
    raw, _ = sprites.read_frames(HEROES / slug / "video" / f"{name}.mp4")
    start, period = atlas["source"]["loop"]["start"], atlas["source"]["loop"]["period"]
    if atlas["source"].get("mirrored"):
        raw = [np.ascontiguousarray(f[:, ::-1]) for f in raw]
    raw = raw[start : start + period]
    bg = sprites.background_colour(raw[0])
    shadows = bool(atlas["source"].get("cast_shadow", False))
    return raw, [sprites.matte(f, bg, shadows=shadows) for f in raw], atlas


def palette(cut: np.ndarray) -> np.ndarray:
    """Colours of the opaque pixels as a coarse Lab histogram. Lightness is binned wider
    than hue so a slightly brighter clip is still the same costume."""
    solid = cut[..., 3] > 200
    lab = cv2.cvtColor(cut[..., :3], cv2.COLOR_BGR2LAB)[solid].astype(np.float32)
    hist, _ = np.histogramdd(lab, bins=(5, 10, 10), range=((0, 256), (88, 178), (88, 178)))
    return (hist / max(hist.sum(), 1.0)).ravel()


def palette_distance(a: np.ndarray, b: np.ndarray) -> float:
    return float(1.0 - np.minimum(a, b).sum())


def foot_slip(cycle: list[np.ndarray]) -> dict:
    """Side view: does the planted foot retreat at a steady speed?

    The world scrolls at one speed (the atlas's groundSpeed). Whenever the leading foot
    retreats faster or slower than that, it slides on the ground by the difference.
    """
    boxes = np.array([sprites._bbox(f[..., 3]) for f in cycle])
    foot, top = int(boxes[:, 3].max()), int(boxes[:, 1].min())
    band = max(4, int(0.03 * (foot - top)))
    front = np.array([sprites._leading_foot(f[foot - band : foot, :, 3] > 128, foot - top) for f in cycle])
    steps = np.roll(front, -1) - front
    stance = -steps[np.isfinite(steps) & (steps < -0.5)]
    if len(stance) < 4:
        return {"stance_frames": int(len(stance)), "slip_per_frame": None}
    speed = float(np.median(stance))
    return {
        "stance_frames": int(len(stance)),
        "ground_px_per_frame": round(speed, 2),
        "slip_per_frame": round(float(np.mean(np.abs(stance - speed))) / (foot - top), 4),
    }


def measure(slug: str, view: str, tag: str = "") -> tuple[dict, list[np.ndarray], list[np.ndarray]]:
    raw, cut, atlas = cycle_frames(slug, view, tag)
    loop, src = atlas["source"]["loop"], atlas["source"]
    boxes = np.array([sprites._bbox(f[..., 3]) for f in cut])
    h, w = cut[0].shape[:2]
    heights = boxes[:, 3] - boxes[:, 1]
    # Measured on the loop as it will be played: stabilised, cropped, scaled.
    sheet = cv2.imread(str(HEROES / slug / "atlas" / atlas["image"]), cv2.IMREAD_UNCHANGED)
    sig = np.stack([sprites._signature(sheet[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]]) for f in atlas["frames"]])
    steps = [float(np.mean(np.abs(sig[(i + 1) % len(sig)] - sig[i]))) for i in range(len(sig))]
    out = {
        "wrap_step": round(steps[-1] / float(np.median(steps[:-1])), 2),
        "seam_ratio": round(loop["seam_ratio"], 3),
        "drift_px_per_cycle": round(src["drift_px_per_cycle"], 2),
        "inside_frame": bool(boxes[:, 0].min() > 4 and boxes[:, 1].min() > 4 and boxes[:, 2].max() < w - 4 and boxes[:, 3].max() < h - 4),
        "height_swing": round(float((heights.max() - heights.min()) / heights.mean()), 3),
    }
    # The cut-out itself. A cast shadow means the shadow remover ran, and it can eat dark soles.
    out["cast_shadow"] = bool(src.get("cast_shadow", False))
    out["pegs_removed_px"] = src.get("peg_px_per_frame")
    out["spill_share"] = src.get("spill_share")
    if view == "side":
        out["feet"] = foot_slip(cut)
    return out, raw, cut


def legs_only(garment: str) -> str:
    """The BOTTOM line without the footwear it sometimes drags in ("tucked into ... boots"):
    the shoes have their own line, and the two can disagree."""
    return garment.split(" tucked into ")[0]


def ask_frames(model: LocalModel, frames: dict[str, Path], bible: dict, view: str, still: Path | None = None) -> dict:
    """Closed questions on a few frames of the loop. A question fails when most frames fail it:
    one odd frame in a stride (an eye hidden by the hat for a moment) is not a wrong clip."""
    system = (PROMPTS / "agent_qc.txt").read_text()
    asked: dict[str, tuple[str, str]] = {}
    for template, expected in QUESTIONS.items():
        if expected[view] is not None:
            asked[template.format(prop=f"a {bible['prop']}")] = (expected[view], "still")
    for key, template in SHEET_QUESTIONS.items():
        if key == "head" and view == "back" and "beard" in bible[key]:
            continue
        # The back view is not asked about what is pinned on the chest.
        value = seen_from_behind(bible[key]) if view == "back" else bible[key]
        value = legs_only(value) if key == "bottom" else value
        asked[template.format(value=value)] = ("yes", "sheet")
    answers, failed, upstream = {}, [], []
    for question, (expected, _) in asked.items():
        how = system.replace("one word: yes or no", "one number") if question.startswith("How many") else system
        got = [model.ask(how, question, image=path, max_length=6).lower().strip(" .") for path in frames.values()]
        answers[question] = got
        wrong = sum(not g.startswith(expected) for g in got)
        if wrong * 2 > len(got):
            # Is the clip at fault, or what it was made from? The same question is put to the
            # still. If the still fails it too, another clip from that still will not help.
            on_still = model.ask(how, question, image=still, max_length=6).lower().strip(" .") if still else expected
            answers[question + " [still]"] = on_still
            if on_still.startswith(expected):
                failed.append(f"{question} -> {got} (expected {expected})")
            else:
                upstream.append(f"{question} -> clip {got}, still {on_still!r} (expected {expected}): the sheet and the still disagree")
    if view in ("front", "back"):
        answers["prop side"] = [prop_side(model, path, bible) for path in frames.values()]
    return {"answers": answers, "failed": failed, "upstream": upstream}


def run(slug: str, sheet_of: str | None = None, model: LocalModel | None = None, tags: dict[str, str] | None = None) -> dict:
    """Check the three directions of `slug`. With `sheet_of`, the sheet and the stills of another
    hero are used instead: a control that must fail."""
    folder, ref = HEROES / slug, HEROES / (sheet_of or slug)
    bible = json.loads((ref / "bible.json").read_text())
    model = model or LocalModel()
    tags = tags or {}
    report: dict = {"slug": slug, "sheet": sheet_of or slug, "views": {}, "failed": [], "upstream": []}
    palettes: dict[str, np.ndarray] = {}
    work = folder / "qc"
    work.mkdir(exist_ok=True)
    for view in VIEWS:
        m, raw, cut = measure(slug, view, tags.get(view, ""))
        failed = []
        if m["seam_ratio"] > MAX_SEAM:
            failed.append(f"loop does not close (seam {m['seam_ratio']})")
        if m["wrap_step"] > MAX_WRAP:
            failed.append(f"the finished loop jumps where it wraps ({m['wrap_step']} times a normal step)")
        if abs(m["drift_px_per_cycle"]) > MAX_DRIFT:
            failed.append(f"figure creeps {m['drift_px_per_cycle']} px per cycle")
        if not m["inside_frame"]:
            failed.append("figure touches the edge of the frame")
        if m["height_swing"] > MAX_HEIGHT_SWING:
            failed.append(f"figure changes size over the cycle ({m['height_swing']:.0%})")
        if m["cast_shadow"]:
            failed.append("the backdrop carries a cast shadow: soles may be cut")
        if (m["pegs_removed_px"] or 0) > MAX_PEG_REMOVED:
            failed.append(f"the spike cleaner removed {m['pegs_removed_px']} px per frame near the ground: a thin object may be cut")
        if (m["spill_share"] or 0) > MAX_SPILL:
            failed.append(f"the backdrop tints {m['spill_share']:.0%} of the figure")
        slip = m.get("feet", {}).get("slip_per_frame")
        if slip is not None and slip > MAX_FOOT_SLIP:
            failed.append(f"planted foot slips {slip:.1%} of the body height per frame")

        # Colours: the clip against the still it was made from.
        still = cv2.imread(str(ref / f"{view}.png"))
        still_cut = sprites.matte(still, sprites.background_colour(still))
        palettes[view] = np.mean([palette(c) for c in cut[:: max(1, len(cut) // 6)]], axis=0)
        m["palette_vs_still"] = round(palette_distance(palettes[view], palette(still_cut)), 3)
        if m["palette_vs_still"] > MAX_PALETTE:
            failed.append(f"colours differ from the {view} still ({m['palette_vs_still']})")

        # The agent looks at three moments of the stride.
        frames = {}
        for k in (0, len(raw) // 3, 2 * len(raw) // 3):
            path = work / f"{view}_{k:02d}.png"
            cv2.imwrite(str(path), raw[k])
            frames[f"{k:02d}"] = path
        agent = ask_frames(model, frames, bible, view, still=ref / f"{view}.png")
        failed += agent["failed"]
        # `failed`: this clip is wrong and another roll may fix it. `upstream`: the fault is in
        # the sheet or the still, a new clip would repeat it; it is reported, not re-rolled.
        report["views"][view] = {"measured": m, "agent": agent["answers"], "failed": failed, "upstream": agent["upstream"], "passed": not failed}
        report["failed"] += [f"{view}: {f}" for f in failed]
        report["upstream"] += [f"{view}: {f}" for f in agent["upstream"]]

    # The object stays in one hand: seen from the front and from behind it is on opposite sides.
    sides = {v: report["views"][v]["agent"].get("prop side", []) for v in ("front", "back")}
    for v in sides:
        sides[v] = max(set(sides[v]), key=sides[v].count) if sides[v] else "unknown"
    report["prop_side"] = sides
    if sides["front"] == sides["back"] and sides["front"] in ("left", "right"):
        report["failed"].append(f"the object changes hands: on the {sides['front']} of the picture both from the front and from behind")

    # Colours: direction against direction (the face is missing from the back, the rest is shared).
    report["palette_between_views"] = {
        f"{a}-{b}": round(palette_distance(palettes[a], palettes[b]), 3) for a, b in (("side", "front"), ("front", "back"), ("side", "back"))
    }
    # Front and back are each compared with the side view, which shows a bit of both. Front
    # against back is reported and not judged: a hero in a cape is all cape and hair from
    # behind (the first caped hero measured 0.49 front to back, 0.28 and 0.37 against her side).
    for pair in ("side-front", "side-back"):
        d = report["palette_between_views"][pair]
        if d > MAX_PALETTE:
            report["failed"].append(f"{pair}: the two directions do not share their colours ({d})")
    report["passed"] = not report["failed"]
    report["agent_calls"] = len(model.calls)
    if sheet_of is None:
        (folder / "qc.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("slug")
    parser.add_argument("--as", dest="sheet_of", default=None, help="use another hero's sheet and stills (a control that must fail)")
    args = parser.parse_args()
    result = run(args.slug, args.sheet_of)
    for view, r in result["views"].items():
        print(view, "PASS" if r["passed"] else "FAIL", r["measured"])
        for f in r["failed"]:
            print("   -", f)
    print("between views:", result["palette_between_views"])
    print("PASSED" if result["passed"] else "FAILED", "|", result["agent_calls"], "questions asked")
