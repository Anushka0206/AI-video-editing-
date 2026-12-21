"""config/rules.yaml for --mode edit, and the seeded random every rule uses to pick from a range or from weighted choices."""
import functools
import random
from pathlib import Path

import yaml

from .schema import ROOT

PATH = ROOT / "config" / "rules.yaml"


@functools.lru_cache(maxsize=None)
def _read(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load(path=None):
    """The rules. Treat the result as read-only."""
    return _read(str(path or PATH))


def rng(seed, *salt):
    """Same seed and same salt = same numbers on every run; a different salt per decision keeps decisions independent."""
    return random.Random("|".join(str(s) for s in (seed, *salt)))


def pick_range(r, lo_hi):
    """A value inside [min, max]. Two integers give an integer, anything else a float."""
    lo, hi = lo_hi
    return r.randint(lo, hi) if isinstance(lo, int) and isinstance(hi, int) else r.uniform(lo, hi)


def pick_weighted(r, options):
    """{name: weight} -> a name. Sorted first, so the answer depends on the seed only, not on the order in the file."""
    names = sorted(options)
    return r.choices(names, weights=[options[n] for n in names])[0]
