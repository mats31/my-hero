"""J1, training set for the style LoRA: generate, clean, caption. Local and free.

The project allows two sources for training images: pictures its author owns, or
generations that have been sorted and retouched. This is the second kind.

Three stages, each a subcommand:

    generate   twelve heroes, three views each, drawn by Klein in the chosen style,
               every view from text.
    clean      drop the images rejected by eye (REJECT), cut every other figure out and put it back on one flat key green, centred
               at one scale. This removes the studio shadow and the uneven backdrop,
               so the LoRA learns "this puppet on flat green" and nothing else.
               Writes one caption per image.
    sheet      contact sheets for sorting by eye.

Captions describe what is in the picture, not how it looks: the look is what
the trigger word must come to mean.

Usage:
    python -m pipeline.j1_dataset generate [--seed 1] [--only hero ...]
    python -m pipeline.j1_dataset clean
    python -m pipeline.j1_dataset sheet
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from pipeline import sprites
from pipeline.j1_styles import COMMON, VIEWS
from pipeline.j1_styles import HEROES as FIRST_HEROES

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs/j1/dataset"
TRIGGER = "vqx"  # a made-up word the base model has no meaning for; no real word beside it

# Sorting by eye, 2026-12-14. Each entry is a generated image left out of training, and why.
REJECT = {
    "alchemist_back_s1": "moustache drawn on the back of the head",
    "falconer_back_s1": "bald head with a braid glued on",
    "falconer_back_s2": "same defect",
    "golem_back_s1": "dark hole in the middle of the back",
    "golem_front_s2": "chest runes read as Latin letters",
    "automaton_back_s1": "eye visible from behind, different costume",
    "bard_side_s2": "purple skin, unlike every other puppet",
}
KEY_BGR = (84, 172, 68)  # the flat green every cleaned image sits on
SIZE = 1024
FIGURE_H = 820  # height of every figure in the cleaned image, in pixels

# Twelve heroes chosen to differ in silhouette, build, age, palette and prop.
# No green anywhere: green is the key colour.
HEROES = {
    **FIRST_HEROES,
    "alchemist": (
        "a short, round old alchemist man with a bald head and a huge white moustache, round brass "
        "goggles pushed up on his forehead, a mustard-yellow apron over a grey shirt with rolled "
        "sleeves, a strap of small glass vials across his chest, holding a round flask of pink liquid "
        "in his right hand"
    ),
    "falconer": (
        "a slim falconer woman with a long black braid, a short crimson cape, a brown leather vest, "
        "tan trousers and tall boots, a thick leather glove on her raised left forearm with a small "
        "grey hawk perched on it"
    ),
    "smith": (
        "a very tall, broad-shouldered blacksmith woman with short red hair, a soot-stained dark "
        "leather apron over a sleeveless grey shirt, bare muscular arms, heavy boots, a big square "
        "hammer resting on her right shoulder"
    ),
    "bard": (
        "a lanky bard with a floppy wide-brimmed plum-coloured hat with a white feather, a patched "
        "sky-blue doublet, striped cream and red trousers and pointed shoes, holding a small round "
        "lute in both hands"
    ),
    "automaton": (
        "a small round brass clockwork automaton with a single glowing amber eye, a riveted "
        "barrel-shaped body, thin jointed legs, a wind-up key on its back and a tiny wrench in its "
        "right hand"
    ),
    "witch": (
        "an old hunched witch with a tall crooked black hat, a long nose, a grey knitted shawl and "
        "layered dark red skirts, leaning on a gnarled walking staff in her right hand, a wicker "
        "basket of red mushrooms on her left arm"
    ),
    "monk": (
        "a tall, thin bald monk in saffron-orange robes with a white sash, a string of large wooden "
        "beads around his neck, sandals, a long plain wooden staff held upright in his right hand"
    ),
    "rogue": (
        "a small fox-folk rogue with russet fur, big pointed ears, a white muzzle and a bushy "
        "white-tipped tail, a dark grey hooded cape, a leather satchel across the chest and a short "
        "curved dagger in the right hand"
    ),
    "golem": (
        "a massive stone golem made of stacked grey boulders with glowing pale blue runes carved into "
        "its chest, a tiny head with two blue dot eyes, enormous arms that reach its knees and short "
        "thick legs"
    ),
}

# Each view is drawn from text on its own. A style LoRA does not need the same individual
# from three sides, it needs the style from three sides. (Redrawing the side and back views
# from the front image was tried first: for most heroes Klein kept the body facing the viewer
# and only turned or erased the head.) Saying what each view shows works better than naming it.
VIEW_TEXT = {
    "front": "Full-body front view, facing the viewer, seen from very slightly above",
    "side": (
        "Full-body profile view, seen exactly from the side and facing the right edge of the image, "
        "the nose pointing right, only one eye visible, the body edge-on and both feet pointing right,"
    ),
    "back": (
        "Full-body back view, seen directly from behind and facing away from the viewer, showing the "
        "back of the head, the back of the clothes and the heels, with no face visible,"
    ),
}
# The clay sentence from the style test, plus the face rules of the puppets that were kept:
# without them some heroes come out as realistic action figures.
DATASET_STYLE = (
    "Handmade stop-motion puppet: a sculpted polymer clay figure with faint fingerprints and tool "
    "marks, a simple rounded head with a small button nose, two small glossy black bead eyes and no "
    "realistic facial detail, soft chunky hands, clothes of felt and stitched fabric, matte painted "
    "details, photographed in soft even studio light, in sharp focus."
)
VIEW_SEED = {"front": 0, "side": 100, "back": 200}


def generate(seed: int, only: list[str] | None) -> None:
    from pipeline.comfy import Comfy, klein_t2i

    comfy = Comfy()
    if not comfy.alive():
        raise SystemExit("ComfyUI is not running on 127.0.0.1:8188")
    raw = OUT / "raw"
    for hero, text in HEROES.items():
        if only and hero not in only:
            continue
        for view, lead in VIEW_TEXT.items():
            dest = raw / f"{hero}_{view}_s{seed}.png"
            if dest.exists():
                continue
            prompt = f"{lead} of {text}, {COMMON} {DATASET_STYLE}"
            meta = klein_t2i(comfy, prompt, dest, width=SIZE, height=SIZE, seed=seed + VIEW_SEED[view])
            print(hero, view, meta.get("seconds"), flush=True)


def clean_one(src: Path) -> tuple[np.ndarray, dict]:
    """Cut out, rescale to one figure height, centre on flat key green. Returns image and checks."""
    frame = cv2.imread(str(src))
    cut = sprites.matte(frame, sprites.background_colour(frame))
    # Small transparent islands inside the figure are deep crevices that took the backdrop's
    # tint and were keyed out. Fill them. Large ones (the gap between an arm and the body)
    # are real and stay.
    n, labels, stats, _ = cv2.connectedComponentsWithStats((cut[..., 3] < 128).astype(np.uint8), 4)
    edge = set(labels[0]) | set(labels[-1]) | set(labels[:, 0]) | set(labels[:, -1])
    for i in range(1, n):
        if i not in edge and stats[i, cv2.CC_STAT_AREA] < 2500:
            cut[labels == i, 3] = 255
    alpha = cut[..., 3]
    ys, xs = np.nonzero(alpha > 128)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    checks = {
        # A figure that touches the edge of the picture is cropped: reject.
        "touches_edge": bool(x0 <= 2 or y0 <= 2 or x1 >= frame.shape[1] - 2 or y1 >= frame.shape[0] - 2),
        "height_px": int(y1 - y0),
        "coverage": round(float((alpha > 128).mean()), 4),
    }
    crop = cut[y0:y1, x0:x1].astype(np.float32)
    scale = min(FIGURE_H / crop.shape[0], (SIZE - 80) / crop.shape[1])
    a = crop[..., 3:4] / 255.0
    pre = np.dstack([crop[..., :3] * a, crop[..., 3:4]])
    w, h = max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LANCZOS4
    small = cv2.resize(pre, (w, h), interpolation=interp)
    canvas = np.empty((SIZE, SIZE, 3), np.float32)
    canvas[:] = KEY_BGR
    top = (SIZE - FIGURE_H) // 2 + (FIGURE_H - h)  # feet on one common line
    left = (SIZE - w) // 2
    sa = np.clip(small[..., 3:4] / 255.0, 0, 1)
    canvas[top : top + h, left : left + w] = np.clip(small[..., :3], 0, 255) + canvas[top : top + h, left : left + w] * (1 - sa)
    return np.clip(canvas, 0, 255).astype(np.uint8), checks


def caption(hero: str, view: str) -> str:
    return f"{TRIGGER}, {VIEWS[view].lower()} of {HEROES[hero]}, standing upright, whole figure in frame, plain flat green background"


def clean() -> None:
    """Rebuild `train/` from `raw/`: every image not rejected, cleaned, with its caption."""
    import shutil

    dest = OUT / "train"
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    report = {}
    for src in sorted((OUT / "raw").glob("*.png")):
        hero, view, _ = src.stem.split("_", 2)
        if src.stem in REJECT:
            report[src.stem] = {"rejected": REJECT[src.stem]}
            continue
        img, checks = clean_one(src)
        if checks["touches_edge"]:
            report[src.stem] = {"rejected": "figure cropped by the frame", **checks}
            continue
        cv2.imwrite(str(dest / f"{src.stem}.png"), img)
        (dest / f"{src.stem}.txt").write_text(caption(hero, view) + "\n")
        report[src.stem] = checks
        flag = "  <- CROPPED" if checks["touches_edge"] else ""
        print(src.stem, checks, flag, flush=True)
    (OUT / "clean_report.json").write_text(json.dumps(report, indent=2))


def sheet() -> None:
    for folder in ("train",):
        files = sorted((OUT / folder).glob("*.png"))
        heroes = sorted({f.stem.split("_")[0] for f in files})
        rows = []
        for hero in heroes:
            row = []
            mine = [f for f in files if f.stem.startswith(f"{hero}_")]
            row = [cv2.resize(cv2.imread(str(f)), (240, 240), interpolation=cv2.INTER_AREA) for f in mine[:6]]
            row += [np.zeros((240, 240, 3), np.uint8)] * (6 - len(row))
            rows.append(np.hstack(row))
        for n in range(0, len(rows), 6):  # one hero per line, six heroes per sheet
            cv2.imwrite(str(OUT / f"sheet_{folder}_{n // 6 + 1}.png"), np.vstack(rows[n : n + 6]))
    print("sheets written to", OUT)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--only", nargs="*")
    sub.add_parser("clean")
    sub.add_parser("sheet")
    args = ap.parse_args()
    if args.cmd == "generate":
        generate(args.seed, args.only)
    elif args.cmd == "clean":
        clean()
    else:
        sheet()
