"""J1: test the trained clay LoRA on the distilled Klein model, on this machine.

The LoRA was trained on the base checkpoint (rented GPU) and is used here on the
distilled one, which is the model the pipeline generates with. Two questions:

1. Which checkpoint? The same heroes, views and seeds are drawn with several
   checkpoints, so the only thing that changes along a row is the training step.
2. Does the LoRA beat the long style sentence? The first column draws the same
   hero the old way: no LoRA, full style sentence, prompt rewriter on.

None of these heroes is in the training set or in the training control prompts.

    python -m pipeline.j1_lora_test generate
    python -m pipeline.j1_lora_test sheet
    python -m pipeline.j1_lora_test chunky
"""

from __future__ import annotations

import sys
from pathlib import Path

from pipeline.j1_dataset import COMMON, DATASET_STYLE, TRIGGER, VIEW_SEED, VIEW_TEXT, VIEWS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "j1" / "lora" / "local"

HEROES = {
    "beekeeper": (
        "a beekeeper in a cream canvas suit with a round veiled hat, holding a small tin smoker"
    ),
    "lamplighter": (
        "a tall thin lamplighter in a long dark blue coat and a flat cap, carrying a long brass "
        "pole with a small flame at its tip"
    ),
    # Orange and not green: a green hero on the green backdrop would test the keying, not the LoRA.
    "toad": (
        "a round toad postman with orange-brown bumpy skin, wearing a red waistcoat and carrying "
        "a brown leather satchel full of letters"
    ),
    "lantern_robot": (
        "a small tin robot gardener with a glass dome head that has a candle flame inside, a "
        "watering can in place of one arm and short riveted legs"
    ),
}
# step -> LoRA file name inside ComfyUI's models/loras/ (links to runs/j1/lora/output/).
CHECKPOINTS = {
    1500: "clay_000001500.safetensors",
    2000: "clay_000002000.safetensors",
    2500: "clay_000002500.safetensors",
    3000: "clay_000003000.safetensors",
    4000: "clay_000004000.safetensors",
}
SEED = 11


# With the bare caption the distilled model draws slimmer figures than the puppets of the
# training set. This sentence brings the toy proportions back. The eyes are only mentioned
# where a face is visible: said in a back view, they get drawn on the back of the head.
PROPORTIONS = "large round head and short compact body, about three and a half heads tall"
EYES = {"front": ", small glossy black bead eyes", "side": ", one small glossy black bead eye", "back": ""}


def lora_prompt(hero: str, view: str, chunky: bool = False) -> str:
    """Same wording as the training captions: the LoRA was taught with these."""
    body = f", {PROPORTIONS}{EYES[view]}" if chunky else ""
    return (
        f"{TRIGGER}, {VIEWS[view].lower()} of {HEROES[hero]}{body}, standing upright, "
        "whole figure in frame, plain flat green background"
    )


def baseline_prompt(hero: str, view: str) -> str:
    """The way the training set itself was drawn: no LoRA, style spelled out."""
    return f"{VIEW_TEXT[view]} of {HEROES[hero]}, {COMMON} {DATASET_STYLE}"


def generate(strength: float = 1.0) -> None:
    from pipeline.comfy import Comfy, klein_t2i

    comfy = Comfy()
    if not comfy.alive():
        sys.exit("ComfyUI is not running on port 8188")
    OUT.mkdir(parents=True, exist_ok=True)
    tag = "" if strength == 1.0 else f"_w{int(strength * 100)}"
    # One checkpoint at a time, so the model is patched five times and not sixty.
    for step, lora in CHECKPOINTS.items():
        for hero in HEROES:
            for view in VIEW_TEXT:
                dest = OUT / f"{hero}_{view}_{step}{tag}.png"
                if dest.exists():
                    continue
                meta = klein_t2i(
                    comfy,
                    lora_prompt(hero, view),
                    dest,
                    seed=SEED + VIEW_SEED[view],
                    upsample=False,
                    lora=lora,
                    lora_strength=strength,
                )
                print(step, hero, view, meta["seconds"], flush=True)
    if strength != 1.0:
        return
    for hero in HEROES:
        for view in VIEW_TEXT:
            dest = OUT / f"{hero}_{view}_base.png"
            if dest.exists():
                continue
            meta = klein_t2i(comfy, baseline_prompt(hero, view), dest, seed=SEED + VIEW_SEED[view])
            print("base", hero, view, meta["seconds"], flush=True)


def chunky(step: int = 2000) -> None:
    """The chosen checkpoint with the proportions sentence, and a sheet against the bare caption."""
    from PIL import Image, ImageDraw, ImageFont

    from pipeline.comfy import Comfy, klein_t2i

    comfy = Comfy()
    cell = 384
    views = list(VIEW_TEXT)
    im = Image.new("RGB", (cell * 6, 36 + cell * len(HEROES)), (24, 24, 28))
    draw = ImageDraw.Draw(im)
    font = ImageFont.load_default(size=22)
    draw.text((8, 6), f"LoRA step {step}, wording of the training captions", fill="white", font=font)
    draw.text((cell * 3 + 8, 6), f"LoRA step {step} + proportions sentence", fill="white", font=font)
    for r, hero in enumerate(HEROES):
        for k, view in enumerate(views):
            dest = OUT / f"{hero}_{view}_{step}_chunky.png"
            if not dest.exists():
                klein_t2i(
                    comfy,
                    lora_prompt(hero, view, chunky=True),
                    dest,
                    seed=SEED + VIEW_SEED[view],
                    upsample=False,
                    lora=CHECKPOINTS[step],
                )
            for j, src in enumerate((OUT / f"{hero}_{view}_{step}.png", dest)):
                tile = Image.open(src).convert("RGB").resize((cell, cell), Image.LANCZOS)
                im.paste(tile, ((j * 3 + k) * cell, 36 + r * cell))
    im.save(OUT / "sheet_proportions.jpg", quality=88)
    print("sheet_proportions.jpg", im.size)


def sheet(cell: int = 384) -> None:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=24)
    columns = ["base", *CHECKPOINTS]
    titles = ["no LoRA, style sentence", *[f"LoRA step {s}" for s in CHECKPOINTS]]
    for hero in HEROES:
        im = Image.new("RGB", (cell * len(columns), 40 + cell * 3), (24, 24, 28))
        draw = ImageDraw.Draw(im)
        for c, (col, title) in enumerate(zip(columns, titles)):
            draw.text((c * cell + 8, 6), title, fill=(255, 255, 255), font=font)
            for r, view in enumerate(VIEW_TEXT):
                src = OUT / f"{hero}_{view}_{col}.png"
                if src.exists():
                    tile = Image.open(src).convert("RGB").resize((cell, cell), Image.LANCZOS)
                    im.paste(tile, (c * cell, 40 + r * cell))
        dest = OUT / f"sheet_{hero}.jpg"
        im.save(dest, quality=88)
        print(dest.relative_to(ROOT), im.size)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "generate":
        generate(float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)
    elif command == "sheet":
        sheet()
    elif command == "chunky":
        chunky()
    else:
        sys.exit(__doc__)
