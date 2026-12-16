"""J4: assembles the short film from what `web/tests/film.mjs` filmed.

    cd web && node tests/film.mjs        # frames, edit list and sound into runs/j4/film/
    python -m pipeline.j4_film           # runs/j4/film.mp4 (1920 x 1080, 30 fps, H.264 + AAC)
    cd web && FILM_FORMAT=tall node tests/film.mjs
    python -m pipeline.j4_film tall      # runs/j4/film_tall.mp4 (1080 x 1920, the upright cut)

Nothing is generated here: the frames are screenshots of the site and of the pipeline cards,
the sound is the site's own, rendered offline. The picture starts on the town at once and fades out at the end; the sound fades in and out.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent
TALL = sys.argv[1:] == ["tall"]
FILM = ROOT / "runs" / "j4" / ("film_tall" if TALL else "film")
OUT = ROOT / "runs" / "j4" / ("film_tall.mp4" if TALL else "film.mp4")


def main() -> None:
    edit = json.loads((FILM / "edit.json").read_text())
    fps, seconds = edit["fps"], edit["seconds"]
    lines = []
    for part in edit["edit"]:
        for i in range(part["from"], part["to"]):
            lines.append(f"file '{FILM / part['scene'] / f'{i:04d}.jpg'}'\nduration {1 / fps:.6f}")
    listing = FILM / "frames.txt"
    listing.write_text("\n".join(lines) + "\n")
    fade = f"fade=t=out:st={seconds - 0.5:.2f}:d=0.5"  # no fade in: the first picture is the one a feed shows before playing
    sound = f"afade=t=in:st=0:d=0.3,afade=t=out:st={seconds - 1.2:.2f}:d=1.2,volume=4.0,alimiter=limit=0.89"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-r", str(fps), "-i", str(listing), "-i", str(FILM / "sound.wav"),
        "-vf", f"{fade},scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=full:out_range=tv,format=yuv420p",
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-af", sound, "-t", f"{seconds:.3f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", "slow", "-crf", "21", "-maxrate", "9M", "-bufsize", "18M", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(OUT),
    ], check=True)  # fmt: skip
    print(f"{OUT.relative_to(ROOT)}: {seconds:.1f} s, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
