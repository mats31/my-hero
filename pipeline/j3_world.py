"""J3: the pieces of the town, drawn one by one and cut out.

The world is a tabletop film set at dusk (one of three moods that were tried). A single
picture of it cannot be walked in, so the set is built from separate pieces: each house and
each prop is drawn alone on a plain green backdrop by Klein on the local GPU (no LoRA, no
paid call), cut out with the sprite pipeline's matte, and placed in depth by the web page.

    python -m pipeline.j3_world generate      # every piece, two seeds each -> runs/j3/pieces/raw/
    python -m pipeline.j3_world ground        # the cobblestone texture
    python -m pipeline.j3_world sheet         # contact sheet of the cut-outs, to choose from
    python -m pipeline.j3_world export        # the chosen ones -> web/public/world/ + world.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from pipeline import headsize, sprites
from pipeline.comfy import Comfy, klein_t2i

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "runs" / "j3" / "pieces" / "raw"
CUT = ROOT / "runs" / "j3" / "pieces" / "cut"
WEB = ROOT / "web" / "public" / "world"

SET = (
    "A single {what}, a miniature prop from a handmade stop-motion film set, built from modelling clay, felt and "
    "painted cardboard with visible thumbprints and fabric fibres. Seen straight from the front and very slightly "
    "from above. {light} Nothing {backdrop} anywhere on it. Isolated and centred on a plain flat uniform {backdrop} "
    "background, the whole object inside the frame with space around it, no ground, no shadow, no people, no text."
)
# The pieces are lit plainly and the dusk is applied by the page. The first attempt asked the
# model for blue evening light: it painted blue blotches on the walls, which the cut-out then
# punched holes through (kept in runs/j3/pieces/raw_dusk_baked/).
DUSK = (
    "Soft even studio light from the front, no coloured light. Walls in warm cream, sand or pale terracotta clay. "
    "Its small windows are lit from inside with a warm orange glow."
)
DUSK_PROP = "Soft even studio light from the front, no coloured light, warm natural colours."
GLOW = "Soft even studio light from the front, no coloured light. Its lamp is lit and glows warm orange."

PIECES: dict[str, tuple[str, str]] = {
    # name: (what, light)
    "house_tall": ("tall narrow crooked house with a steep grey-blue felt roof, a leaning brick chimney and a small wooden door", DUSK),
    "house_wide": ("wide low cottage with a sagging plum felt roof, three small square windows and a round-topped door", DUSK),
    "house_bakery": ("little bakery house with a rust-red felt roof, a big shop window and a striped cream and red felt awning over the door", DUSK),
    "house_inn": ("two-storey inn with a slate-blue felt roof, a wooden balcony and a blank wooden sign hanging from an iron bracket", DUSK),
    "house_round": ("small house with a round attic window, an ochre felt roof, wooden shutters and stone steps", DUSK),
    "house_tower": ("slim clock tower with a pointed dark blue felt roof, a blank clock face with two hands and a small bell", DUSK),
    "house_shop": ("corner shop house with a mauve felt roof, a bay window with tiny bottles of clay inside and a lantern by the door", DUSK),
    "house_small": ("tiny one-room hut with a patched brown felt roof, one window and a stovepipe chimney with a tuft of cotton-wool smoke", DUSK),
    "lamp_post": ("old black iron street lamp post with one square lantern at the top", GLOW),
    "fountain": ("village fountain seen from the side at eye level: a low round basin of grey clay stones full of pale blue resin water, with a tall central column carrying a smaller bowl from which blue resin water spills", DUSK_PROP),
    "well": ("stone well of clay bricks with a little wooden roof, a rope and a bucket", DUSK_PROP),
    "stall": ("market stall with a striped orange and cream felt awning and wooden crates of clay apples and loaves", DUSK_PROP),
    "barrels": ("stack of two wooden barrels and a wooden crate", DUSK_PROP),
    "bench": ("small wooden park bench with curled iron armrests", DUSK_PROP),
    "signpost": ("wooden signpost with three blank arrow boards pointing different ways", DUSK_PROP),
    "tree": ("small autumn tree with a twisted brown clay trunk and a round crown of rust-orange and yellow felt leaves", DUSK_PROP),
    "cart": ("wooden hand cart with two big wheels, loaded with clay pumpkins and sacks", DUSK_PROP),
    "fence": ("short length of low wooden picket fence with a little gate", DUSK_PROP),
    # what the heroes' actions throw around
    "cloud": ("small puffy storm cloud made of grey and white cotton wool", DUSK_PROP),
    "seagull": ("small seagull made of white and grey modelling clay, seen from the side in flight with its wings spread wide, yellow beak", DUSK_PROP),
    "pumpkin": ("small round orange pumpkin made of modelling clay with a brown stalk", DUSK_PROP),
    "loaf": ("small golden bread loaf made of modelling clay with three slashes on top", DUSK_PROP),
    # the one green piece: it is drawn on a blue backdrop instead (a third field names it). Magenta was tried
    # first: the matte took the red out of the bulbs, the star and the tub
    "xmas_tree": ("small Christmas fir tree made of three tiers of dark green felt on a short brown clay trunk standing in a little "
                  "wooden tub, wound with a string of round orange light bulbs of clay, with a few small red clay baubles and one "
                  "big golden-yellow star at the top", "Soft even studio light from the front, no coloured light. Its orange "
                  "light bulbs and its star are lit and glow warm orange.", "blue"),
    "lantern": ("round paper lantern of cream rice paper with a thin wire ring at the top and bottom, glowing warm orange from inside", "Lit from inside, soft even studio light around it."),
}
SEEDS = (21, 22)


def generate() -> None:
    comfy = Comfy()
    RAW.mkdir(parents=True, exist_ok=True)
    for name, (what, light, *backdrop) in PIECES.items():
        for seed in SEEDS:
            dest = RAW / f"{name}_{seed}.png"
            if not dest.exists():
                klein_t2i(comfy, SET.format(what=what, light=light, backdrop=backdrop[0] if backdrop else "green"), dest, width=1024, height=1024, seed=seed, upsample=False)
                print(dest.name, flush=True)


def cut(path: Path, tidy: bool = False, massive: bool = False, pale: bool = False, speck: float = 0.004, walled: bool = False,
        shaded: bool = False) -> np.ndarray:
    """Cut one piece out and trim it to its box. Returns BGRA.
    `tidy` is for the set's pieces: it drops loose crumbs around the object (bits of floor the
    matte kept) and closes pinholes punched where the object had a speck of backdrop colour."""
    frame = cv2.imread(str(path))
    colour = sprites.background_colour(frame)
    backdrop = np.asarray(colour, np.float32)
    rgba = sprites.matte(frame, colour)
    if pale:  # a pale object (the cloud): anything dark left is its shadow on the backdrop
        rgba[frame.max(axis=2) < 85] = 0
    if tidy:
        solid = (rgba[..., 3] > 40).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
        if count > 2:
            areas = stats[1:, cv2.CC_STAT_AREA]
            for i in np.flatnonzero(areas < 0.04 * areas.max()) + 1:
                rgba[labels == i] = 0
        solid = (rgba[..., 3] > 40).astype(np.uint8)
        if shaded:
            # An object with a deep shaded underside (the fountain's upper bowl): the matte reads
            # that olive shade as a shadow on the backdrop and cuts a notch into the outline.
            # Whatever a wide closing of the outline adds and is clearly darker than the backdrop
            # was the object's own shade; the plain backdrop seen in a real hollow is not darker.
            closed = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (SHADE_REACH, SHADE_REACH)))
            luma = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
            own = (closed > 0) & (rgba[..., 3] < 250) & (luma < float(backdrop @ np.float32([0.114, 0.587, 0.299])) - SHADE_DARKER)
            own = cv2.morphologyEx(own.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
            rgba[own, :3] = frame[own]
            rgba[own, 3] = 255
            solid = (rgba[..., 3] > 40).astype(np.uint8)
        if massive:  # no real hole in this object: whatever a closing fills was punched by the matte
            closed = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
            flood = closed.copy()
            cv2.floodFill(flood, np.zeros((flood.shape[0] + 2, flood.shape[1] + 2), np.uint8), (0, 0), 1)
            gap = ((closed | (1 - flood)) > 0) & (solid == 0)
            rgba[gap, :3] = frame[gap]
            rgba[gap, 3] = 255
            solid = (rgba[..., 3] > 40).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(1 - solid, connectivity=4)
        limit = speck * solid.sum()
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            inside = x > 0 and y > 0 and x + w < solid.shape[1] and y + h < solid.shape[0]
            hole = labels == i
            # a small gap showing the backdrop is a real gap (between a lamp's brackets); one
            # showing anything else is a speck the matte took for backdrop. A house (`walled`)
            # has a wall behind nearly everything: its shaded cream came out close to the
            # backdrop's olive and the clock face lost pieces, so there the test is much stricter.
            if inside and area < limit and np.abs(frame[hole].astype(np.float32).mean(axis=0) - backdrop).max() > (WALLED_GAP if walled else 45):
                rgba[hole, :3] = frame[hole]
                rgba[hole, 3] = 255
        if walled:  # and nothing well inside the outline stays half see-through
            deep = cv2.erode((rgba[..., 3] > 40).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0
            thin = deep & (rgba[..., 3] < 250)
            rgba[thin, :3] = frame[thin]
            rgba[thin, 3] = 255
    x0, y0, x1, y1 = sprites._bbox(rgba[..., 3])
    return rgba[y0:y1, x0:x1]


def sheet() -> Path:
    CUT.mkdir(parents=True, exist_ok=True)
    tiles = []
    for path in sorted(RAW.glob("*.png")):
        piece = cut(path, tidy=True)
        cv2.imwrite(str(CUT / path.name), piece)
        tile = np.full((320, 320, 3), (60, 40, 46), np.float32)
        s = 300 / max(piece.shape[:2])
        small = cv2.resize(piece, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
        y, x = (320 - small.shape[0]) // 2, (320 - small.shape[1]) // 2
        a = small[..., 3:] / 255
        tile[y : y + small.shape[0], x : x + small.shape[1]] = small[..., :3] * a + tile[y : y + small.shape[0], x : x + small.shape[1]] * (1 - a)
        tile = tile.astype(np.uint8)
        cv2.putText(tile, path.stem, (6, 314), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (235, 235, 235), 1, cv2.LINE_AA)
        tiles.append(tile)
    while len(tiles) % 8:
        tiles.append(np.full((320, 320, 3), (60, 40, 46), np.uint8))
    dest = CUT.parent / "sheet.jpg"
    cv2.imwrite(str(dest), np.vstack([np.hstack(tiles[i : i + 8]) for i in range(0, len(tiles), 8)]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return dest


# The seed kept for each piece, chosen by eye on the contact sheet.
CHOSEN = {
    "house_tall": 22, "house_wide": 22, "house_bakery": 21, "house_inn": 21, "house_round": 22, "house_tower": 22,
    "house_shop": 22, "house_small": 22, "lamp_post": 22, "fountain": 22, "well": 21, "stall": 22, "barrels": 21,
    "bench": 21, "signpost": 22, "tree": 21, "cart": 21, "fence": 22, "lantern": 22,
    "cloud": 22, "seagull": 21, "pumpkin": 22, "loaf": 22,
    # second versions of a few pieces, so the town does not repeat itself
    "house_tall_b": 21, "house_inn_b": 22, "house_round_b": 21, "house_bakery_b": 22, "tree_b": 22,
    "xmas_tree": 22,  # of four seeds
}  # fmt: skip
WALLED_GAP = 17.5  # on a house, a hole this close to the backdrop colour is a real gap (under a hanging sign: 7 and 16; the clock face: 19 and more)
SHADE_REACH, SHADE_DARKER = 121, 28.0  # how wide a notch is closed (pixels of the 1024 picture), how much darker than the backdrop its content must be
MASSIVE = {"fountain", "pumpkin", "loaf", "barrels", "cloud", "xmas_tree"}  # objects with no hole through them
SMALL = {"cloud", "seagull", "pumpkin", "loaf", "lantern"}  # drawn small on screen
HERO_STEP = 2  # one walk frame in two is kept: the page plays the walk at twice its speed anyway
ROSTER = ["shepherdess", "keeper", "librarian", "cook"]
VIEWS = ("side", "front", "back")
HERO_CELL = 320  # height of a hero's cell in the world's atlases, in pixels
GROUND = (
    "Seen from directly above, flat lay: a floor of irregular rounded cobblestones made of modelling clay in warm "
    "grey, sand and pale terracotta, with thumbprints, pressed close together with dark clay in the joints. Soft "
    "even studio light, no shadows, no objects. The cobblestones fill the whole picture edge to edge at the same size."
)


def ground() -> None:
    comfy = Comfy()
    for seed in (31, 32):
        dest = RAW.parent / f"ground_{seed}.png"
        if not dest.exists():
            klein_t2i(comfy, GROUND, dest, width=1024, height=1024, seed=seed, upsample=False)


def _webp(path: Path, image: np.ndarray, quality: int = 90) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image, [cv2.IMWRITE_WEBP_QUALITY, quality])


def _feet_x(rgba: np.ndarray) -> float:
    """Mean column of what touches the ground, as a share of the width."""
    alpha = rgba[..., 3] > 128
    rows = np.flatnonzero(alpha.any(axis=1))
    band = alpha[max(rows[-1] - max(2, int(0.03 * len(rows))), 0) : rows[-1] + 1]
    return float(np.flatnonzero(band.any(axis=0)).mean() / alpha.shape[1])


def _no_ground_crumbs(cell: np.ndarray) -> np.ndarray:
    """Drop the specks the matte leaves under a lifted boot (what remains of a faint shadow):
    small, detached from the figure, and at the very bottom of the cell."""
    solid = (cell[..., 3] > 40).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count <= 2:
        return cell
    out, limit = cell.copy(), 0.004 * solid.sum()
    for i in range(1, count):
        if stats[i, cv2.CC_STAT_AREA] < limit and stats[i, cv2.CC_STAT_TOP] > 0.9 * cell.shape[0]:
            out[labels == i] = 0
    return out


def export_hero(slug: str) -> dict:
    """A hero for the world: the three walks at a size a phone can load, and a standing pose
    per view cut out of the still each walk was made from (there is no idle clip)."""
    src, run = ROOT / "runs" / "viewer" / "heroes" / slug, ROOT / "runs" / "j2" / "heroes" / slug
    card = json.loads((src / "hero.json").read_text())
    out = {**card, "slug": slug, "views": {}}
    for view in VIEWS:
        atlas = json.loads((src / f"walk_{view}.json").read_text())
        sheet_in = cv2.imread(str(src / atlas["image"]), cv2.IMREAD_UNCHANGED)
        cells = [sheet_in[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]] for f in atlas["frames"]][::HERO_STEP]
        scale = HERO_CELL / atlas["cell"]["h"]
        w = int(round(atlas["cell"]["w"] * scale / 2)) * 2
        # Height of the figure inside its cell, to bring the still to the same size.
        tall = float(np.mean([np.ptp(np.flatnonzero((c[..., 3] > 128).any(axis=1))) + 1 for c in cells])) * scale
        still = cut(run / f"{view}.png")
        k = tall / still.shape[0]
        still = cv2.resize(still, (max(2, int(round(still.shape[1] * k))), int(round(tall))), interpolation=cv2.INTER_AREA)
        # One extra cell at the end holds the standing pose, its feet on the walk's anchor.
        cols, count = 7, len(cells) + 1
        rows = -(-count // cols)
        base = int(round(atlas["anchor"]["y"] * HERO_CELL))
        left = int(round(atlas["anchor"]["x"] * w - _feet_x(still) * still.shape[1]))
        # A standing pose wider than the walk (a tail, a spoon held out) was cut by the cell's
        # edge: the cell is widened on that side for every frame, and the anchor moves with it.
        grow_l = max(0, -left)
        grow_r = max(0, left + still.shape[1] - w)
        grow_r += (grow_l + grow_r) % 2
        anchor_x = (atlas["anchor"]["x"] * w + grow_l) / (w + grow_l + grow_r)
        inner, w, left = w, w + grow_l + grow_r, left + grow_l
        sheet_out = np.zeros((rows * HERO_CELL, cols * w, 4), np.uint8)
        for i, c in enumerate(cells):
            small = cv2.resize(c, (inner, HERO_CELL), interpolation=cv2.INTER_AREA)
            x = (i % cols) * w + grow_l
            sheet_out[(i // cols) * HERO_CELL : (i // cols + 1) * HERO_CELL, x : x + inner] = small
        i = len(cells)
        cell = np.zeros((HERO_CELL, w, 4), np.uint8)
        y0 = base - still.shape[0]
        sx0, sx1 = max(0, -left), min(still.shape[1], w - left)
        sy0 = max(0, -y0)
        cell[y0 + sy0 : base, left + sx0 : left + sx1] = still[sy0:, sx0:sx1]
        sheet_out[(i // cols) * HERO_CELL : (i // cols + 1) * HERO_CELL, (i % cols) * w : (i % cols + 1) * w] = cell
        _webp(WEB / "heroes" / f"{slug}_{view}.webp", sheet_out)
        out["views"][view] = {
            "image": f"heroes/{slug}_{view}.webp", "cols": cols, "rows": rows, "frames": len(cells), "idle": i,
            "cell": [w, HERO_CELL], "anchor": [round(anchor_x, 4), atlas["anchor"]["y"]], "fps": atlas["fps"] / HERO_STEP,
            "groundSpeed": atlas.get("groundSpeed"),
        }  # fmt: skip
        # A run, where one was made for this view. Its cell is as tall as the walk's, but the
        # body inside is not always as big (a staff held higher fills the cell): `scale` is the
        # run's head over the walk's, and the page divides by it.
        # fixes.json can name the roll to use: {"run_back": {"use": "run_back_r2"}}
        fixes = json.loads((run / "fixes.json").read_text()) if (run / "fixes.json").exists() else {}
        run_json = run / "atlas" / f"{fixes.get(f'run_{view}', {}).get('use', f'run_{view}')}.json"
        if run_json.exists():
            ra = json.loads(run_json.read_text())
            rs = cv2.imread(str(run / "atlas" / ra["image"]), cv2.IMREAD_UNCHANGED)
            rc = [rs[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]] for f in ra["frames"]][::HERO_STEP]
            k = HERO_CELL / ra["cell"]["h"]
            rw = int(round(ra["cell"]["w"] * k / 2)) * 2
            rc = [_no_ground_crumbs(c) for c in rc]
            scale = headsize.head_scale(run / "atlas" / f"walk_{view}.json", run_json)["scale"]
            rcols = 4
            rrows = -(-len(rc) // rcols)
            sheet_run = np.zeros((rrows * HERO_CELL, rcols * rw, 4), np.uint8)
            for n, c in enumerate(rc):
                sheet_run[(n // rcols) * HERO_CELL : (n // rcols + 1) * HERO_CELL, (n % rcols) * rw : (n % rcols + 1) * rw] = cv2.resize(c, (rw, HERO_CELL), interpolation=cv2.INTER_AREA)
            _webp(WEB / "heroes" / f"{slug}_{view}_run.webp", sheet_run)
            out["views"][view]["run"] = {
                "image": f"heroes/{slug}_{view}_run.webp", "cols": rcols, "rows": rrows, "frames": len(rc),
                "cell": [rw, HERO_CELL], "anchor": [ra["anchor"]["x"], ra["anchor"]["y"]], "fps": ra["fps"] / HERO_STEP,
                "groundSpeed": ra.get("groundSpeed"), "scale": scale,
            }  # fmt: skip
    return out


# Words painted on a piece after it is cut: (text, the board's box as fractions of the piece:
# left, top, right, bottom, which way its arrow points). The model was asked for blank boards
# (it cannot be trusted to spell), so the names are set in type and soaked into the wood.
LETTERED = {
    "signpost": [("France", 0.168, 0.063, 0.913, 0.206, -1), ("Switzerland", 0.189, 0.247, 0.842, 0.385, 1), ("Japan", 0.106, 0.429, 0.811, 0.563, 1)],
}
LETTER_FONT = "/usr/share/fonts/opentype/urw-base35/URWBookman-Demi.otf"  # fonts-urw-base35, installed with Ghostscript
LETTER_INK = (38, 22, 12)  # burnt umber, RGB


def letter(piece: np.ndarray, boards: list[tuple]) -> np.ndarray:
    """Paint one word on each board, all at the size the longest one allows. The ink multiplies
    the wood under it, so the grain and the fibres still show through the letters."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    h, w = piece.shape[:2]
    S = 3  # drawn three times too large, then reduced: smooth edges
    boxes = [(int(l * w), int(t * h), int(r * w), int(b * h)) for _, l, t, r, b, _ in boards]

    def fits(size: int) -> bool:
        font = ImageFont.truetype(LETTER_FONT, size * S)
        return all(font.getlength(text) <= 0.8 * (x1 - x0) * S and size <= 0.5 * (y1 - y0) for (text, *_), (x0, y0, x1, y1) in zip(boards, boxes))

    size = max(s for s in range(6, 200) if fits(s))
    font = ImageFont.truetype(LETTER_FONT, size * S)
    mask = Image.new("L", (w * S, h * S), 0)
    draw = ImageDraw.Draw(mask)
    for (text, *_, arrow), (x0, y0, x1, y1) in zip(boards, boxes):
        cx = (x0 + x1) / 2 + arrow * 0.03 * (x1 - x0)  # a little towards the point, where the board goes on
        draw.text((cx * S, (y0 + y1) / 2 * S), text, font=font, fill=255, anchor="mm")
    mask = mask.filter(ImageFilter.GaussianBlur(0.5 * S)).resize((w, h), Image.LANCZOS)
    k = (np.asarray(mask, np.float32) / 255 * 0.86)[..., None]
    ink = np.array(LETTER_INK[::-1], np.float32) / 255  # the piece is BGRA
    out = piece.astype(np.float32)
    out[..., :3] = out[..., :3] * (1 - k) + out[..., :3] * ink * 1.25 * k
    return np.clip(out, 0, 255).astype(np.uint8)


def piece_of(name: str) -> np.ndarray:
    """One piece of the set as the page loads it: cut out, lettered if it bears words, reduced."""
    piece = cut(RAW / f"{name.removesuffix('_b')}_{CHOSEN[name]}.png", tidy=True, massive=name in MASSIVE, pale=name == "cloud",
                speck=0.05 if name.startswith("house") else 0.004, walled=name.startswith("house") or name == "fountain",
                shaded=name == "fountain")
    if name in LETTERED:
        piece = letter(piece, LETTERED[name])
    s = min(1.0, (256 if name in SMALL else 640) / max(piece.shape[:2]))
    return cv2.resize(piece, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)


def export(ground_seed: int = 31) -> None:
    pieces = {}
    for name in CHOSEN:
        piece = piece_of(name)
        _webp(WEB / "pieces" / f"{name}.webp", piece)
        pieces[name] = {"image": f"pieces/{name}.webp", "w": piece.shape[1], "h": piece.shape[0]}
    g = cv2.imread(str(RAW.parent / f"ground_{ground_seed}.png"))
    _webp(WEB / "ground.webp", g, 88)
    heroes = [export_hero(slug) for slug in ROSTER]
    (WEB / "world.json").write_text(json.dumps({"pieces": pieces, "heroes": heroes, "ground": "ground.webp"}, indent=1))
    total = sum(f.stat().st_size for f in WEB.rglob("*") if f.is_file())
    print(f"{len(pieces)} pieces, {len(heroes)} heroes, {total / 1e6:.1f} MB in {WEB}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["generate", "ground", "sheet", "export"])
    args = parser.parse_args()
    if args.step == "generate":
        generate()
    elif args.step == "sheet":
        print(sheet())
    elif args.step == "ground":
        ground()
    elif args.step == "export":
        export()
