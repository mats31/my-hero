"""How big a hero's head is in one atlas compared with another of the same view. Free.

Every atlas is scaled so that its own cycle fills the cell. A cycle in which a staff is held
higher, or the body leans and stretches, fills the cell differently, and the video model does
not draw the character at one size from clip to clip either. The head is the one part that
keeps its shape, so it is the ruler: its picture from the walk is searched for in the run at a
range of sizes, and the size that matches best is the run's scale against the walk.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np


def _cells(json_path: Path) -> list[np.ndarray]:
    atlas = json.loads(json_path.read_text())
    sheet = cv2.imread(str(json_path.with_name(atlas["image"])), cv2.IMREAD_UNCHANGED)
    return [sheet[f["y"] : f["y"] + f["h"], f["x"] : f["x"] + f["w"]] for f in atlas["frames"]]


def _grey(cell: np.ndarray) -> np.ndarray:
    a = cell[..., 3:].astype(np.float32) / 255
    return cv2.cvtColor((cell[..., :3] * a + 128 * (1 - a)).astype(np.uint8), cv2.COLOR_BGR2GRAY)


def head_scale(walk_json: Path, other_json: Path, head: tuple[float, float, float, float] | None = None) -> dict:
    """Scale of the head in `other` over the head in `walk` (1.08: 8 % bigger in `other`).
    `head` is the head's box in the walk's cell as fractions (x0, y0, x1, y1); by default the
    biggest blob in the top third of the figure, which is the head on these big-headed puppets."""
    walk, other = _cells(walk_json), _cells(other_json)
    scales, scores = [], []
    for wi in range(0, len(walk), max(1, len(walk) // 4)):
        cell = walk[wi]
        h, w = cell.shape[:2]
        if head:
            x0, y0, x1, y1 = int(head[0] * w), int(head[1] * h), int(head[2] * w), int(head[3] * h)
        else:
            solid = cell[..., 3] > 128
            rows = np.flatnonzero(solid.any(axis=1))
            y0, y1 = rows[0], rows[0] + int(0.36 * (rows[-1] - rows[0]))
            # the biggest blob in that band is the head; a staff or a spoon held beside it is not
            count, labels, stats, _ = cv2.connectedComponentsWithStats(solid[y0:y1].astype(np.uint8))
            big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            x0, x1 = int(stats[big, cv2.CC_STAT_LEFT]), int(stats[big, cv2.CC_STAT_LEFT] + stats[big, cv2.CC_STAT_WIDTH])
            y0, y1 = y0 + int(stats[big, cv2.CC_STAT_TOP]), y0 + int(stats[big, cv2.CC_STAT_TOP] + stats[big, cv2.CC_STAT_HEIGHT])
            keep = np.zeros(solid.shape, bool)
            keep[y0:y1][labels[stats[big, cv2.CC_STAT_TOP] : stats[big, cv2.CC_STAT_TOP] + stats[big, cv2.CC_STAT_HEIGHT]] == big] = True
            cell = cell.copy()
            cell[~keep, 3] = 0
        template = _grey(cell)[y0:y1, x0:x1]
        for oi in range(0, len(other), max(1, len(other) // 4)):
            target = cv2.copyMakeBorder(_grey(other[oi]), 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=128)
            best = (-1.0, 1.0)
            for s in np.arange(0.74, 1.36, 0.01):
                t = cv2.resize(template, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
                if t.shape[0] >= target.shape[0] or t.shape[1] >= target.shape[1]:
                    continue
                score = float(cv2.matchTemplate(target, t, cv2.TM_CCOEFF_NORMED).max())
                if score > best[0]:
                    best = (score, float(s))
            scales.append(best[1])
            scores.append(best[0])
    return {"scale": round(float(np.median(scales)), 3), "spread": round(float(np.percentile(scales, 75) - np.percentile(scales, 25)), 3), "score": round(float(np.median(scores)), 3)}
