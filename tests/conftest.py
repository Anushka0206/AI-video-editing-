import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import rulebook, schema  # noqa: E402


@pytest.fixture
def rules():
    return schema.load_rules()


@pytest.fixture
def keywords():
    return schema.load_keywords()


def make_words(text, start=1.0, step=0.4, confidence=0.95):
    """'a b | c': words every `step` seconds; '|' is a 2-second pause."""
    words, t = [], start
    for w in text.split():
        if w == "|":
            t += 2
            continue
        words.append(dict(text=w, start=round(t, 3), end=round(t + step * .9, 3), confidence=confidence))
        t += step
    return schema.Timing.model_validate(dict(words=words))


def make_faces(box=(.35, .15, .65, .35), seconds=30, w=1080, h=1920):
    return schema.Faces(width=w, height=h, fps=30, duration=seconds,
                        frames=[schema.FaceFrame(t=i / 30, boxes=[box] if box else []) for i in range(seconds * 30)])


def make_shots(*starts, end=30.0):
    starts = starts or (0.0,)
    return schema.Shots(shots=[schema.Shot(start=a, end=b) for a, b in zip(starts, [*starts[1:], end])])


@pytest.fixture
def find(rules, keywords):
    def run(text, shots=None, **kw):
        return rulebook.find_candidates(make_words(text, **kw), shots or make_shots(), rules, keywords, 30.0)
    return run
