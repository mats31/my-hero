"""J2, first half of the pipeline: from a typed sentence to three checked still views.

    sentence -> guard -> hero sheet ("bible") -> front view -> side and back views -> checks

    python -m pipeline.hero "a shy lighthouse keeper who talks to seagulls" --slug keeper

Who does what:
- The language model (`pipeline/llm.py`) invents the hero and answers closed
  questions about pictures. Its instructions are the text files in
  `pipeline/prompts/agent_*.txt`.
- This program writes every image prompt itself, from the fields of the hero
  sheet. The model chooses *what* the hero is; the wording that the image model
  responds to was found by experiment (J1) and is not left to chance.
- Every answer of the model is checked, and every attempt, kept or thrown away,
  is written to the hero's folder.

Everything here runs on the local GPU and costs nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import cv2
import numpy as np

from pipeline import sprites
from pipeline.comfy import Comfy, klein_edit, klein_t2i
from pipeline.j1_dataset import TRIGGER, VIEWS
from pipeline.llm import LocalModel

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "pipeline" / "prompts"
OUT = ROOT / "runs" / "j2" / "heroes"
LORA = "clay_000002000.safetensors"  # checkpoint chosen at J1

KEYS = ["NAME", "CLASS", "KIND", "BUILD", "HEAD", "TOP", "BOTTOM", "FEET", "PROP", "SIGN", "STATS"]
# Left alone, the model dresses every hero alike (three heroes, three pairs of brown trousers,
# two burgundy hats). The colours are therefore dealt by the code, a different hand for each
# hero of the roster. No green, and nothing close to it: the backdrop is keyed out.
PALETTES = [
    ["mustard yellow", "slate blue", "cream"],
    ["rust orange", "charcoal grey", "ivory"],
    ["plum purple", "ochre", "pale grey"],
    ["sky blue", "terracotta", "white"],
    ["crimson red", "navy blue", "sand"],
    ["coral pink", "cobalt blue", "cream"],
    ["lavender", "dark brown", "butter yellow"],
    ["burnt orange", "deep purple", "beige"],
    ["powder pink", "indigo", "tan"],
    ["scarlet", "black", "gold yellow"],
]
# Animals whose tail shows from behind: without it a fox seen from the back reads as a cat.
TAILED = ["fox", "cat", "dog", "wolf", "mouse", "rat", "squirrel", "raccoon", "monkey", "lizard", "dragon", "badger", "otter", "beaver"]
STAT_NAMES = ["strength", "wit", "charm", "speed"]
# The model was trained to expand prompts and tends to keep talking. A field ends at the
# first of these: what follows is staging ("as if whispering"), not the object itself.
RUN_ON = [";", " as if", " as though", ", as ", ", leaving", ", its ", ", his ", ", her ", " while ", " held ", " aimed", ", with "]
# A field that contains one of these describes a pose or a scene, not a part of the hero.
STAGING = ["character", "figure", "scene", "backdrop", "stands", "standing", "planted", "posture", "facing"]
MAX_WORDS = 14
DANGLING = {"a", "an", "the", "and", "or", "of", "with", "over", "under", "in", "on", "into", "to", "its", "his", "her", "by", "at", "from", "beneath", "tied", "tucked"}
# The stills are checked for writing; a sheet that asks for some would fail every time.
WRITING = ["reading", "letters", "lettering", "word", "words", "written", "inscribed", "initials", "numbers", "text", "saying"]
BANNED = ["green", "glass", "transparent", "veil", "see-through"]


# ---------------------------------------------------------------- step 1: the hero sheet


def guard(model: LocalModel, sentence: str) -> tuple[str, dict]:
    """Originality rule: a sentence that names an existing work keeps only its archetype."""
    answer = model.ask((PROMPTS / "agent_guard.txt").read_text(), f'The sentence: "{sentence}"', max_length=6)
    named = answer.lower().startswith("yes")
    note = {"sentence": sentence, "names_existing_work": named}
    if named:
        rewritten = model.ask(
            (PROMPTS / "agent_archetype.txt").read_text(), f'The sentence: "{sentence}"', max_length=60
        )
        # The model ignores the length limit. Only the first clause is the archetype; the rest
        # is costume and scenery it adds on its own.
        rewritten = rewritten.strip().strip('"').split("\n")[0].split(", ")[0].rstrip(".")
        rewritten = " ".join(rewritten.split()[:14])
        note["rewritten"] = rewritten
        if len(rewritten.split()) < 3:
            raise RuntimeError(f"the sentence names an existing work and could not be reduced to an archetype: {rewritten!r}")
        return rewritten, note
    return sentence, note


def _clip(value: str) -> str:
    """Keep the object, drop the staging: cut at the first run-on marker, then at a comma if still long."""
    value = value.strip().rstrip(".")
    cut = min([value.find(m) for m in RUN_ON if m in value] or [len(value)])
    value = value[:cut].strip(" ,")
    while len(value.split()) > MAX_WORDS and "," in value:
        value = value[: value.rfind(",")].strip()
    words = value.split()[:MAX_WORDS]
    # A cut in mid-phrase must not end on a word that announces something ("tied over a").
    while words and words[-1].lower().strip(",") in DANGLING:
        words.pop()
    return " ".join(words).strip(" ,")


def parse_bible(text: str, palette: list[str] | None = None) -> tuple[dict, list[str]]:
    """Read the eleven `KEY: value` lines. Returns the fields and the list of problems found."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"\s*([A-Z]+)\s*:\s*(.+)", line)
        if match and match.group(1) in KEYS and match.group(1) not in fields:
            fields[match.group(1)] = match.group(2).strip()
    problems = [f"missing {key}" for key in KEYS if key not in fields]
    if problems:
        return fields, problems
    bible = {key.lower(): _clip(fields[key]) for key in KEYS[:-1]}
    bible["name"] = bible["name"].split()[0].strip(",")
    # Shoes belong to FEET. "trousers tucked into blue boots" next to "brown boots" made a
    # sheet that no picture could satisfy.
    bible["bottom"] = bible["bottom"].split(" tucked into ")[0]
    for article in ("a ", "an ", "one ", "the ", "single "):
        if bible["prop"].lower().startswith(article):
            bible["prop"] = bible["prop"][len(article) :]
    if not 1 <= len(bible["prop"].split()) <= 7 or "hand" in bible["prop"].lower().split():
        problems.append(f"prop is not one plain object: {bible['prop']!r}")
    for key in ("kind", "build", "head", "top", "bottom", "feet", "prop", "sign"):
        problems += [f"{key} describes staging ({word}): {bible[key]!r}" for word in STAGING if word in bible[key].lower().split()]
    numbers = [int(n) for n in re.findall(r"\d+", fields["STATS"])][:4]
    if len(numbers) != 4 or not all(1 <= n <= 10 for n in numbers):
        problems.append(f"stats unreadable: {fields['STATS']!r}")
    elif max(numbers) - min(numbers) < 5 and max(numbers) > min(numbers):
        # The model often gives four middling numbers however it is asked. Its ranking is kept
        # and stretched to run from 2 to 9, so the heroes do not all play alike.
        lo, hi = min(numbers), max(numbers)
        numbers = [round(2 + (n - lo) * 7 / (hi - lo)) for n in numbers]
    bible["stats"] = dict(zip(STAT_NAMES, numbers))
    look = " ".join(bible[k] for k in ("kind", "build", "head", "top", "bottom", "feet", "prop", "sign")).lower()
    problems += [f"forbidden word: {word}" for word in BANNED if word in look]
    if bible["sign"].lower() == bible["prop"].lower() or len(bible["sign"].split()) < 2:
        problems.append(f"sign is not a worn detail: {bible['sign']!r}")
    problems += [f"asks for writing ({word}): {bible[k]!r}" for k in ("head", "top", "bottom", "feet", "prop", "sign") for word in WRITING if word in bible[k].lower().replace('"', " ").split()]
    problems += [f"asks for writing: {bible[k]!r}" for k in ("head", "top", "bottom", "feet", "prop", "sign") if '"' in bible[k] or "“" in bible[k]]
    animal = next((w for w in bible["kind"].lower().split() if w in TAILED), None)
    if animal and "tail" not in look.replace(",", " ").split():
        # Asked for in the rules, and added here when the model forgets it (it failed a fox
        # sheet five times in a row on this point alone).
        bible["bottom"] += f" and a {animal} tail"
    if palette:
        # A colour counts when its last word is there: "slate blue" is found in "blue coat".
        used = [c for c in palette if c.split()[-1] in look]
        if len(used) < 2:
            problems.append(f"only {len(used)} of the given colours used: {palette}")
        bible["palette"] = palette
    return bible, problems


def write_bible(model: LocalModel, sentence: str, attempts: int = 5, palette: list[str] | None = None) -> tuple[dict, list[dict]]:
    """Ask for a hero sheet until one passes the checks. Returns the sheet and the trail of attempts."""
    system = (PROMPTS / "agent_bible.txt").read_text()
    ask = f'The sentence: "{sentence}"'
    if palette:
        ask += f", colours {palette[0]}, {palette[1]} and {palette[2]}"
    trail = []
    for attempt in range(attempts):
        # Attempt 0 is the model's most likely answer; later ones sample, to get a different hero.
        text = model.ask(system, ask, max_length=360, seed=attempt, temperature=0.2 if attempt == 0 else 0.5)
        bible, problems = parse_bible(text, palette)
        trail.append({"attempt": attempt, "raw": text, "problems": problems})
        if not problems:
            bible["sentence"] = sentence
            return bible, trail
    raise RuntimeError(f"no valid hero sheet after {attempts} attempts: {trail[-1]['problems']}")


# ---------------------------------------------------------------- step 2: the still views


def hand(bible: dict, view: str) -> str:
    """Which hand holds the object, said in a way an image model can follow: by where it is in
    the picture, not by "left" and "right" of the character.

    `prop_side` is the side of the front picture the object is on, read from the front still
    once it exists. On the left of the front picture means the character's right hand, which is
    the hand nearest to the viewer when the character faces right, and on the right of the
    picture when it is seen from behind.
    """
    side = bible.get("prop_side")
    if side not in ("left", "right") or view == "front":
        return "in one hand"
    if view == "side":
        return "in the hand nearest to the viewer" if side == "left" else "in the far hand, on the other side of the body"
    return f"in the hand on the {'right' if side == 'left' else 'left'} side of the picture"


FRONT_ONLY = {"badge", "emblem", "brooch", "pin", "medal", "button", "buttons", "pocket", "pockets", "crest", "collar", "necklace", "tie", "bow"}


def seen_from_behind(garment: str) -> str:
    """The garment as it is described for a back view: a detail pinned on the chest is left out."""
    parts = garment.split(" with ")
    tail = " with ".join(parts[1:]).replace(",", " ").lower().split()
    return parts[0] if FRONT_ONLY & set(tail) else garment


def description(bible: dict, view: str = "front") -> str:
    top = bible["top"]
    sign = f", {bible['sign']}" if bible.get("sign") else ""
    if view == "back":
        # What the sheet pins on the chest stays on the chest: the edit that turns the hero
        # copied a badge between the shoulder blades (J2 review).
        top, sign = seen_from_behind(top), ""
    return (
        f"{bible['kind']}, {bible['build']}, {bible['head']}, wearing {top}, "
        f"{bible['bottom']} and {bible['feet']}{sign}, holding {bible['prop']} {hand(bible, view)}"
    )


# The eyes are only named where a face can be seen: named in a back view, they are drawn on
# the back of the head (J1).
EYES = {
    "front": ", small glossy black bead eyes",
    "side": ", head in exact profile with the nose pointing right, only one small glossy black bead eye visible",
    "back": "",
}


def still_prompt(bible: dict, view: str, from_reference: bool = False) -> str:
    """The wording of the LoRA's training captions, plus the toy proportions."""
    same = "the same character as in the reference image, " if from_reference else ""
    plain = ", the back of the clothes is plain with no badge, emblem, pocket or buttons" if view == "back" else ""
    return (
        f"{TRIGGER}, {same}{VIEWS[view].lower()} of {description(bible, view)}, large round head{EYES[view]}{plain}, "
        "standing upright, whole figure in frame, plain flat green background"
    )


# ---------------------------------------------------------------- step 6 (stills): checks


def measure(path: Path) -> dict:
    """Checks that need no judgement: computed from the cut-out."""
    frame = cv2.imread(str(path))
    alpha = sprites.matte(frame, sprites.background_colour(frame))[..., 3]
    solid = alpha > 128
    ys, xs = np.nonzero(solid)
    h, w = solid.shape
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    # Transparent areas enclosed by the figure. Gaps between arm and body are normal; a large
    # share means the backdrop showed through the hero (glass, mesh) or the hero was green.
    n, labels, stats, _ = cv2.connectedComponentsWithStats((~solid).astype(np.uint8), 4)
    edge = set(labels[0]) | set(labels[-1]) | set(labels[:, 0]) | set(labels[:, -1])
    holes = sum(int(stats[i, cv2.CC_STAT_AREA]) for i in range(1, n) if i not in edge)
    return {
        "inside_frame": bool(x0 > 8 and y0 > 8 and x1 < w - 8 and y1 < h - 8),
        "height_share": round((y1 - y0) / h, 3),
        "hole_share": round(holes / max(1, int(solid.sum())), 4),
    }


QUESTIONS = {
    # question -> expected start of the answer, per view (None: not asked for that view)
    "Can you see the character's face?": {"front": "yes", "side": "yes", "back": "no"},
    "Is there more than one character in the picture?": {"front": "no", "side": "no", "back": "no"},
    "Is there any writing, letters or numbers on the character's clothes or on the background?": {"front": "no", "side": "no", "back": "no"},
    "Is the character holding {prop}?": {"front": "yes", "side": "yes", "back": None},
    "Is there a badge, emblem or brooch on the character's back?": {"front": None, "side": None, "back": "no"},
    # A profile shows one eye. Two means the head stayed turned towards the viewer, or the
    # face was drawn flat on the side of the head. Counting is asked, not "is it a profile?":
    # to that question the model answers yes whatever the picture shows.
    "How many eyes of the character can you see? Answer with a number.": {"front": "2", "side": "1", "back": "0"},
}


SIDE_SYSTEM = (
    "You look at one picture of a toy character on a plain green background and answer one question about it.\n"
    "Answer with one word: left or right."
)


def prop_side(model: LocalModel, path: Path, bible: dict) -> str:
    """Side of the picture the carried object is on. Tested on the six front and back stills of
    J2 and on their mirror images: 12 right answers out of 12."""
    answer = model.ask(SIDE_SYSTEM, f"On which side of the picture is the {bible['prop']}: the left side or the right side?", image=path, max_length=4)
    answer = answer.lower().strip(" .")
    return answer if answer in ("left", "right") else "unknown"


def check_still(model: LocalModel, path: Path, bible: dict, view: str) -> dict:
    system = (PROMPTS / "agent_qc.txt").read_text()
    result = {"file": path.name, "view": view, "measured": measure(path), "answers": {}, "failed": []}
    m = result["measured"]
    if not m["inside_frame"]:
        result["failed"].append("figure touches the edge of the picture")
    if not 0.5 <= m["height_share"] <= 0.95:
        result["failed"].append(f"figure height is {m['height_share']:.0%} of the picture")
    if m["hole_share"] > 0.06:
        result["failed"].append(f"backdrop shows through the figure ({m['hole_share']:.1%})")
    for template, expected in QUESTIONS.items():
        if expected[view] is None:
            continue
        question = template.format(prop=f"a {bible['prop']}")
        how = system.replace("one word: yes or no", "one number") if question.startswith("How many") else system
        answer = model.ask(how, question, image=path, max_length=6).lower().strip(" .")
        result["answers"][question] = answer
        if not answer.startswith(expected[view]):
            result["failed"].append(f"{question} -> {answer} (expected {expected[view]})")
    if view == "back" and bible.get("prop_side") in ("left", "right"):
        # Seen from behind, the object is on the other side of the picture.
        seen = prop_side(model, path, bible)
        result["answers"]["prop side"] = seen
        if seen == bible["prop_side"]:
            result["failed"].append(f"the object changed hands: on the {seen} in the front view and on the {seen} from behind")
    result["passed"] = not result["failed"]
    return result


# ---------------------------------------------------------------- the run


def next_palette(slug: str) -> list[str]:
    """A hand of colours no other hero of the roster wears."""
    taken = []
    for other in sorted(OUT.glob("*/bible.json")):
        if other.parent.name != slug:
            taken.append(json.loads(other.read_text()).get("palette"))
    free = [p for p in PALETTES if p not in taken]
    # Heroes made before palettes existed hold none: start after them rather than at the top.
    return (free or PALETTES)[len([t for t in taken if t is None]) % len(free or PALETTES)]


def make_hero(sentence: str, slug: str, tries: int = 3) -> dict:
    folder = OUT / slug
    attempts_dir = folder / "attempts"
    attempts_dir.mkdir(parents=True, exist_ok=True)
    comfy = Comfy()
    model = LocalModel(comfy=comfy)
    started = time.time()
    log: dict = {"slug": slug, "typed": sentence, "views": {}}

    used, log["guard"] = guard(model, sentence)
    bible, log["bible_attempts"] = write_bible(model, used, palette=next_palette(slug))
    (folder / "bible.json").write_text(json.dumps(bible, indent=2, ensure_ascii=False))

    front = None
    for view in ("front", "side", "back"):
        log["views"][view] = []
        kept = None
        for attempt in range(tries):
            dest = attempts_dir / f"{view}_{attempt}.png"
            seed = 1000 * (attempt + 1) + {"front": 0, "side": 100, "back": 200}[view]
            if view == "front":
                klein_t2i(comfy, still_prompt(bible, view), dest, seed=seed, upsample=False, lora=LORA)
            else:
                # Side and back are drawn from the front image, so they show the same hero.
                klein_edit(comfy, still_prompt(bible, view, True), [front], dest, seed=seed, upsample=False, lora=LORA)
            check = check_still(model, dest, bible, view)
            check["attempt"], check["seed"] = attempt, seed
            log["views"][view].append(check)
            print(slug, view, attempt, "ok" if check["passed"] else check["failed"], flush=True)
            if check["passed"]:
                kept = dest
                break
        if kept is None:
            # Nothing passed: keep the attempt with the fewest failures and say so.
            best = min(log["views"][view], key=lambda c: len(c["failed"]))
            kept = attempts_dir / best["file"]
            log.setdefault("unresolved", []).append({"view": view, "kept": best["file"], "failed": best["failed"]})
        final = folder / f"{view}.png"
        final.write_bytes(kept.read_bytes())
        if view == "front":
            front = final
            # From here on the object's hand is fixed: the other views are told where it goes.
            bible["prop_side"] = prop_side(model, front, bible)
            (folder / "bible.json").write_text(json.dumps(bible, indent=2, ensure_ascii=False))

    log["seconds"] = round(time.time() - started, 1)
    (folder / "log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False))
    (folder / "agent_calls.json").write_text(json.dumps(model.calls, indent=2, ensure_ascii=False))
    sheet(slug)
    return log


def redo_view(slug: str, view: str, tries: int = 3) -> dict:
    """Draw one side or back view again from the hero's front still, with the current rules.
    The earlier attempts are kept; the new ones are numbered after them."""
    folder = OUT / slug
    comfy = Comfy()
    model = LocalModel(comfy=comfy)
    bible = json.loads((folder / "bible.json").read_text())
    front = folder / "front.png"
    if bible.get("prop_side") not in ("left", "right"):
        bible["prop_side"] = prop_side(model, front, bible)
        (folder / "bible.json").write_text(json.dumps(bible, indent=2, ensure_ascii=False))
    done = len(list((folder / "attempts").glob(f"{view}_*.png")))
    trail = []
    for attempt in range(done, done + tries):
        dest = folder / "attempts" / f"{view}_{attempt}.png"
        seed = 1000 * (attempt + 1) + {"side": 100, "back": 200}[view]
        klein_edit(comfy, still_prompt(bible, view, True), [front], dest, seed=seed, upsample=False, lora=LORA)
        check = check_still(model, dest, bible, view)
        check["attempt"], check["seed"] = attempt, seed
        trail.append(check)
        print(slug, view, attempt, "ok" if check["passed"] else check["failed"], flush=True)
        if check["passed"]:
            (folder / f"{view}.png").write_bytes(dest.read_bytes())
            sheet(slug)
            break
    log = json.loads((folder / "log.json").read_text())
    log.setdefault("redone", []).append({"view": view, "attempts": trail})
    (folder / "log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False))
    return {"view": view, "passed": bool(trail and trail[-1]["passed"]), "attempts": trail}


def sheet(slug: str, cell: int = 512) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    folder = OUT / slug
    bible = json.loads((folder / "bible.json").read_text())
    im = Image.new("RGB", (cell * 3, cell + 96), (24, 24, 28))
    draw = ImageDraw.Draw(im)
    stats = "  ".join(f"{k} {v}" for k, v in bible["stats"].items())
    draw.text((12, 8), f"{bible['name']}, {bible['class']}", fill="white", font=ImageFont.load_default(size=30))
    draw.text((12, 50), f"\"{bible['sentence']}\"   {stats}", fill=(200, 200, 205), font=ImageFont.load_default(size=20))
    for i, view in enumerate(("front", "side", "back")):
        im.paste(Image.open(folder / f"{view}.png").convert("RGB").resize((cell, cell), Image.LANCZOS), (i * cell, 96))
    dest = folder / "sheet.jpg"
    im.save(dest, quality=88)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sentence")
    parser.add_argument("--slug", required=True)
    args = parser.parse_args()
    result = make_hero(args.sentence, args.slug)
    print(json.dumps({k: result[k] for k in ("slug", "seconds") if k in result}), result.get("unresolved", "all views passed"))
