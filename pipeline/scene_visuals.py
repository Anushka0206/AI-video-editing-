"""Pictures that appear on the spoken word: animated icons and rolling numbers. The AI picks a word and an icon name; numbers come from the transcript."""
import re
from functools import lru_cache

from .rulebook import norm
from .schema import ROOT, read_json

ICONS = ROOT / "scene_kit" / "icons"
NUMBER = "number"
SCENE = "visual_scene"


@lru_cache(None)
def index():
    return read_json(ICONS / "index.json")


@lru_cache(None)
def triggers():
    return {w: name for name, i in index().items() for w in i["words"]}


@lru_cache(None)
def paths(name):
    svg = (ICONS / f"{name}.svg").read_text(encoding="utf-8")
    return [d for d in re.findall(r'<path d="([^"]+)"', svg) if not d.startswith("M0 0h24v24")]


def number(text):
    """'70' or '20%,' as shown on screen; None for a word without a number."""
    t = text.strip(" .,;:!?…\"'")
    return t if re.fullmatch(r"[₹$€£]?\d[\d,.]*(%|[kKmMxX+]|cr)?", t) and len(t) <= 9 else None


def suggest(first, last, words, used=()):
    """(word, icon) for a range, from the trigger words; a number with two digits or more wins."""
    big = [i for i in range(first, last + 1) if number(words[i].text) and len(re.sub(r"\D", "", words[i].text)) > 1]
    if big and NUMBER not in used:
        return big[0], NUMBER
    for i in range(first, last + 1):
        name = triggers().get(norm(words[i].text))
        if name and name not in used:
            return i, name


def place_badge(boxes, bottom, W, top=200, margin=60):
    """Centre and size of a badge that touches no head box ([x0, y0, x1, y1] in output pixels, one per moment), or None."""
    def free(x, y, r):
        for x0, y0, x1, y1 in boxes:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            dx, dy = max(0, abs(x - cx) - r), max(0, abs(y - cy) - r)
            if (2 * dx / (x1 - x0)) ** 2 + (2 * dy / (y1 - y0)) ** 2 < 1:
                return False
        return True
    centre = sum(b[0] + b[2] for b in boxes) / (2 * len(boxes)) if boxes else W / 2
    for size in (240, 210, 180, 150, 130):
        r = size / 2 + 12
        sides = [margin + size / 2, W - margin - size / 2]
        for x in sorted(sides, key=lambda x: -abs(x - centre)):
            for y in range(round(top + 150 + size / 2), top - 1 + round(size / 2), -30):  # beside the forehead first, then higher
                if y + r < bottom and free(x, y, r):
                    return dict(x=round(x), y=y, size=size)
            for y in range(round(top + 180 + size / 2), round(bottom - r), 30):
                if free(x, y, r):
                    return dict(x=round(x), y=y, size=size)
