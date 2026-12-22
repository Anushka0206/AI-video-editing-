"""pipeline/asset_match.py + tools/build_icon_index.py: a phrase -> a real library asset from a saved index, or None.
Runtime is a local lookup: a test below fails if match_asset touches the network or starts a process."""
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import asset_match, edit_config
from pipeline.schema import ROOT, read_json

sys.path.insert(0, str(ROOT / "tools"))
import build_icon_index  # noqa: E402

CFG = edit_config.load()["asset_match"]
LIB = {
    "rocket": {"tags": ["space", "launch", "spaceship"], "paths": ["M1 1h2"]},
    "coin": {"tags": ["money", "earn"], "paths": ["M2 2h2"]},
    "car": {"tags": ["vehicle", "drive"], "paths": ["M3 3h2"]},
    "brand-apple": {"tags": ["phone"], "paths": ["M4 4h2"]},
    "chart-bar": {"tags": ["statistics"], "paths": ["M5 5h2"]},
}
SYN = {"cash": "coin money", "automobile": "car"}


def make_index(tmp_path, lib=None, syn=None):
    """The build step on a mock library, with a real file per icon so no network or real library is needed."""
    idx = build_icon_index.build_tabler(lib or LIB, SYN if syn is None else syn, CFG)
    for key, item in idx["items"].items():
        f = tmp_path / f"{key}.svg"
        f.write_text("<svg/>")
        item["file"] = str(f)
    return idx


def run(tmp_path, text, context=None, **kw):
    return asset_match.match_asset(text, context, index=make_index(tmp_path), **kw)


def test_good_match_by_name(tmp_path):
    hit = run(tmp_path, "the rocket")
    assert hit["id"] == "tabler:rocket" and hit["source"] == "tabler" and hit["score"] >= CFG["threshold"]
    assert Path(hit["path"]).exists()
    assert run(tmp_path, "rockets")["id"] == "tabler:rocket"  # plural is stemmed


def test_synonym_match_and_spelling_match(tmp_path):
    assert run(tmp_path, "cash")["id"] == "tabler:coin"          # synonym saved by the build step
    assert run(tmp_path, "automobile")["id"] == "tabler:car"
    assert run(tmp_path, "roket")["id"] == "tabler:rocket"       # a typo: spelling-close word


def test_no_match_returns_none(tmp_path):
    assert run(tmp_path, "elephant") is None
    assert run(tmp_path, "the and of") is None  # only stop words
    assert run(tmp_path, "") is None and run(tmp_path, None) is None


def test_below_threshold_returns_none_and_the_threshold_is_the_config_value(tmp_path):
    assert run(tmp_path, "drive") is None  # "drive" is only a tag of car: a tag alone is too weak
    assert run(tmp_path, "drive", cfg={**CFG, "extra_name_penalty": 0})["id"] == "tabler:car"
    assert run(tmp_path, "rocket", cfg={**CFG, "threshold": CFG["score_name"]})["id"] == "tabler:rocket"
    assert run(tmp_path, "rocket", cfg={**CFG, "threshold": CFG["score_name"] + 0.1}) is None


def test_context_only_nudges_it_never_creates_a_match(tmp_path):
    assert run(tmp_path, "elephant", "space launch money") is None
    lib = {"thing-x": {"tags": [], "paths": []}, "thing-y": {"tags": ["space"], "paths": []}}
    idx = make_index(tmp_path, lib, {})
    assert asset_match.match_asset("thing", "space", index=idx)["id"] == "tabler:thing-y"
    assert asset_match.match_asset("thing", "", index=idx)["id"] == "tabler:thing-x"  # tie -> alphabetical


def test_company_logo_only_when_named(tmp_path):
    assert run(tmp_path, "phone") is None
    assert run(tmp_path, "apple")["id"] == "tabler:brand-apple"


def test_a_second_library_is_just_another_index_and_a_missing_file_is_never_answered(tmp_path):
    f = tmp_path / "whale.json"
    f.write_text("{}")
    other = {"source": "lottie", "items": {"whale": {"n": ["whale"], "t": [], "file": str(f)}, "ghost": {"n": ["ghost"], "t": [], "file": str(tmp_path / "nope.json")}}}
    both = [make_index(tmp_path), other]
    assert asset_match.match_asset("whale", index=both) == {"id": "lottie:whale", "path": str(f), "score": 1.0, "source": "lottie"}
    assert asset_match.match_asset("rocket", index=both)["source"] == "tabler"
    with pytest.raises(Exception):
        asset_match.match_asset("ghost", index=both)  # an index entry without a file is a broken index, not an answer


def test_no_network_and_no_ai_during_match_asset(tmp_path, monkeypatch):
    idx = make_index(tmp_path)

    def blocked(*a, **k):
        raise AssertionError("match_asset touched the network or started a process")
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)
    before = set(sys.modules)
    assert asset_match.match_asset("rocket", index=idx)["id"] == "tabler:rocket"
    assert asset_match.match_asset("roket", index=idx) and asset_match.match_asset("elephant", index=idx) is None
    assert not {m for m in set(sys.modules) - before if m.split(".")[0] in {"anthropic", "openai", "requests", "httpx", "urllib3", "torch"}}


def test_the_saved_index_matches_the_library_it_was_built_from():
    saved = read_json(ROOT / CFG["index_dir"] / "tabler.json")
    lib = read_json(ROOT / "scene_kit" / "library" / "tabler.json")
    assert set(saved["items"]) == set(lib), "run python tools/build_icon_index.py"
    assert saved == build_icon_index.build_tabler(lib, read_json(ROOT / "scene_kit" / "library" / "synonyms.json"), CFG)


def test_real_index_answers_exist_and_nonsense_gets_nothing(tmp_path):
    for phrase in ["rocket", "brain", "phone call", "car", "invest"]:
        hit = asset_match.match_asset(phrase, "", cache_dir=tmp_path)
        assert hit and Path(hit["path"]).exists() and hit["score"] >= CFG["threshold"], phrase
    assert asset_match.match_asset("xyzzy plugh", "", cache_dir=tmp_path) is None


def test_same_input_same_answer(tmp_path):
    assert run(tmp_path, "space money", "x") == run(tmp_path, "space money", "x")
