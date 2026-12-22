"""Parts 0 and 1: the tagger. The AI only UNDERSTANDS the talk (kinds, energy, emotion, key words, key point, beats); code decides the edit.

tag() returns a dict in the Part 1 shape plus `source` and `warnings`. It never raises for an AI problem:
- the AI answer is checked strictly (schema, word ranges, coverage, limits, headline_words, punch_candidates); one repair call at most;
- if it is still wrong, or there is no AI (--no-ai), the local rules tag the talk from punctuation, pauses, loudness, pitch and word lists.
"""
import json
import math
import re
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError

from .ai_director import call_api
from .edit_config import load
from .schema import ROOT

KIT = ROOT / "scene_kit"
Kind = Literal["statement", "question", "list_item", "comparison", "number_fact", "story", "instruction", "joke", "cta"]
Emotion = Literal["neutral", "curious", "warning", "negative", "positive", "exciting", "funny", "serious", "inspiring"]
VisualType = Literal["none", "ui_mockup", "list", "cards", "number", "comparison", "process", "icon", "photo", "quote"]
Role = Literal["keyword", "number", "negative", "positive", "brand", "name", "action", "question_word"]  # the AI never tags "punch": it ranks punch_candidates, code picks
ObjectKind = Literal["brand", "app", "tool", "place", "thing", "action", "feeling"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Span(Strict):
    start_word: StrictInt
    end_word: StrictInt


class Beat(Span):
    type: StrictStr


class WordTag(Strict):
    i: StrictInt
    role: Role


class Obj(Strict):
    i: StrictInt
    name: StrictStr
    kind: ObjectKind


class Sentence(Span):
    kind: Kind
    energy: StrictInt
    emotion: Emotion
    visualizable: StrictBool
    visual_idea: Optional[StrictStr] = None
    visual_type: VisualType
    headline_words: list[StrictInt] = []
    punch_candidates: list[StrictInt] = []
    words: list[WordTag] = []
    objects: list[Obj] = []


class Tags(Strict):
    topic: StrictStr
    niche: StrictStr
    overall_mood: StrictStr
    beats: list[Beat]
    key_point: Span
    sentences: list[Sentence]


def norm(text):
    """Lower case letters and digits only: "You're" and "youre" are the same word."""
    return re.sub(r"[\W_]+", "", text.lower())


def _runs(indices):
    """Continuous runs in a sorted list of word numbers: [3,4,5,9] -> [[3,4,5],[9]]."""
    runs = []
    for i in indices:
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


def headline_text(indices, words, cfg=None):
    """The headline is built from the transcript by code: the AI only says which words."""
    t = (cfg or load())["tagger"]
    return t["headline_gap"].join(" ".join(words[i].text for i in run).strip(t["headline_strip"]) for run in _runs(indices))


def punch_scores(s, energy, t):
    """Ranked candidates -> scores. rank 1 is best. Loudness is the word's dB above the clip's median, capped, so one shout cannot decide alone."""
    n, cap = len(s["punch_candidates"]), t["punch"]["loudness_cap_db"]
    rows = []
    for pos, i in enumerate(s["punch_candidates"]):
        rel = energy[i]["rel_db"]
        loud = 0 if rel is None else max(-cap, min(cap, rel)) / cap
        score = t["punch"]["rank_weight"] * (1 - pos / n) + t["punch"]["loudness_weight"] * loud
        rows.append(dict(i=i, rank=pos + 1, rel_db=rel, score=score))
    return rows


def finish(tags, words, energy, cfg):
    """From the checked AI answer to the output: headline text from headline_words, the punch word chosen by code (rank + loudness; the same input always gives the same word)."""
    t, p = cfg["tagger"], cfg["precision"]
    out = tags.model_dump()
    for s in out["sentences"]:
        s["headline"] = headline_text(s["headline_words"], words, cfg) if s["headline_words"] else None
        s["punch"], s["punch_scores"] = None, []
        if not s["punch_candidates"]:
            continue
        rows = punch_scores(s, energy, t)
        best = min(rows, key=lambda r: (-r["score"], r["rank"], r["i"]))
        s["punch"] = best["i"]
        s["punch_scores"] = [dict(r, score=round(r["score"], p), rel_db=None if r["rel_db"] is None else round(r["rel_db"], p)) for r in rows]
        tagged = {w["i"]: w for w in s["words"]}
        if best["i"] in tagged:
            tagged[best["i"]]["role"] = "punch"
        else:
            if len(tagged) >= t["max_tags_per_sentence"]:  # full: the weakest role (last in role_priority) makes room
                weakest = max(tagged.values(), key=lambda w: (t["role_priority"].index(w["role"]), w["i"]))
                del tagged[weakest["i"]]
            tagged[best["i"]] = dict(i=best["i"], role="punch")
        s["words"] = sorted(tagged.values(), key=lambda w: w["i"])
    return out


# ---------- strict check ----------
def check(raw, words, cfg=None):
    """(Tags or None, issues, notes). Issues make the answer unusable; notes are small things fixed on the way."""
    cfg = cfg or load()
    t, n = cfg["tagger"], len(words)
    try:
        tags = Tags.model_validate(raw)
    except ValidationError as e:
        return None, [f"{'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in e.errors()][:t["max_issues_sent"]], []
    issues, notes = [], []

    def cover(items, name):
        if not items:
            return issues.append(f"{name} is empty")
        expect = 0
        for k, item in enumerate(items):
            if item.start_word != expect:
                issues.append(f"{name}[{k}] starts at word {item.start_word}, it must start at {expect}")
            if item.end_word < item.start_word:
                issues.append(f"{name}[{k}] ends before it starts")
            expect = item.end_word + 1
        if expect != n:
            issues.append(f"{name} ends at word {expect - 1}, the last word is {n - 1}")

    cover(tags.beats, "beats")
    cover(tags.sentences, "sentences")
    for k, b in enumerate(tags.beats):
        if b.type not in t["beat_types"]:
            issues.append(f"beats[{k}].type {b.type!r} is not one of {t['beat_types']}")
    if tags.beats and tags.beats[0].type != "hook":
        issues.append("the first beat must be the hook")
    for field in ("topic", "niche", "overall_mood"):
        if not getattr(tags, field).strip():
            issues.append(f"{field} is empty")

    low, high = t["energy_range"]
    for k, s in enumerate(tags.sentences):
        at = f"sentences[{k}]"
        if not low <= s.energy <= high:
            issues.append(f"{at}.energy {s.energy} is outside {low}..{high}")
        tagged = [w.i for w in s.words]
        if len(s.words) > t["max_tags_per_sentence"]:
            issues.append(f"{at} has {len(s.words)} tagged words, at most {t['max_tags_per_sentence']}")
        if len(s.punch_candidates) > t["punch_candidates_max"]:
            issues.append(f"{at} has {len(s.punch_candidates)} punch_candidates, at most {t['punch_candidates_max']}")
        if len(set(s.punch_candidates)) != len(s.punch_candidates):
            issues.append(f"{at}.punch_candidates repeats a word")
        if len(set(tagged)) != len(tagged):
            issues.append(f"{at} tags the same word twice")
        for i in tagged + [o.i for o in s.objects] + s.punch_candidates + s.headline_words:
            if not s.start_word <= i <= s.end_word:
                issues.append(f"{at}: word {i} is outside the sentence ({s.start_word}..{s.end_word})")
        if len(s.objects) > t["max_objects_per_sentence"]:
            issues.append(f"{at} has more than {t['max_objects_per_sentence']} objects")
        if any(not o.name.strip() for o in s.objects):
            issues.append(f"{at} has an object without a name")
        if s.visualizable and (s.visual_type == "none" or not (s.visual_idea or "").strip()):
            issues.append(f"{at} is visualizable, so it needs a visual_type other than none and a visual_idea")
        if not s.visualizable and s.visual_type != "none":
            s.visual_type = "none"
            notes.append(f"{at}: visual_type set to none because it is not visualizable")
        hw = s.headline_words
        if len(set(hw)) != len(hw) or hw != sorted(hw):
            issues.append(f"{at}.headline_words must be unique and in the order of the talk")
        elif len(hw) > t["headline_max_words"] or len(_runs(hw)) > t["headline_max_runs"]:
            # a headline is a decoration: one that is too long or too scattered is dropped (the code then picks the words itself), it never costs the whole answer
            notes.append(f"{at}.headline_words had {len(hw)} words in {len(_runs(hw))} runs (at most {t['headline_max_words']} words, {t['headline_max_runs']} runs): dropped, the headline is chosen by code")
            s.headline_words = []
    inside = next((s for s in tags.sentences if s.start_word <= tags.key_point.start_word and tags.key_point.end_word <= s.end_word), None)
    if inside is None:
        issues.append("key_point must lie inside one sentence")
    elif (inside.start_word, inside.end_word) != (tags.key_point.start_word, tags.key_point.end_word):
        tags.key_point = Span(start_word=inside.start_word, end_word=inside.end_word)
        notes.append("key_point widened to its whole sentence")
    return (None if issues else tags), issues[:t["max_issues_sent"]], notes


# ---------- the request to the AI ----------
def summarise(input_report, face_report=None):
    """What the AI is told about the footage."""
    shots = (face_report or {}).get("shots", [])
    return dict(people=input_report["speakers"]["people"], shots=[dict(start=s["start"], end=s["end"], person=s.get("person")) for s in shots],
                existing_cuts=input_report["existing_cuts"], podcast_likely=input_report["podcast_likely"], loudness_range_lu=(input_report.get("loudness") or {}).get("lra"))


def request(words, energy, summary, cfg=None):
    cfg = cfg or load()
    d = cfg["tagger"]["prompt_decimals"]
    rows = [[i, w.text, round(w.start, d), round(w.end, d), None if e["rel_db"] is None else round(e["rel_db"], 1), None if e["pitch_change_st"] is None else round(e["pitch_change_st"], 1)]
            for i, (w, e) in enumerate(zip(words, energy))]
    return json.dumps(dict(words=rows, word_fields=["number", "text", "start second", "end second", "loudness vs median dB", "pitch change semitones"], footage=summary), ensure_ascii=False)


def _json(text):
    text = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    return json.loads(fenced.group(1) if fenced else text)


# ---------- the local tagger ----------
def keywords(language=None):
    """The word lists for the local tagger. Hindi / Hinglish uses both lists (Hinglish is mixed with English)."""
    t = load()["tagger"]
    names = [t["keyword_files"]["en"]] if language == "en" else [t["keyword_files"]["en"], t["keyword_files"]["hi"]]
    merged = {}
    for name in names:
        for key, values in yaml.safe_load((ROOT / name).read_text(encoding="utf-8")).items():
            if isinstance(values, list):
                merged.setdefault(key, set()).update(norm(v) if " " not in v else " ".join(norm(p) for p in v.split()) for v in values)
    return merged


def _sentences(words, t):
    spans, start = [], 0
    for i, w in enumerate(words):
        gap = words[i + 1].start - w.end if i + 1 < len(words) else math.inf
        long = i - start + 1 >= t["sentence_max_words"]
        if w.text.rstrip("\"')]").endswith(tuple(t["terminal_marks"])) or gap >= t["sentence_pause_s"] or long or i == len(words) - 1:
            spans.append((start, i))
            start = i + 1
    return spans


def _rises(span, words, energy, cfg):
    a, b = span
    pitches = [energy[i]["pitch_hz"] for i in range(a, b + 1) if energy[i]["pitch_hz"]]
    if len(pitches) < 2 or not energy[b]["pitch_hz"]:
        return False
    before = statistics.median(pitches[:-1])
    return cfg["energy"]["semitones_per_octave"] * math.log2(energy[b]["pitch_hz"] / before) >= cfg["energy"]["rising_st"]


def heuristic(words, energy, kw, cfg=None, summary=None):
    cfg = cfg or load()
    t = cfg["tagger"]
    n, low, high = len(words), *t["energy_range"]
    tokens = [norm(w.text) for w in words]
    spans = _sentences(words, t)
    sentences = []
    for a, b in spans:
        toks, text = tokens[a:b + 1], words[b].text
        phrase = " ".join(toks)
        rel = [energy[i]["rel_db"] for i in range(a, b + 1) if energy[i]["rel_db"] is not None]
        loud = sum(rel) / len(rel) if rel else 0.0
        level = min(high, max(low, low + sum(loud >= cut for cut in t["energy_loud_db"]) + (t["loud_exclaim_bonus"] if "!" in text else 0)))
        hit = lambda key: [i for i in range(a, b + 1) if tokens[i] in kw.get(key, ())]
        digits = [i for i in range(a, b + 1) if any(c.isdigit() for c in words[i].text) or tokens[i] in kw.get("number_words", ())]
        closing = a >= n * (1 - t["cta_tail_share"])  # "save" in the middle of a talk is not "save this video"
        if hit("cta") and closing:
            kind = "cta"
        elif "?" in text or (not text.endswith(tuple(t["terminal_marks"])) and _rises((a, b), words, energy, cfg)) or (toks[0] in kw.get("question_words", ()) and level > low):
            kind = "question"
        elif toks[0] in kw.get("list_markers", ()):
            kind = "list_item"
        elif hit("comparison"):
            kind = "comparison"
        elif digits:
            kind = "number_fact"
        elif toks[0] in kw.get("instruction", ()):
            kind = "instruction"
        elif any(m in phrase for m in kw.get("story_markers", ())):
            kind = "story"
        elif hit("joke"):
            kind = "joke"
        else:
            kind = "statement"
        if kind == "question":
            emotion = "curious"
        elif hit("warning"):
            emotion = "warning"
        elif hit("negative"):
            emotion = "negative"
        elif hit("positive"):
            emotion = "exciting" if level >= high - 1 else "positive"
        elif kind == "joke":
            emotion = "funny"
        else:
            emotion = "neutral" if level <= low else "serious"
        tagged = {}
        for role, found in (("number", digits), ("negative", hit("negative")), ("positive", hit("positive")), ("action", hit("cta") if kind == "cta" else [])):
            for i in found:
                tagged.setdefault(i, role)
        asked = next((i for i in range(a, b + 1) if tokens[i] in kw.get("question_words", ())), None)
        if kind == "question" and asked is not None:
            tagged.setdefault(asked, "question_word")
        for i in range(a + 1, b + 1):  # a capital letter inside a sentence: a name
            if words[i].text[:1].isupper() and len(tokens[i]) > 1 and tokens[i] not in kw.get("filler", ()) and norm(words[i].text) != "i":
                tagged.setdefault(i, "name")
        strong = [i for i in range(a, b + 1) if len(tokens[i]) >= t["min_tag_word_len"] and tokens[i] not in kw.get("filler", ()) and energy[i]["rel_db"] is not None]
        by_loudness = sorted(strong, key=lambda i: -energy[i]["rel_db"])
        candidates = by_loudness[:t["punch_candidates_max"]] if level >= high - 1 else []  # ranked: the loudest strong word first
        order = list(tagged.items())
        if not order and by_loudness:
            order.append((by_loudness[0], "keyword"))
        picked = sorted(dict(order[:t["max_tags_per_sentence"]]).items())
        visual = dict(number_fact=("number", f"the number {words[digits[0]].text}" if digits else ""), list_item=("list", "the list being counted")).get(kind)
        sentences.append(dict(start_word=a, end_word=b, kind=kind, energy=level, emotion=emotion, visualizable=bool(visual and visual[1]), visual_idea=visual[1] if visual and visual[1] else None,
                              visual_type=visual[0] if visual and visual[1] else "none", headline_words=[], punch_candidates=candidates, words=[dict(i=i, role=r) for i, r in picked],
                              objects=[dict(i=i, name=tokens[i], kind="thing") for i, r in picked if r == "name"], _loud=loud))
    # the key point: the loudest, most intense sentence in the middle of the talk
    lo, hi = (round(n * f) for f in t["key_point_middle"])
    middle = [s for s in sentences if lo <= s["start_word"] <= hi] or sentences
    best = max(middle, key=lambda s: (s["energy"], s["_loud"]))
    # headlines: the hook and the key point get a few words around their strongest word (as word numbers, like the AI's answer)
    def headline(s):
        centre = next((w["i"] for w in s["words"] if w["role"] == "number"), s["punch_candidates"][0] if s["punch_candidates"] else s["words"][0]["i"] if s["words"] else s["start_word"])
        a = max(s["start_word"], centre - t["headline_context"])
        b = min(s["end_word"], a + t["headline_max_words"] - 1)
        while a < centre and tokens[a] in kw.get("filler", ()):
            a += 1
        while b > centre and tokens[b] in kw.get("filler", ()):
            b -= 1
        return list(range(a, b + 1))
    # beats: the hook, the body in equal shares of sentences, and a closing call to action
    hook_at = max(words[spans[0][1]].end, t["hook_min_s"])
    hook_end = next((k for k, (a, b) in enumerate(spans) if words[b].end >= hook_at), len(spans) - 1)
    tail = len(sentences)
    while tail > hook_end + 1 and sentences[tail - 1]["kind"] == "cta":
        tail -= 1
    beats = [dict(type="hook", start_word=0, end_word=spans[hook_end][1])]
    body = list(range(hook_end + 1, tail))
    parts = min(len(t["beat_body"]), len(body))
    for p in range(parts):
        mine = body[p * len(body) // parts:(p + 1) * len(body) // parts]
        beats.append(dict(type=t["beat_body"][p], start_word=sentences[mine[0]]["start_word"], end_word=sentences[mine[-1]]["end_word"]))
    if tail < len(sentences):
        beats.append(dict(type="cta", start_word=sentences[tail]["start_word"], end_word=n - 1))
    for s in (sentences[0], best):
        s["headline_words"] = s["headline_words"] or headline(s)
    for s in sentences:
        s.pop("_loud")
    counts = Counter(tok for tok in tokens if len(tok) >= t["min_tag_word_len"] and tok not in kw.get("filler", ()))
    moods = Counter(s["emotion"] for s in sentences)
    return dict(topic=" ".join(w for w, _ in counts.most_common(t["topic_words"])) or "talk", niche="general", overall_mood=moods.most_common(1)[0][0], beats=beats,
                key_point=dict(start_word=best["start_word"], end_word=best["end_word"]), sentences=sentences)


# ---------- the whole stage ----------
def call_with_retries(call, user, ai_cfg, system, usage, t, sleep=time.sleep):
    """Network errors and HTTP 5xx are tried again `retries` times, waiting backoff_s, then double that, ...; a 4xx (bad key, no credit) cannot be fixed by waiting."""
    wait = t["backoff_s"]
    for attempt in range(1 + t["retries"]):
        try:
            return call(user, dict(ai_cfg, attempts=1), system=system, usage=usage)
        except (RuntimeError, OSError) as e:
            client_error = re.search(r"HTTP 4\d\d", str(e)) is not None
            if client_error or attempt == t["retries"]:
                raise
            sleep(wait)
            wait *= 2


def tag(words, energy, summary, ai_cfg=None, mock=None, call=call_api, language=None, cfg=None, sleep=time.sleep):
    """Tags for the talk. ai_cfg=None and mock=None: local rules only."""
    cfg = cfg or load()
    t = cfg["tagger"]
    warnings = []

    usage, answers = [], []

    def done(tags, source):
        return dict(**finish(tags, words, energy, cfg), source=source, warnings=warnings, usage=usage, ai_answers=answers)

    def local(source):
        raw = heuristic(words, energy, keywords(language), cfg, summary)
        tags, issues, _ = check(raw, words, cfg)
        if issues:  # a bug in the local rules, not in the AI: say so loudly
            raise RuntimeError("the local tagger made an invalid answer: " + "; ".join(issues[:t["issues_shown"]]))
        return done(tags, source)

    if mock:
        tags, issues, notes = check(_json(Path(mock).read_text(encoding="utf-8-sig")), words, cfg)
        if issues:
            warnings.append("the mock answer is not valid, local rules were used: " + "; ".join(issues[:t["issues_shown"]]))
            return local("local rules (mock was invalid)")
        warnings += notes
        return done(tags, "mock")
    if ai_cfg is None:
        return local("local rules (no AI)")
    guide, user = (KIT / "tagger_guide.md").read_text(encoding="utf-8"), request(words, energy, summary, cfg)
    previous, issues = None, []
    # a stable tagger: low temperature, and ask the provider to report tokens and cost
    ai_cfg = dict(ai_cfg, temperature=t["temperature"], extra_body={**ai_cfg.get("extra_body", {}), "usage": {"include": True}})
    for attempt in range(1 + t["repair_calls"]):
        extra = "" if previous is None else ("\n\nYour previous answer:\n" + previous + "\n\nCorrect these problems and return the complete JSON again:\n- " + "\n- ".join(issues))
        try:
            used = {}
            text = call_with_retries(call, user + extra, ai_cfg, guide, used, t, sleep)
            usage.append(used)
            answers.append(text)
        except (RuntimeError, OSError, KeyError, IndexError) as e:
            warnings.append(f"the AI could not be used ({e}), local rules were used")
            return local("local rules (AI unavailable)")
        try:
            raw = _json(text)
        except ValueError as e:
            previous, issues = text[:t["echo_chars"]], [f"the answer was not valid JSON ({e})"]
            continue
        tags, issues, notes = check(raw, words, cfg)
        if not issues:
            warnings += notes
            return done(tags, "ai" if attempt == 0 else "ai (after one repair)")
        previous = json.dumps(raw, ensure_ascii=False)
    warnings.append("the AI answer was still not valid after the repair call, local rules were used: " + "; ".join(issues[:t["issues_shown"]]))
    return local("local rules (AI answer invalid)")
