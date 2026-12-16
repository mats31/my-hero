"""Turn a cut-out drawing into real pixel art: one grid, one palette, hard edges.

An image model asked for "pixel art" paints something that looks like pixels,
but the squares do not sit on one grid and there are thousands of colours.
In a video those fake pixels crawl. This pass makes them real:

1. shrink the cut-out so the figure is `height` pixels tall (area average)
2. reduce the colours to a small palette found by clustering (k-means)
3. make every pixel fully opaque or fully transparent
4. optionally draw a one-pixel dark outline around the silhouette

Given the same palette for every frame of a hero, the result does not flicker
in colour from frame to frame.

Usage:
    python -m pipeline.pixelate IN.png OUT.png [--height 96] [--colours 20] [--scale 6]
    python -m pipeline.pixelate --atlas ATLAS.json OUT_NAME [--height 144] [--colours 20] [--step 2]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def find_palette(rgba_frames: list[np.ndarray], colours: int = 20, seed: int = 0) -> np.ndarray:
    """Cluster the opaque pixels of one or several small frames into `colours` BGR colours."""
    px = np.concatenate([f[f[..., 3] > 200][:, :3] for f in rgba_frames]).astype(np.float32)
    if len(px) > 60000:
        px = px[np.random.default_rng(seed).choice(len(px), 60000, replace=False)]
    # Cluster in Lab, where distance is closer to what the eye sees as "the same colour".
    lab = cv2.cvtColor(px[None].astype(np.uint8), cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    cv2.setRNGSeed(seed)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, _, centres = cv2.kmeans(lab, colours, None, criteria, 4, cv2.KMEANS_PP_CENTERS)
    return centres  # Lab


def shrink(rgba: np.ndarray, height: int) -> np.ndarray:
    """Scale a cut-out so its content is `height` pixels tall, with premultiplied alpha."""
    ys, xs = np.nonzero(rgba[..., 3] > 16)
    crop = rgba[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1].astype(np.float32)
    a = crop[..., 3:4] / 255.0
    pre = np.dstack([crop[..., :3] * a, crop[..., 3:4]])
    width = max(1, round(crop.shape[1] * height / crop.shape[0]))
    small = cv2.resize(pre, (width, height), interpolation=cv2.INTER_AREA)
    sa = np.maximum(small[..., 3:4] / 255.0, 1e-4)
    return np.dstack([np.clip(small[..., :3] / sa, 0, 255), small[..., 3:4]]).astype(np.uint8)


def apply_palette(small: np.ndarray, palette_lab: np.ndarray, outline: bool = True) -> np.ndarray:
    lab = cv2.cvtColor(small[..., :3], cv2.COLOR_BGR2LAB).astype(np.float32)
    d = ((lab[:, :, None, :] - palette_lab[None, None]) ** 2).sum(-1)
    idx = d.argmin(-1)
    bgr = cv2.cvtColor(palette_lab[idx].astype(np.uint8), cv2.COLOR_LAB2BGR)
    solid = small[..., 3] >= 128
    out = np.dstack([bgr, np.where(solid, 255, 0).astype(np.uint8)])
    if outline:
        pad = np.pad(out, ((1, 1), (1, 1), (0, 0)))
        mask = pad[..., 3] > 0
        ring = cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))).astype(bool) & ~mask
        darkest = cv2.cvtColor(palette_lab[palette_lab[:, 0].argmin()][None, None].astype(np.uint8), cv2.COLOR_LAB2BGR)[0, 0]
        pad[ring, :3] = (darkest * 0.6).astype(np.uint8)
        pad[ring, 3] = 255
        out = pad
    return out


def vote(rgba: np.ndarray, height: int, palette_lab: np.ndarray, dark_bias: float = 0.6) -> np.ndarray:
    """Shrink by election instead of by averaging.

    Averaging a block of pixels blends a three-pixel eye into the skin around it.
    Here every source pixel is first snapped to the palette, then each block takes
    the palette colour most present in it. Dark colours get extra votes, because in
    a sprite the dark pixels are the drawing: outlines, eyes, folds.
    """
    width = max(1, round(rgba.shape[1] * height / rgba.shape[0]))
    lab = cv2.cvtColor(rgba[..., :3], cv2.COLOR_BGR2LAB).astype(np.float32)
    idx = ((lab[:, :, None, :] - palette_lab[None, None]) ** 2).sum(-1).argmin(-1)
    yy, xx = np.meshgrid(
        np.arange(rgba.shape[0]) * height // rgba.shape[0],
        np.arange(rgba.shape[1]) * width // rgba.shape[1],
        indexing="ij",
    )
    opaque = rgba[..., 3] > 128
    votes = np.zeros((height, width, len(palette_lab)), np.float32)
    covered = np.zeros((height, width), np.float32)
    total = np.zeros((height, width), np.float32)
    np.add.at(votes, (yy[opaque], xx[opaque], idx[opaque]), 1.0)
    np.add.at(covered, (yy, xx), opaque.astype(np.float32))
    np.add.at(total, (yy, xx), 1.0)
    weight = 1.0 + dark_bias * (1.0 - palette_lab[:, 0] / 255.0)
    best = (votes * weight[None, None]).argmax(-1)
    bgr = cv2.cvtColor(palette_lab[best].astype(np.uint8), cv2.COLOR_LAB2BGR)
    solid = covered / np.maximum(total, 1.0) >= 0.5
    return np.dstack([bgr, np.where(solid, 255, 0).astype(np.uint8)])


def pixelate(rgba: np.ndarray, height: int = 96, colours: int = 20, outline: bool = True) -> np.ndarray:
    small = shrink(rgba, height)
    return apply_palette(small, find_palette([small], colours), outline)


def enlarge(rgba: np.ndarray, scale: int) -> np.ndarray:
    return cv2.resize(rgba, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)


def shrink_cell(cell: np.ndarray, height: int) -> np.ndarray:
    """Area-average a whole atlas cell (no cropping) down to `height`, with premultiplied alpha."""
    width = max(1, round(cell.shape[1] * height / cell.shape[0]))
    a = cell[..., 3:4].astype(np.float32) / 255.0
    pre = np.dstack([cell[..., :3].astype(np.float32) * a, cell[..., 3:4].astype(np.float32)])
    r = cv2.resize(pre, (width, height), interpolation=cv2.INTER_AREA)
    ra = np.maximum(r[..., 3:4] / 255.0, 1e-4)
    return np.dstack([np.clip(r[..., :3] / ra, 0, 255), r[..., 3:4]]).astype(np.uint8)


def pixel_atlas(src: Path, name: str, height: int = 144, colours: int = 28, step: int = 1) -> dict:
    """Rebuild a sprite atlas as pixel art, next to the original, under a new name.

    Every cell is shrunk on the same grid and coloured from one palette shared by
    the whole cycle, so neither the grid nor the colours move between frames.
    `step` keeps one frame in `step`: 2 gives twelve drawings per second from a
    24 fps cycle, the way hand-drawn sprites are timed.
    """
    atlas = json.loads(src.read_text())
    sheet = cv2.imread(str(src.with_name(atlas["image"])), cv2.IMREAD_UNCHANGED)
    cells = [sheet[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]] for f in atlas["frames"]][::step]
    # The palette is found on averaged thumbnails of the whole cycle, then every frame votes with it.
    palette = find_palette([shrink_cell(c, height) for c in cells], colours)
    done = [vote(c, height, palette) for c in cells]
    ch, cw = done[0].shape[:2]
    cols = int(np.ceil(np.sqrt(len(done) * ch / cw)))
    rows = int(np.ceil(len(done) / cols))
    out = np.zeros((rows * ch, cols * cw, 4), np.uint8)
    frames = []
    for i, c in enumerate(done):
        r, k = divmod(i, cols)
        out[r * ch : (r + 1) * ch, k * cw : (k + 1) * cw] = c
        frames.append({"x": k * cw, "y": r * ch, "w": cw, "h": ch})
    png = src.with_name(f"{name}.png")
    cv2.imwrite(str(png), out)
    result = {
        **atlas,
        "image": png.name,
        "fps": atlas["fps"] / step,
        "frameCount": len(done),
        "cell": {"w": cw, "h": ch},
        "sheet": {"w": int(out.shape[1]), "h": int(out.shape[0]), "cols": cols, "rows": rows},
        "anchor": atlas["anchor"],
        "frames": frames,
        "pixelated": True,
        "pixel": {"height": height, "colours": colours, "step": step, "from": src.name},
    }
    src.with_name(f"{name}.json").write_text(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--height", type=int, default=96)
    ap.add_argument("--colours", type=int, default=28)
    ap.add_argument("--scale", type=int, default=6)
    ap.add_argument("--atlas", action="store_true", help="src is an atlas JSON, dest is the new atlas name")
    ap.add_argument("--step", type=int, default=1)
    args = ap.parse_args()
    if args.atlas:
        res = pixel_atlas(args.src, str(args.dest), args.height if args.height != 96 else 144, args.colours, args.step)
        print(res["image"], res["frameCount"], "frames", res["cell"], res["sheet"])
        raise SystemExit
    from pipeline import sprites

    frame = cv2.imread(str(args.src))
    cut = sprites.matte(frame, sprites.background_colour(frame))
    cv2.imwrite(str(args.dest), enlarge(pixelate(cut, args.height, args.colours), args.scale))
    print(args.dest)
