"""Find a picture for a short English concept in the local libraries (Tabler line icons, Noto animated emoji).
Ids are "tabler:<name>" or "emoji:<codepoint>". No picture is better than a wrong one, so weak matches are refused."""
import re
from functools import lru_cache

from .schema import ROOT, read_json, write_json

LIB = ROOT / "scene_kit" / "library"
HISTORY = ROOT / "output" / "scene_pictures.json"
MIN_SCORE = .55
STOP = set("a an the of to in on for with and or is are be it its this that very some any".split())


def stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def tokens(text):
    return [stem(w) for w in re.findall(r"[a-z0-9]+", str(text).lower()) if w not in STOP]


@lru_cache(None)
def pictures():
    """id -> (name words, tag words, is emoji, popularity)."""
    out = {}
    for name, p in read_json(LIB / "tabler.json").items():
        out["tabler:" + name] = (frozenset(tokens(name)), frozenset(t for tag in p["tags"] for t in tokens(tag)), False, 0)
    for code, p in read_json(LIB / "noto.json").items():
        out["emoji:" + code] = (frozenset(tokens(p["names"][0] if p["names"] else "")), frozenset(t for n in p["names"][1:] for t in tokens(n)), True, p["popularity"])
    return out


@lru_cache(None)
def synonyms():
    return {stem(k): [stem(x) for x in v.split()] for k, v in read_json(LIB / "synonyms.json").items()}


def known(picture):
    return picture in pictures()


def paths(picture):
    return read_json_cached("tabler.json")[picture.split(":", 1)[1]]["paths"]


@lru_cache(None)
def read_json_cached(name):
    return read_json(LIB / name)


def lottie(picture):
    return read_json(LIB / "noto" / (picture.split(":", 1)[1] + ".json"))


def label(picture):
    kind, _, key = picture.partition(":")
    if kind != "emoji":
        return key or picture
    names = read_json_cached("noto.json").get(key, {}).get("names")
    return f"emoji {names[0]}" if names else picture


def score(words, name, tags):
    """0..about 1.3: how much of the concept the picture covers, less for words in its name that nobody asked for."""
    total, matched, best = 0.0, set(), 0.0
    for w in words:
        alts = synonyms().get(w, [])
        if w in name:
            best = 1.0
            matched.add(w)
        elif alts and alts[0] in name:  # the first synonym is the picture we would draw by hand
            best = .9
            matched |= name & set(alts)
        elif w in tags:
            best = .65
        else:
            hit = next((a for a in alts if a in name), None)
            matched |= {hit} if hit else set()
            best = .6 if hit else .4 if any(a in tags for a in alts) else 0.0
        total += best
    if not total:
        return 0.0
    covered = total / len(words)
    # "angry boss": the last word names the thing; finding only a helper word is not enough
    value = max(covered, .8) if best >= .9 and len(words) <= 3 else covered
    return value - .18 * len(name - matched) + (.3 if matched and name == matched and covered >= .5 else 0)


def search(concept, used=(), recent=(), allow_emoji=True):
    """(id, score) of the best picture, or None. allow_emoji=False looks in the line icons only (edit mode: emoji need a direction that allows them)."""
    words = tokens(concept)[:5]
    if not words:
        return None
    best = None
    for key, (name, tags, emoji, popularity) in pictures().items():
        if key in used or (not allow_emoji and key.startswith("emoji:")) or (key.startswith("tabler:brand-") and not set(words) >= name - {"brand"}):
            continue
        value = score(words, name, tags)
        if value < MIN_SCORE:
            continue
        rank = (round(value + (.06 if emoji else 0) - (.25 if key in recent else 0), 3), len(name), popularity, -len(key), key)
        if best is None or rank > best[0]:
            best = (rank, key, round(value, 2))
    return best and (best[1], best[2])


def recent(video):
    """Pictures of the last few other videos, so that videos do not all look alike."""
    seen = read_json(HISTORY) if HISTORY.exists() else {}
    return {p for name, ids in list(seen.items())[-4:] if name != video for p in ids}


def remember(video, ids):
    seen = read_json(HISTORY) if HISTORY.exists() else {}
    seen.pop(video, None)
    write_json(HISTORY, dict(list({**seen, video: list(ids)}.items())[-20:]))
