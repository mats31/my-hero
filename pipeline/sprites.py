"""Turn a generated clip into a looping sprite sheet with a JSON atlas.

Steps, in order:
1. decode the clip to frames
2. cut the character out of the plain background (colour key + spill removal)
3. find the best loop: the start frame and period where the clip repeats itself
4. remove drift, so the character walks in place instead of creeping sideways
5. crop every frame to one shared box, anchored on the feet
6. pack the frames into one PNG and describe them in a JSON atlas

Usage:
    python -m pipeline.sprites CLIP.mp4 OUT_DIR --name walk_side [--period 24]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def read_frames(path: Path) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        raise RuntimeError(f"No frames decoded from {path}")
    return frames, fps


def background_colour(frame: np.ndarray) -> np.ndarray:
    """Median colour of a thin border: the plain background, whatever its hue."""
    h, w = frame.shape[:2]
    b = max(4, min(h, w) // 40)
    border = np.concatenate([
        frame[:b].reshape(-1, 3), frame[-b:].reshape(-1, 3),
        frame[:, :b].reshape(-1, 3), frame[:, -b:].reshape(-1, 3),
    ])  # fmt: skip
    return np.median(border, axis=0)


# A clip with a cast shadow has a large soft, backdrop-coloured dark area: 16 % of the frame
# in the J1 clay clip. Clips without one have 0.1 to 0.5 %, all of it outline pixels.
SHADOW_SHARE = 0.015


def _shadow_mask(ycc: np.ndarray, bg_ycc: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pixels that are the backdrop's own colour, only darker: `shadow`, and among them the
    ones that are not nearly black: `soft`. A glossy black boot reflecting the backdrop is in
    the first set and not in the second."""
    c = ycc[..., 1:] - 128.0
    b = bg_ycc[1:] - 128.0
    along = (c @ b) / max(float(b @ b), 1e-6)
    across = np.linalg.norm(c - along[..., None] * b, axis=-1)
    shadow = (along > 0.3) & (across < 0.4 * float(np.linalg.norm(b))) & (ycc[..., 0] < bg_ycc[0] - 12.0)
    return shadow, shadow & (ycc[..., 0] > 0.55 * bg_ycc[0])


def has_cast_shadow(frames: list[np.ndarray], bg: np.ndarray) -> bool:
    """Decided once for a clip, so that every frame is cut the same way."""
    bg_ycc = cv2.cvtColor(bg.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2YCrCb).astype(np.float32)[0, 0]
    shares = []
    for f in frames[:: max(1, len(frames) // 8)]:
        _, soft = _shadow_mask(cv2.cvtColor(f, cv2.COLOR_BGR2YCrCb).astype(np.float32), bg_ycc)
        shares.append(float(soft.mean()))
    return float(np.median(shares)) > SHADOW_SHARE


def peg_mask(opaque: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Thin spikes hanging under the figure: (their pixels, a one-pixel ring around them)."""
    peg = np.zeros(opaque.shape, bool)
    filled = np.nonzero(opaque.sum(axis=1) > 2)[0]
    if not len(filled):
        return peg, peg
    bottom, tall = int(filled.max()), int(filled.max() - filled.min())
    top = max(0, bottom - int(0.16 * tall))
    k = max(5, int(0.011 * tall))
    zone = opaque[top : bottom + 2].astype(np.uint8)
    thin = zone & ~cv2.morphologyEx(zone, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(thin, 8)
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if h < 3 or h < w:
            continue
        if y + h >= zone.shape[0] or not zone[y + h, x : x + w].any():
            peg[top : bottom + 2] |= labels == i
    ring = (cv2.dilate(peg.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & ~peg
    return peg, ring


def matte(
    frame: np.ndarray, bg: np.ndarray, lo: float = 18.0, hi: float = 52.0, shadows: bool | None = None, info: dict | None = None
) -> np.ndarray:
    """Cut the character out. Returns BGRA, straight (not premultiplied) alpha.

    A pixel's opacity grows with its colour distance from the background.
    On a saturated background (green screen) the distance ignores brightness, so
    soft shadows and uneven lighting on the backdrop stay transparent.

    `shadows` says whether the backdrop carries a cast shadow to remove. Left to None it is
    decided from this frame alone. `info`, if given, collects counts for the quality control.
    """
    f = frame.astype(np.float32)
    bgf = bg.astype(np.float32)
    shadow_px, rows, ground, height = 0, np.empty(0, int), 0, 0
    # A coloured backdrop is keyed on colour alone; a grey one has no colour to key on.
    # (The test is on chroma, not on the spread of R, G and B: a pale studio green sits
    # right at the old threshold and flipped between the two modes from clip to clip.)
    _bg_ycc = cv2.cvtColor(bg.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2YCrCb).astype(np.float32)[0, 0]
    saturated = float(np.linalg.norm(_bg_ycc[1:] - 128.0)) > 15.0
    if saturated:
        ycc = cv2.cvtColor(frame, cv2.COLOR_BGR2YCrCb).astype(np.float32)
        bg_ycc = cv2.cvtColor(bg.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2YCrCb)
        bg_ycc = bg_ycc.astype(np.float32)[0, 0]
        chroma = np.linalg.norm(ycc[..., 1:] - bg_ycc[1:], axis=-1)
        luma = np.abs(ycc[..., 0] - bg_ycc[0])
        # Near-neutral pixels (white hair, black outlines) have little chroma of their own:
        # let a strong brightness difference count as well.
        dist = np.maximum(chroma, 0.35 * luma)
        # A shadow cast on the backdrop is the backdrop's own colour, only darker and less
        # saturated: its chroma points the same way as the background's and is shorter.
        # Such pixels are background too. (Photographic styles bring a contact shadow
        # however firmly the prompt forbids it.)
        c = ycc[..., 1:] - 128.0
        shadow, soft = _shadow_mask(ycc, bg_ycc)
        # None of this runs on a clip without a cast shadow. There the only dark,
        # backdrop-coloured pixels are the backdrop's reflection on glossy dark shoes, and
        # treating them as shadow ate into the soles and cut them flat (J2 review).
        if shadows is None:
            shadows = float(soft.mean()) > SHADOW_SHARE
        if not shadows:
            shadow[:] = False
        # The core of a contact shadow, right under a sole, is nearly black and has almost
        # no colour left, so the test above misses it. It is reached by growing the shadow
        # found so far into touching pixels that are very dark and not reddish (boot
        # leather and outlines are), a few pixels at a time.
        core = (ycc[..., 0] < 0.5 * bg_ycc[0]) & (c[..., 0] < 6.0) & (np.linalg.norm(c, axis=-1) < 22.0)
        # Only at ground level: the same dark, colourless pixels higher up are leggings or
        # the inside of a cloak. The ground is the lowest row of the rough silhouette.
        rows = np.nonzero((dist >= lo).sum(axis=1) > 8)[0]
        if len(rows):
            ground, height = int(rows.max()), int(rows.max() - rows.min())
            core[: max(0, ground - int(0.03 * height))] = False
        grown = shadow.astype(np.uint8)
        if grown.any() and core.any():
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            core8 = core.astype(np.uint8)
            for _ in range(10):
                step = cv2.dilate(grown, kernel) & (core8 | grown)
                if np.array_equal(step, grown):
                    break
                grown = step
        shadow = grown > 0
        dist[shadow] = 0.0
        shadow_px = int(shadow.sum())
    else:
        dist = np.linalg.norm(f - bgf, axis=-1) * 0.6
    if saturated:
        # A pale backdrop sits closer to white hair or grey steel in colour: tighten the ramp
        # so neutral colours still reach full opacity.
        hi = min(hi, max(lo + 8.0, 0.75 * float(np.linalg.norm(bg_ycc[1:] - 128.0))))
    ramp = np.clip((dist - lo) / (hi - lo), 0.0, 1.0)
    # Soft alpha only belongs on the outline. Anything further than a few pixels from real
    # background is the character's interior and must be fully opaque, even where its colour
    # happens to sit close to the backdrop.
    is_bg = (dist < lo).astype(np.uint8)
    is_bg = cv2.morphologyEx(is_bg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    edge_band = cv2.dilate(is_bg, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0
    alpha = np.where(edge_band, ramp, 1.0)
    alpha[is_bg > 0] = 0.0

    if saturated and shadow_px > 400 and len(rows):
        # What is left of a contact shadow is a thin dark sliver lying on the ground beside
        # a sole. Slivers are flat; soles, hems and staff ends are not. At ground level only,
        # anything less than about 1 % of the figure's height thick is removed.
        band = slice(max(0, ground - int(0.03 * height)), alpha.shape[0])
        k = max(5, int(0.012 * height))
        solid_band = (alpha[band] > 0.5).astype(np.uint8)
        thick = cv2.morphologyEx(solid_band, cv2.MORPH_OPEN, np.ones((k, 1), np.uint8))
        alpha[band] = np.where(thick > 0, alpha[band], 0.0)

    # Pegs: the video model sometimes draws thin dark spikes hanging under a sole, a few
    # pixels wide, that flicker from frame to frame. In the lowest part of the figure, anything
    # narrower than about 1 % of its height, taller than wide and with nothing under it, goes.
    peg, soften = peg_mask(alpha > 0.5)
    alpha[soften] *= 0.5
    alpha[peg] = 0.0
    if info is not None:
        info["peg_px"] = info.get("peg_px", 0) + int(peg.sum())

    # Drop specks: keep only regions connected to something solidly opaque.
    solid = (alpha > 0.9).astype(np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > 0.05).astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= 150 and solid[labels == i].any():
            keep[i] = True
    alpha = alpha * keep[labels]

    out = f.copy()
    if saturated:
        # Outline pixels are a mix of figure and backdrop. Take the backdrop's part out of
        # their colour, or every outline keeps a thin rim of it (olive on a green screen).
        edge = (alpha > 0.03) & (alpha < 0.97)
        a = np.clip(alpha[edge], 0.25, 1.0)[:, None]
        out[edge] = np.clip((f[edge] - (1.0 - a) * bgf) / a, 0, 255)
        # Spill removal: the backdrop's dominant channel is capped at the level of the other
        # two, everywhere. This is only safe because the hero's palette is chosen to avoid the
        # key colour, so no real costume pixel is greener than it is red or blue.
        dom = int(np.argmax(bgf))
        others = [c for c in range(3) if c != dom]
        limit = np.maximum(out[..., others[0]], out[..., others[1]])
        spill = np.maximum(out[..., dom] - limit, 0.0)
        strength = np.clip(3.0 * spill / np.maximum(out[..., dom], 1.0), 0.0, 1.0)
        out[..., dom] = np.minimum(out[..., dom], limit)
        # On dark, glossy material the backdrop's reflection survives the cap as an olive
        # cast, because the reflection also brought red and blue in the backdrop's proportions.
        # Dark pixels that were dominated by the key colour are pulled towards neutral grey.
        grey = out.mean(axis=-1, keepdims=True)
        dark = np.clip((130.0 - grey[..., 0]) / 60.0, 0.0, 1.0)
        w = (strength * dark)[..., None]
        out = out * (1.0 - w) + grey * w
        if info is not None:
            solid_px = max(1, int((alpha > 0.5).sum()))
            info["spill_share"] = info.get("spill_share", []) + [round(float(((strength > 0.3) & (alpha > 0.5)).sum()) / solid_px, 4)]
    rgba = np.dstack([np.clip(out, 0, 255), alpha * 255.0]).astype(np.uint8)
    return rgba


def _signature(rgba: np.ndarray, size: int = 96) -> np.ndarray:
    """Small premultiplied thumbnail used to compare two frames."""
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    pre = np.dstack([rgba[..., :3].astype(np.float32) * a, a * 255.0])
    return cv2.resize(pre, (size, size), interpolation=cv2.INTER_AREA)


def find_loop(
    frames: list[np.ndarray],
    min_period: int = 14,
    max_period: int = 40,
    period: int | None = None,
    skip: int = 8,
    phase_lock: bool = False,
    phase_offset: int = 0,
) -> dict:
    """Pick the start `a` and period `p` whose frames a..a+p-1 repeat most cleanly.

    The score compares frame a with frame a+p, and their neighbours, so both the
    pose and the direction of motion match at the seam. Lower is better; 0 means
    a pixel-identical repeat. The first `skip` frames are avoided because clips
    often need a moment to settle into the walk.

    With `phase_lock` the loop may only start on a multiple of the period. A clip
    made from a motion template follows the template's clock, so cutting every
    direction on that clock keeps them in step: frame 7 is the same moment of the
    stride seen from the side, the front or the back.
    """
    sig = np.stack([_signature(f) for f in frames])
    n = len(sig)
    periods = [period] if period else range(min_period, max_period + 1)
    best: dict | None = None
    for p in periods:
        for a in range(skip, n - p - 2):
            if phase_lock and (a - phase_offset) % p:
                continue
            d = 0.0
            for k in (-1, 0, 1, 2):
                d += float(np.mean(np.abs(sig[a + k] - sig[a + p + k])))
            d /= 4.0
            # Prefer two-step cycles to single steps: a half cycle also "repeats"
            # for a symmetric walk, but the near and far legs would be swapped.
            if best is None or d < best["score"]:
                best = {"start": a, "period": p, "score": d}
    assert best is not None
    # Typical frame-to-frame change, to give the score a scale.
    step = float(np.mean(np.abs(sig[1:] - sig[:-1])))
    best["frame_to_frame"] = step
    best["seam_ratio"] = best["score"] / step if step > 0 else 0.0
    return best


def _bbox(alpha: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.where(alpha > 24)
    if len(xs) == 0:
        return 0, 0, alpha.shape[1], alpha.shape[0]
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _torso_x(rgba: np.ndarray) -> float:
    """Horizontal centre of the upper half of the silhouette (legs swing too much to be a reference)."""
    a = rgba[..., 3]
    x0, y0, x1, y1 = _bbox(a)
    upper = a[y0 : y0 + (y1 - y0) // 2]
    cols = upper.sum(axis=0).astype(np.float64)
    return float((cols * np.arange(len(cols))).sum() / max(cols.sum(), 1.0))


def stabilise(frames: list[np.ndarray], start: int, period: int) -> tuple[list[np.ndarray], dict]:
    """Remove the slow sideways creep across a cycle, keep the natural sway.

    Drift is how far the torso has moved between a frame and the same pose one
    period later. Measuring it that way ignores the sway inside a stride, which
    a straight-line fit over a single cycle would mistake for drift. The creep
    is then spread evenly over the cycle, so its last frame hands over to the
    first without a jump.
    """
    pairs = [k for k in range(0, 3) if start + period + k < len(frames)]
    if pairs:
        slope = float(np.mean([
            _torso_x(frames[start + period + k]) - _torso_x(frames[start + k]) for k in pairs
        ])) / period  # fmt: skip
    else:
        slope = 0.0
    out = []
    for i in range(period):
        f = frames[start + i]
        shift = -slope * (i - (period - 1) / 2)
        if abs(shift) < 0.05:
            out.append(f)
            continue
        m = np.float32([[1, 0, shift], [0, 1, 0]])
        out.append(cv2.warpAffine(f, m, (f.shape[1], f.shape[0]), flags=cv2.INTER_LINEAR))
    return out, {"drift_px_per_frame": slope, "drift_px_per_cycle": slope * period}


def _leading_foot(band: np.ndarray, height: int) -> float:
    """Front-most column of what stands on the ground, feet only: a run of columns narrower
    than 4 % of the figure's height is the end of a staff or a sword, not a foot. (A staff
    planted ahead of the feet does not move, and halved the measured speed of the first
    hero who carried one.)"""
    cols = band.any(axis=0).astype(np.int8)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], cols, [0]])))
    runs = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= max(8, 0.04 * height)]
    return float(runs[-1][1] - 1) if runs else np.nan


def ground_speed(cycle: list[np.ndarray]) -> float:
    """How fast the ground runs under the feet, in source pixels per frame.

    The character walks in place, so a planted foot slides backwards at the speed
    the world must scroll. In the thin band of pixels that touch the ground, the
    front-most pixel belongs to the leading foot: it retreats steadily during the
    stance and jumps forward when the other foot lands. The median retreat is the
    ground speed; the jumps are ignored.
    """
    boxes = np.array([_bbox(f[..., 3]) for f in cycle])
    foot = int(boxes[:, 3].max())
    band = max(4, int(0.03 * (foot - int(boxes[:, 1].min()))))
    front = np.array([_leading_foot(f[foot - band : foot, :, 3] > 128, foot - int(boxes[:, 1].min())) for f in cycle])
    steps = np.roll(front, -1) - front
    back = -steps[np.isfinite(steps) & (steps < -0.5)]
    return float(np.median(back)) if len(back) else 0.0


def source_box(atlas: dict) -> dict:
    """The box an atlas was cropped to, in pixels of its clip: the scale its cells were drawn at.
    Two atlases of one hero are each scaled to fill their own cell, so a clip where a staff is
    held higher comes out with a smaller body; this is what puts them back at one size.
    Recomputed from the clip with the loop the atlas records. Free."""
    src = atlas["source"]
    raw, _ = read_frames(Path(src["clip"]))
    if src.get("mirrored"):
        raw = [np.ascontiguousarray(f[:, ::-1]) for f in raw]
    bg = background_colour(raw[0])
    start, period = src["loop"]["start"], src["loop"]["period"]
    cut = [matte(f, bg, shadows=src.get("cast_shadow", False)) for f in raw]
    cycle, _ = stabilise(cut, start, period)
    boxes = np.array([_bbox(f[..., 3]) for f in cycle])
    return {"top": int(boxes[:, 1].min()), "bottom": int(boxes[:, 3].max()), "h": int(boxes[:, 3].max() - boxes[:, 1].min()), "frame_h": int(raw[0].shape[0])}


def pack(cycle: list[np.ndarray], out_dir: Path, name: str, fps: float, cell_h: int = 256, meta: dict | None = None, profile: bool = True) -> dict:
    """Crop to one shared box, scale to `cell_h`, lay out on a grid, write PNG + JSON."""
    boxes = np.array([_bbox(f[..., 3]) for f in cycle])
    pad = 6
    h_src, w_src = cycle[0].shape[:2]
    x0 = max(0, int(boxes[:, 0].min()) - pad)
    y0 = max(0, int(boxes[:, 1].min()) - pad)
    x1 = min(w_src, int(boxes[:, 2].max()) + pad)
    y1 = min(h_src, int(boxes[:, 3].max()) + pad)
    scale = cell_h / (y1 - y0)
    cell_w = int(np.ceil((x1 - x0) * scale / 2) * 2)

    cols = int(np.ceil(np.sqrt(len(cycle) * cell_h / cell_w)))
    rows = int(np.ceil(len(cycle) / cols))
    sheet = np.zeros((rows * cell_h, cols * cell_w, 4), np.uint8)
    frames = []
    for i, f in enumerate(cycle):
        crop = f[y0:y1, x0:x1].astype(np.float32)
        # Scale with premultiplied alpha so edge pixels do not pick up background colour.
        a = crop[..., 3:4] / 255.0
        pre = np.dstack([crop[..., :3] * a, crop[..., 3:4]])
        small = cv2.resize(pre, (cell_w, cell_h), interpolation=cv2.INTER_AREA)
        sa = np.maximum(small[..., 3:4] / 255.0, 1e-4)
        rgba = np.dstack([np.clip(small[..., :3] / sa, 0, 255), small[..., 3:4]]).astype(np.uint8)
        r, c = divmod(i, cols)
        sheet[r * cell_h : (r + 1) * cell_h, c * cell_w : (c + 1) * cell_w] = rgba
        frames.append({"x": c * cell_w, "y": r * cell_h, "w": cell_w, "h": cell_h})

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / f"{name}.png"
    cv2.imwrite(str(png), sheet)
    # Feet line: lowest opaque row over the cycle, as a fraction of the cell height from the top.
    foot = (int(boxes[:, 3].max()) - y0) / (y1 - y0)
    # Where the figure stands, sideways: the middle of what touches the ground, averaged over
    # the cycle. The box centre is not it (a spoon held out to one side moves the box), and
    # anchoring on the box made the hero jump sideways when turning.
    lowest = int(boxes[:, 3].max())
    band = max(6, int(0.10 * (lowest - int(boxes[:, 1].min()))))
    stand = []
    for f in cycle:
        touching = np.nonzero((f[lowest - band : lowest, :, 3] > 128).any(axis=0))[0]
        if len(touching):
            stand.append(float(touching.mean()))
    anchor_x = ((float(np.mean(stand)) if stand else (x0 + x1) / 2) - x0) / (x1 - x0)
    atlas = {
        "image": png.name,
        "fps": fps,
        "frameCount": len(cycle),
        "cell": {"w": cell_w, "h": cell_h},
        "sheet": {"w": int(sheet.shape[1]), "h": int(sheet.shape[0]), "cols": cols, "rows": rows},
        "anchor": {"x": round(anchor_x, 4), "y": round(foot, 4)},
        # World speed that keeps the feet from sliding, in cell heights per second. Only a
        # profile can measure it; the other directions reuse the profile's value.
        "groundSpeed": round(ground_speed(cycle) * fps / (y1 - y0), 4) if profile else None,
        "frames": frames,
        "source": meta or {},
    }
    (out_dir / f"{name}.json").write_text(json.dumps(atlas, indent=2))
    return atlas


def contact_strip(cycle: list[np.ndarray], dest: Path, count: int = 8, height: int = 240) -> None:
    """A checkerboard strip of evenly spaced frames, for a quick look at the cut-out."""
    idx = np.linspace(0, len(cycle) - 1, count).round().astype(int)
    tiles = []
    for i in idx:
        f = cycle[i]
        s = height / f.shape[0]
        f = cv2.resize(f, (int(f.shape[1] * s), height), interpolation=cv2.INTER_AREA).astype(np.float32)
        yy, xx = np.mgrid[0 : f.shape[0], 0 : f.shape[1]]
        check = np.where(((yy // 12) + (xx // 12)) % 2 == 0, 235.0, 200.0)[..., None]
        a = f[..., 3:4] / 255.0
        tiles.append((f[..., :3] * a + check * (1 - a)).astype(np.uint8))
    cv2.imwrite(str(dest), np.hstack(tiles))


def build(
    clip: Path,
    out_dir: Path,
    name: str,
    period: int | None = None,
    cell_h: int = 256,
    phase_lock: bool = False,
    profile: bool = True,
    mirror: bool = False,
) -> dict:
    """`mirror` flips the clip left to right before anything else. It is a free repair for a
    front or back clip in which the object ended up in the wrong hand. A mirrored walk has its
    legs swapped, so its loop is started half a period later to stay in step with the others."""
    raw, fps = read_frames(clip)
    if mirror:
        raw = [np.ascontiguousarray(f[:, ::-1]) for f in raw]
    bg = background_colour(raw[0])
    shadows = has_cast_shadow(raw, bg)
    infos = [{} for _ in raw]
    cut = [matte(f, bg, shadows=shadows, info=i) for f, i in zip(raw, infos)]
    loop = find_loop(cut, period=period, phase_lock=phase_lock, phase_offset=(period or 0) // 2 if mirror else 0)
    cycle, drift = stabilise(cut, loop["start"], loop["period"])
    used = infos[loop["start"] : loop["start"] + loop["period"]]
    report = {
        "cast_shadow": shadows,
        "mirrored": mirror,
        # What the cut-out had to clean, over the loop's frames: for the quality control.
        "peg_px_per_frame": round(float(np.mean([i.get("peg_px", 0) for i in used])), 1),
        "spill_share": round(float(np.mean([i.get("spill_share", [0.0])[0] for i in used])), 4),
        "clip": str(clip),
        "decoded_frames": len(raw),
        "clip_fps": fps,
        "background_bgr": [int(v) for v in bg],
        "loop": loop,
        **drift,
    }
    atlas = pack(cycle, out_dir, name, fps, cell_h=cell_h, meta=report, profile=profile)
    contact_strip(cycle, out_dir / f"{name}_strip.png")
    return atlas


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("clip", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--name", default="walk_side")
    ap.add_argument("--period", type=int, default=None, help="force the cycle length in frames")
    ap.add_argument("--cell-height", type=int, default=256)
    ap.add_argument("--phase-lock", action="store_true", help="start the loop on a multiple of the period")
    args = ap.parse_args()
    result = build(args.clip, args.out_dir, args.name, args.period, args.cell_height, args.phase_lock)
    print(json.dumps({k: result[k] for k in ("frameCount", "cell", "sheet", "anchor", "groundSpeed", "source")}, indent=2))
