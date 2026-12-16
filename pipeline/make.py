"""J2: the whole pipeline, from a typed sentence to sprite atlases in the viewer.

    python -m pipeline.make "a shy lighthouse keeper who talks to seagulls" --slug keeper

    1. agent     name guard, then the hero sheet               local model   pipeline/hero.py
    2. stills    front, then side and back from the front      Klein + LoRA  pipeline/hero.py
    3. checks    closed questions on each still, up to 3 tries local model   pipeline/hero.py
    4. clips     one walk per direction from the stills        FLUX video    pipeline/j2_video.py  (paid)
    5. atlases   cut-out, loop, drift, ground speed, packing   code          pipeline/sprites.py
    6. QC        loop, feet, colours, questions on frames      code + model  pipeline/qc.py
       a direction that fails is rolled once more, if the ceiling in ledger/budget.json allows
    7. export    atlases and the hero card to runs/viewer/heroes/<slug>/ (the dev viewer and the
                 world export read them there; they are too heavy to ship)

A step whose output is already on disk is not done again, so the command can be re-run
after a failure without paying twice for a clip. Running it on a finished hero repeats
steps 6 and 7 only; if quality control then fails a direction, the re-roll in step 6 is
a paid call like any other (--no-reroll turns it off).
Everything is logged in runs/j2/heroes/<slug>/ (log.json, agent_calls.json, qc.json, make.json).
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

from pipeline import bfl, hero, j2_video, qc
from pipeline.llm import LocalModel

ROOT = Path(__file__).resolve().parent.parent
HEROES = ROOT / "runs" / "j2" / "heroes"
WEB = ROOT / "runs" / "viewer" / "heroes"
VIEWS = ["side", "front", "back"]


def export(slug: str, tags: dict[str, str]) -> Path:
    """Copy the chosen atlases and the hero's card where the viewer loads them."""
    src, dest = HEROES / slug, WEB / slug
    dest.mkdir(parents=True, exist_ok=True)
    for view in VIEWS:
        name = f"walk_{view}{'_' + tags[view] if tags.get(view) else ''}"
        atlas = json.loads((src / "atlas" / f"{name}.json").read_text())
        atlas["image"] = f"walk_{view}.png"
        atlas["source"] = {"loop": atlas["source"]["loop"]}  # no local paths in what is served
        (dest / f"walk_{view}.json").write_text(json.dumps(atlas))
        shutil.copyfile(src / "atlas" / f"{name}.png", dest / f"walk_{view}.png")
    bible = json.loads((src / "bible.json").read_text())
    card = {k: bible[k] for k in ("name", "class", "sentence", "stats")}
    (dest / "hero.json").write_text(json.dumps(card, indent=2))
    return dest


def make(sentence: str, slug: str, reroll: bool = True, stills_only: bool = False) -> dict:
    folder = HEROES / slug
    log: dict = {"slug": slug, "sentence": sentence, "steps": [], "started": time.strftime("%Y-%m-%dT%H:%M:%S")}

    def note(step: str, **what) -> None:
        log["steps"].append({"step": step, **what})
        print(f"[{slug}] {step}: {what}")

    # 1 to 3
    if all((folder / f"{v}.png").exists() for v in ("front", "side", "back")) and (folder / "bible.json").exists():
        note("hero", done="already on disk")
    else:
        result = hero.make_hero(sentence, slug)
        note("hero", unresolved=result.get("unresolved", []), seconds=result.get("seconds"))
        if result.get("unresolved"):  # no clip is paid for from a still that failed its checks
            log["status"] = "stopped: a still failed its checks three times"
            (folder / "make.json").write_text(json.dumps(log, indent=2))
            return log

    if stills_only:
        log["status"] = "stopped after the stills, as asked"
        (folder / "make.json").write_text(json.dumps(log, indent=2))
        return log

    # 4 and 5
    tags = {v: "" for v in VIEWS}
    for view in VIEWS:
        if (folder / "atlas" / f"walk_{view}.json").exists():
            note(f"clip {view}", done="already on disk")
            continue
        if (folder / "video" / f"walk_{view}.mp4").exists():  # paid for already: only its atlas is missing
            j2_video.build_atlas(slug, view)
            note(f"clip {view}", done="clip already on disk, atlas rebuilt")
            continue
        try:
            entry = j2_video.run(slug, view)
        except bfl.BudgetError as error:  # the ceiling is the owner's: stop cleanly, nothing was sent
            note(f"clip {view}", refused=str(error))
            log["status"] = f"stopped: the {view} clip would pass the spending ceiling"
            (folder / "make.json").write_text(json.dumps(log, indent=2))
            return log
        note(f"clip {view}", status=entry["status"], cost=entry.get("cost"))
        if entry["status"] != "Ready":
            log["status"] = f"stopped: the {view} clip was not delivered"
            (folder / "make.json").write_text(json.dumps(log, indent=2))
            return log

    # 6
    model = LocalModel()
    report = qc.run(slug, model=model, tags=tags)
    note("qc", passed=report["passed"], failed=report["failed"])
    if not report["passed"] and reroll:
        first = report
        # Only a direction whose clip is at fault is rolled again. A fault that the still
        # shares (qc "upstream") would come back in every clip made from it.
        for view in [v for v in VIEWS if first["views"][v]["failed"]]:
            if bfl.spent() + bfl.estimate("fast", "hd", 5, True) > bfl.cap():
                note(f"reroll {view}", skipped="the ceiling does not allow another clip")
                continue
            entry = j2_video.run(slug, view, tag="r2")
            note(f"reroll {view}", status=entry["status"], cost=entry.get("cost"))
            if entry["status"] == "Ready":
                tags[view] = "r2"
        if any(tags.values()):
            report = qc.run(slug, model=model, tags=tags)
            # A second roll is not better by right: keep, per direction, the one with fewer faults.
            back = [v for v in VIEWS if tags[v] and len(report["views"][v]["failed"]) >= len(first["views"][v]["failed"])]
            for view in back:
                tags[view] = ""
                note(f"reroll {view}", kept="the first clip: the second is no better")
            if back:
                report = qc.run(slug, model=model, tags=tags)
            note("qc after reroll", passed=report["passed"], failed=report["failed"])
    if report.get("upstream"):
        note("upstream", faults=report["upstream"])

    # 7
    if report["passed"]:
        note("export", folder=str(export(slug, tags).relative_to(ROOT)))
        log["status"] = "done" if not report.get("upstream") else "done, with faults that come from the stills (see upstream)"
    else:
        log["status"] = "stopped: quality control failed, nothing exported"
    log["tags"] = tags
    (folder / "make.json").write_text(json.dumps(log, indent=2))
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sentence")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--no-reroll", action="store_true", help="never pay for a second clip")
    parser.add_argument("--stills-only", action="store_true", help="stop before the paid clips, to look at the stills first")
    args = parser.parse_args()
    print(json.dumps(make(args.sentence, args.slug, reroll=not args.no_reroll, stills_only=args.stills_only), indent=2))
