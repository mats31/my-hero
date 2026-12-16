"""J4: the pictures and short films of the making-of page.

    python -m pipeline.j4_makingof

Everything is taken from what earlier steps left in runs/ (nothing is generated, nothing is
paid) and written, resized and compressed, to web/public/making-of/. The page itself is
web/making-of.html. Films are H.264 without sound, small enough to loop inline on a phone.
One clip is copied untouched (original_clip.mp4): it still carries the content credentials
the API embeds, which every processed version loses.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
OUT = ROOT / "web" / "public" / "making-of"
FF = imageio_ffmpeg.get_ffmpeg_exe()
H264 = ["-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-preset", "slow"]


def ffmpeg(*args: str) -> None:
    subprocess.run([FF, "-y", "-loglevel", "error", *args], check=True)


def picture(src: Path | Image.Image, name: str, width: int, crop: tuple[int, int, int, int] | None = None, quality: int = 80) -> None:
    im = src if isinstance(src, Image.Image) else Image.open(src)
    im = im.convert("RGB")
    if crop:
        im = im.crop(crop)
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(OUT / name, quality=quality, method=6)


def film(src: Path, name: str, width: int, crf: int = 27, seconds: float | None = None, start: float = 0) -> None:
    cut = (["-ss", str(start)] if start else []) + (["-t", str(seconds)] if seconds else [])
    ffmpeg(*cut, "-i", str(src), "-vf", f"scale={width}:-2:flags=lanczos", *H264, "-crf", str(crf), str(OUT / name))


def grid(inputs: list[tuple[Path, bool]], name: str, cell: int, cols: int, seconds: float, crf: int = 27) -> None:
    """Several clips or stills side by side, each fitted in a square cell on the page's dark."""
    args: list[str] = []
    for path, still in inputs:
        args += (["-loop", "1", "-t", str(seconds)] if still else ["-t", str(seconds)]) + ["-i", str(path)]
    fit = "".join(
        f"[{i}:v]fps=24,scale={cell}:{cell}:force_original_aspect_ratio=decrease:flags=lanczos,pad={cell}:{cell}:(ow-iw)/2:(oh-ih)/2:color=0x171530,setsar=1[v{i}];"
        for i in range(len(inputs))
    )
    rows = -(-len(inputs) // cols)
    layout = "|".join(f"{(i % cols) * cell}_{(i // cols) * cell}" for i in range(len(inputs)))
    stack = "".join(f"[v{i}]" for i in range(len(inputs))) + f"xstack=inputs={len(inputs)}:layout={layout}:fill=0x171530[out]"
    ffmpeg(*args, "-filter_complex", fit + stack, "-map", "[out]", "-t", str(seconds), *H264, "-crf", str(crf), "-s", f"{cols * cell}x{rows * cell}", str(OUT / name))


def frame_of(src: Path, at: float) -> Image.Image:
    tmp = OUT / "_frame.png"
    ffmpeg("-ss", str(at), "-i", str(src), "-frames:v", "1", str(tmp))
    im = Image.open(tmp).convert("RGB")
    im.load()
    tmp.unlink()
    return im


def row(images: list[Image.Image], height: int, gap: int = 8, back=(23, 21, 48)) -> Image.Image:
    fitted = [im.resize((round(im.width * height / im.height), height), Image.LANCZOS) for im in images]
    sheet = Image.new("RGB", (sum(f.width for f in fitted) + gap * (len(fitted) - 1), height), back)
    x = 0
    for f in fitted:
        sheet.paste(f, (x, 0))
        x += f.width + gap
    return sheet


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    heroes = RUNS / "j2" / "heroes"

    # Step 2: the three stills of one hero, as drawn (the references of every later clip).
    v = heroes / "shepherdess"
    picture(row([Image.open(v / f"{view}.png") for view in ("front", "side", "back")], 720), "stills_veyra.webp", 1500)
    # The four heroes from the front.
    picture(row([Image.open(heroes / s / "front.png") for s in ("librarian", "keeper", "shepherdess", "cook")], 600), "four_heroes.webp", 1600)

    # Step 3: four style tracks walking, the training set, the checkpoints, the moods of the town.
    film(RUNS / "j1" / "review" / "styles_walk.mp4", "styles_walk.mp4", 1280, seconds=4)
    picture(RUNS / "j1" / "dataset" / "sheet_train_1.png", "dataset.webp", 1200, crop=(0, 0, 1200, 648))
    picture(RUNS / "j1" / "lora" / "review" / "overview.jpg", "lora_steps.webp", 1600)
    picture(row([Image.open(RUNS / "j3" / "concepts" / f"comp_{m}_11.jpg") for m in ("dusk", "morning", "snow")], 640), "moods.webp", 1600)

    # Step 4: the mannequin (walk above, run below), three ways of asking, and what one request holds.
    walk, run = RUNS / "j0" / "blockout3d", RUNS / "j3" / "run_template"
    grid([(walk / f"walk_{x}.mp4", False) for x in ("side", "front", "back")] + [(run / f"run_{x}.mp4", False) for x in ("side", "front", "back")], "mannequin.mp4", 300, 3, 4, crf=30)
    film(RUNS / "j0" / "review" / "compare_ABC.mp4", "three_ways.mp4", 1200, seconds=4)
    c = heroes / "cook"
    grid([(c / "side.png", True), (c / "front.png", True), (run / "run_side.mp4", False), (c / "video" / "run_side.mp4", False)], "one_request.mp4", 360, 4, 4)
    # Three views of one run, as delivered.
    f = heroes / "librarian" / "video"
    grid([(f / f"run_{x}.mp4", False) for x in ("side", "front", "back")], "run_three_views.mp4", 400, 3, 4)
    shutil.copyfile(c / "video" / "run_back.mp4", OUT / "original_clip.mp4")

    # Step 5 and 6: soles before and after, the checks' frames.

    # Step 7: the pieces of the set, and the batch that failed (evening light painted in).
    picture(RUNS / "j3" / "pieces" / "sheet.jpg", "pieces.webp", 1600)
    picture(RUNS / "j3" / "pieces" / "sheet_dusk_baked.jpg", "pieces_baked.webp", 1600)

    # Failures: the back view framed too tight, and the object that changes hands.
    picture(row([frame_of(RUNS / "j0" / "video" / "walk_back_K_fast.mp4", 1.0), frame_of(RUNS / "j0" / "video" / "walk_back_K_fast_r2.mp4", 1.0)], 600), "back_framing.webp", 1200)
    k = heroes / "keeper" / "video"
    grid([(k / "run_back.mp4", False), (k / "run_back_r2.mp4", False)], "hands.mp4", 420, 2, 3)

    # Screenshots of the page, taken by web/tests/stills.mjs into runs/j4/shots/.
    shots = RUNS / "j4" / "shots"
    if (shots / "world_desktop.png").exists():
        picture(shots / "world_desktop.png", "world_desktop.webp", 1440, quality=84)
        picture(shots / "world_phone.png", "world_phone.webp", 780, quality=84)
        Image.open(shots / "og.png").convert("RGB").save(ROOT / "web" / "public" / "og.jpg", quality=86, optimize=True)
        # The light map as the shaders read it: red is warm light, green is what is left of the
        # sky's light under things. Shown here the way the ground receives it.
        lm = np.asarray(Image.open(shots / "lightmap.png").convert("RGB"), np.float32) / 255
        lit = lm[..., 1:2] * np.array([0.15, 0.19, 0.4]) * 1.6 + lm[..., 0:1] * np.array([1.0, 0.5, 0.18]) * 1.25
        Image.fromarray((np.clip(lit, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).resize((720, 520), Image.BICUBIC).save(OUT / "lightmap.webp", quality=88)

    report = {p.name: round(p.stat().st_size / 1024) for p in sorted(OUT.iterdir())}
    print(json.dumps(report, indent=1), "total KB", sum(report.values()))


if __name__ == "__main__":
    main()
