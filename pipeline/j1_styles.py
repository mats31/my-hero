"""J1, step one: art-direction tracks, generated locally with Klein. No paid call.

Each track is one sentence of style. Each hero is one sentence of content. Every
track draws the same three heroes, chosen to differ as much as possible in
silhouette, so a track is judged on one criterion: three very
different heroes that look like they come from the same game.

No artist, studio or game is named anywhere: styles are described by their
materials and rules (line, shading, palette, texture).

Usage:
    python -m pipeline.j1_styles                  # every track, every hero, front view
    python -m pipeline.j1_styles --styles ink clay --views front side --seed 3
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pipeline.comfy import Comfy, klein_t2i

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs/j1/styles"

HEROES = {
    "summoner": (
        "a young summoner woman with long white hair in two braids, a deep indigo hooded travelling "
        "cloak with brass clasps over a cream tunic, a brown leather belt, dark leggings and brown "
        "leather boots, holding a small lit brass lantern with amber glass in her left hand"
    ),
    "knight": (
        "a broad, heavy knight in dented rust-red enamelled plate armour with a closed visor and a "
        "short white plume, a tall kite shield painted with a plain white sun on the left arm and a "
        "short flanged mace in the right hand, a tattered cream tabard"
    ),
    "courier": (
        "a tall, lanky desert courier with a very wide conical straw hat hiding the eyes, an ochre "
        "poncho with a dark red border, wrapped forearms, loose dark blue trousers and sandals, a long "
        "spear with a red ribbon held upright in the right hand and a big rolled pack on the back"
    ),
}

VIEWS = {
    "front": "Full-body front view, facing the viewer, seen from very slightly above",
    "side": "Full-body strict side view facing right",
    "back": "Full-body back view, seen directly from behind",
}

# What every track shares: framing, proportions, and what the cut-out needs.
COMMON = (
    "standing upright with both feet on the ground, whole figure from head to feet inside the frame "
    "with margin, centered. Large head and compact body, about three and a half heads tall. "
    "Flat even lighting, no cast shadow, no glow, no halo. Plain solid uniform green chroma key "
    "background with a crisp edge between character and background, no green anywhere on the "
    "character, nothing else in the image, no text."
)

STYLES = {
    "pixel": (
        "Detailed pixel art game character sprite in the 16-bit tradition: large visible square pixels, "
        "hard pixel edges with no anti-aliasing and no blur, a limited palette of about twenty colours, "
        "a dark one-pixel outline, flat clusters of colour with two shadow steps, chunky readable shapes."
    ),
    "ink": (
        "Bold ink and flat colour cartoon game character sprite: thick confident black brush-pen "
        "outlines of varying width, completely flat colours with one hard-edged shadow tone, no "
        "gradients, no soft shading, no blush, simple angular shapes, small dot eyes, a limited "
        "palette of muted jewel tones."
    ),
    "gouache": (
        "Gouache-painted game character sprite with no outlines: flat opaque matte shapes, visible "
        "dry-brush texture and slightly uneven painted edges, simplified geometric forms, a tiny "
        "simple face, a limited warm palette, like a cut-paper and gouache picture-book figure."
    ),
    "clay": (
        "Handmade stop-motion puppet used as a game character sprite: a sculpted polymer clay figure "
        "with faint fingerprints and tool marks, clothes of felt and stitched fabric, matte painted "
        "details, small glossy bead eyes, photographed in soft even studio light, in sharp focus."
    ),
}


def prompt(style: str, hero: str, view: str) -> str:
    return f"{VIEWS[view]} of {HEROES[hero]}, {COMMON} {STYLES[style]}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--styles", nargs="*", default=list(STYLES))
    ap.add_argument("--heroes", nargs="*", default=list(HEROES))
    ap.add_argument("--views", nargs="*", default=["front"])
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    comfy = Comfy()
    if not comfy.alive():
        raise SystemExit("ComfyUI is not running on 127.0.0.1:8188")
    for style in args.styles:
        for hero in args.heroes:
            for view in args.views:
                dest = OUT / style / f"{hero}_{view}_s{args.seed}.png"
                if dest.exists():
                    continue
                meta = klein_t2i(comfy, prompt(style, hero, view), dest, width=1024, height=1024, seed=args.seed)
                print(style, hero, view, meta.get("seconds"), flush=True)
