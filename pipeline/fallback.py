"""Part 25: an edit without a transcript. Phrases come from the loudness of the voice (the same measure as Part 21), the planner gets one placeholder
word per phrase, and no caption, pop-in or word colour is made. A .srt or plain text can be put on the sound afterwards (approximate alignment)."""
import re

import numpy as np

from . import audio_energy
from .schema import Word

STAMP = r"(?P<{0}h>\d+):(?P<{0}m>\d+):(?P<{0}s>\d+)[,.](?P<{0}f>\d+)"
TIME = re.compile(STAMP.format("a") + r"\s*-->\s*" + STAMP.format("b"))


def spans_from_db(db, step, cfg):
    """db: loudness per hop (dB), step: seconds per hop. -> [(start, end, mean_db)] phrases."""
    f = cfg["fallback"]
    if not len(db):
        return []
    gate = max(float(np.percentile(db, f["floor_percentile"])) + f["above_floor_db"], cfg["energy"]["gate_db"])
    loud = db >= gate
    runs, first = [], None   # [first hop, hop after the last] of every loud stretch
    for i, on in enumerate(list(loud) + [False]):
        if on and first is None:
            first = i
        elif not on and first is not None:
            runs.append([first, i])
            first = None
    merged = []
    for first, end in runs:
        if merged and (first - merged[-1][1]) * step < f["pause_s"]:
            merged[-1][1] = end
        else:
            merged.append([first, end])
    return [(a * step, b * step, float(np.mean(db[a:b]))) for a, b in merged if (b - a) * step >= f["min_phrase_s"]]


def speech_spans(video, cfg, max_seconds=None):
    c = cfg["energy"]
    frames, hop = audio_energy._frames(audio_energy._signal(video, c, max_seconds), c)
    if not len(frames):
        return []
    db = c["db_per_decade"] * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) + c["eps"])
    return spans_from_db(db, hop / c["sample_rate"], cfg)


def placeholders(spans, cfg):
    """(words, energy): one empty word per phrase, so the camera planner can address phrases like sentences."""
    words = [Word(text="", start=round(a, cfg["precision"]), end=round(b, cfg["precision"])) for a, b, _ in spans]
    median = float(np.median([d for _, _, d in spans])) if spans else 0.0
    energy = [dict(rms_db=round(d, cfg["precision"]), rel_db=round(d - median, cfg["precision"]), pitch_hz=None, pitch_change_st=None) for _, _, d in spans]
    return words, energy


def tags(energy, cfg):
    """Tags in the shape the planners read: every phrase is a sentence, the first is the hook, the loudest the key point. Nothing to headline or show."""
    f, n = cfg["fallback"], len(energy)
    sentences = [dict(start_word=i, end_word=i, kind="statement", energy=1 + sum(e["rel_db"] >= t for t in f["level_db"]), emotion="neutral", visualizable=False, visual_idea=None,
                      visual_type="none", words=[], objects=[], headline_words=[], punch_candidates=[], punch=None, headline=None) for i, e in enumerate(energy)]
    best = max(range(n), key=lambda i: energy[i]["rel_db"]) if n else 0
    beats = [dict(type="hook", start_word=0, end_word=0)] + ([dict(type=f["body_beat"], start_word=1, end_word=n - 1)] if n > 1 else [])
    return dict(topic="", niche="general", overall_mood="neutral", beats=beats, key_point=dict(start_word=best, end_word=best), sentences=sentences,
                source="sound only (no transcript)", warnings=[f["warning"]], usage=[], ai_answers=[])


# ---------- text on the sound ----------
def _secs(hit, k, cfg):
    u = cfg["fallback"]["srt_units"]
    frac = hit[k + "f"]
    return int(hit[k + "h"]) * u["hour_s"] + int(hit[k + "m"]) * u["minute_s"] + int(hit[k + "s"]) + int(frac) / u["fraction_base"] ** len(frac)


def parse_text(text, cfg):
    """An .srt or plain text -> [(start or None, end or None, text)]."""
    cues, block = [], []
    for raw in text.replace("\r", "").split("\n\n"):
        lines = [l for l in raw.strip().split("\n") if l.strip()]
        hit = next((TIME.search(l) for l in lines if TIME.search(l)), None)
        if hit:
            body = " ".join(l.strip() for l in lines if not TIME.search(l) and not l.strip().isdigit())
            cues.append((_secs(hit, "a", cfg), _secs(hit, "b", cfg), body))
        elif lines:
            block.append(" ".join(l.strip() for l in lines))
    return cues or [(None, None, " ".join(block))]


def _spread(texts, spans, cfg):
    """Words over the sound in `spans`: time runs only while the voice does, and each word takes a share by its length."""
    if not texts:
        return []
    total = sum(b - a for a, b in spans)
    weight = [len(t) for t in texts]
    out, run = [], 0.0
    for t, w in zip(texts, weight):
        out.append((run, run + w))
        run += w
    def at(x):
        left = x / run * total
        for a, b in spans:
            if left <= b - a:
                return a + left
            left -= b - a
        return spans[-1][1]
    return [(at(a), at(b)) for a, b in out]


def align(text, spans, duration, cfg):
    """Words with times from an .srt (cue times kept, words placed on the voice inside each cue) or plain text (spread over all speech)."""
    f = cfg["fallback"]
    cues = parse_text(text, cfg)
    voice = [(a, b) for a, b, _ in spans] or [(0.0, duration)]
    words = []
    for start, end, body in cues:
        texts = body.split()
        if start is None:
            part = voice
        else:
            part = [(max(a, start), min(b, end)) for a, b in voice if b > start and a < end] or [(start, end)]
        for t, (a, b) in zip(texts, _spread(texts, part, cfg)):
            words.append(Word(text=t, start=round(a, cfg["precision"]), end=round(max(b, a + f["min_word_s"]), cfg["precision"])))
    last = 0.0
    for w in words:  # words never overlap and never leave the video
        w.start = max(w.start, last)
        w.end = min(max(w.end, w.start + f["min_word_s"]), duration)
        last = w.end
    return [w for w in words if w.start < duration]
