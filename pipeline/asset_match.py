"""Map a word or phrase from the transcript to a real library asset by meaning: a LOCAL LOOKUP.

match_asset(text, context) -> {"id", "path", "score", "source"} or None.
Runtime reads only the saved index files in scene_kit/index/ (one per library, written once, offline, by
tools/build_icon_index.py). No AI call, no network call: normalise (lowercase, stem), exact and keyword hits, synonyms saved
in the index, then spelling-close words. Scores are deterministic. Below the threshold in config/rules.yaml (asset_match)
the answer is None: no icon is better than a wrong one. Every answer is an id that exists and a file that exists.

A new library (Lottie, stock images) is another index file with the same shape:
  {"source": name, "data": library json (optional), "synonyms": {word: [words]}, "items": {id: {"n": name words, "t": tag words, "file": path (optional)}}}"""
import difflib
import re
from functools import lru_cache
from pathlib import Path

from . import edit_config
from .schema import ROOT, read_json

STOP = set("a an the of to in on for with and or is are be it its this that very some any at by as from i you he she we they my your our".split())
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
       'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>\n')
SUFFIXES = (("ies", "y"), ("ing", ""), ("s", ""))


def stem(word, cfg):
    """ies -> y, drop ing, drop a plural s; only on words longer than min_stem_length plus the suffix."""
    for suffix, keep in SUFFIXES:
        if word.endswith(suffix) and len(word) > cfg["min_stem_length"] + len(suffix) - int(suffix == "s") and not (suffix == "s" and word.endswith("ss")):
            return word[:-len(suffix)] + keep
    return word


def tokens(text, cfg):
    return [stem(w, cfg) for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in STOP]


# ---------- runtime: load the saved indexes ----------
@lru_cache(None)
def _load_dir(folder):
    out = []
    for f in sorted(Path(folder).glob("*.json")):
        idx = read_json(f)
        out.append(prepare(idx))
    return tuple(out)


def prepare(idx):
    """Turn the saved lists into sets once, and keep the vocabulary for spelling-close lookups."""
    items = {k: (frozenset(v["n"]), frozenset(v["t"]), v.get("file")) for k, v in idx["items"].items()}
    vocab = sorted({w for n, t, _ in items.values() for w in n | t})
    return {"source": idx["source"], "data": idx.get("data"), "synonyms": idx.get("synonyms", {}), "items": items, "vocab": vocab}


def indexes(index=None, cfg=None):
    if index is None:
        return _load_dir(str(ROOT / edit_config.load()["asset_match"]["index_dir"]))
    return tuple(prepare(i) for i in ([index] if isinstance(index, dict) else index))


def forms(word, idx, cfg):
    """[(spelling, factor)]: the word itself, plus (when it is not in the index) the words spelled almost like it."""
    out = [(word, 1.0)]
    if word not in idx["vocab"]:
        for c in difflib.get_close_matches(word, idx["vocab"], n=cfg["fuzzy_candidates"], cutoff=cfg["fuzzy_cutoff"]):
            out.append((c, cfg["fuzzy_weight"] * difflib.SequenceMatcher(None, word, c).ratio()))
    return out


def word_score(word, alts, name, tags, cfg):
    """(score, name words matched) for one spelling against one item."""
    if word in name:
        return cfg["score_name"], {word}
    if alts and alts[0] in name:  # the first synonym is the picture we would draw by hand
        return cfg["score_synonym_name"], name & set(alts)
    if word in tags:
        return cfg["score_tag"], set()
    hit = next((a for a in alts if a in name), None)
    if hit:
        return cfg["score_other_synonym_name"], {hit}
    return (cfg["score_synonym_tag"], set()) if any(a in tags for a in alts) else (0.0, set())


def score_item(per_word, name, tags, cfg):
    """per_word: for each word of the phrase, [(spelling, factor, synonyms)]."""
    total, matched, best = 0.0, set(), 0.0
    for options in per_word:
        best = 0.0
        for spelling, factor, alts in options:
            s, hit = word_score(spelling, alts, name, tags, cfg)
            if s * factor > best:
                best = s * factor
                if hit:
                    matched = matched | hit
        total += best
    if not total:
        return 0.0
    covered = total / len(per_word)
    # "angry boss": the last word names the thing, and `best` is now the last word's score
    if best >= cfg["strong_hit"] and len(per_word) <= cfg["short_phrase_words"]:
        covered = max(covered, cfg["short_phrase_floor"])
    value = covered - cfg["extra_name_penalty"] * len(name - matched)  # a tag-only hit on a one-word icon lands under the threshold on purpose: tags alone gave usb for "drive"
    if matched and name == matched and covered >= cfg["exact_name_min_cover"]:
        value += cfg["exact_name_bonus"]
    return value


def asset_path(idx, key, cfg, cache_dir):
    """A real file: the index's own `file` if it exists, else an .svg written from the library's real path data."""
    name, _, file = idx["items"][key]
    if file and (ROOT / file).exists():
        return ROOT / file
    folder = (Path(cache_dir) if cache_dir else ROOT / cfg["cache_dir"]) / idx["source"]
    out = folder / f"{key}.svg"
    if not out.exists():
        paths = read_json(ROOT / idx["data"])[key]["paths"]
        folder.mkdir(parents=True, exist_ok=True)
        out.write_text(SVG.format(body="".join(f'<path d="{d}"/>' for d in paths)), encoding="utf-8")
    return out


def best_in(idx, words, ctx, cfg, cache_dir):
    per_word = [[(s, f, [stem(x, cfg) for x in idx["synonyms"].get(w, [])]) for s, f in forms(w, idx, cfg)] for w in words]
    asked = set(words)
    best = None
    for key, (name, tags, _) in sorted(idx["items"].items()):
        if key.startswith("brand-") and not asked >= name - {"brand"}:
            continue  # a company logo only when the phrase names the company
        value = score_item(per_word, name, tags, cfg)
        if value <= 0:
            continue
        value += min(sum(1 for c in ctx if c in name or c in tags) * cfg["context_boost"], cfg["context_boost_max"])
        rank = (round(value, cfg["rank_decimals"]), -len(name), -len(key))  # tie: the simpler icon, then the first alphabetically (sorted walk, strict >)
        if best is None or rank > best[0]:
            best = (rank, key, value)
    if best is None:
        return None
    return {"id": f"{idx['source']}:{best[1]}", "path": str(asset_path(idx, best[1], cfg, cache_dir)), "score": round(min(best[2], 1.0), 2), "source": idx["source"]}


def match_asset(text, context=None, *, cfg=None, index=None, cache_dir=None):
    """The best real asset for `text`, or None. `context` (the sentence around it, a string or a list of words) only
    nudges between candidates that already match `text`; it can never make a match by itself.
    cfg / index / cache_dir are for tests."""
    cfg = cfg or edit_config.load()["asset_match"]
    words = tokens(text, cfg)[:cfg["max_words"]]
    if not words:
        return None
    ctx = [c for c in tokens(" ".join(context) if isinstance(context, (list, tuple)) else context, cfg) if c not in words]
    found = [c for c in (best_in(i, words, ctx, cfg, cache_dir) for i in indexes(index, cfg)) if c and c["score"] >= cfg["threshold"]]
    return max(found, key=lambda c: (c["score"], c["id"])) if found else None
