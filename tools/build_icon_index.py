"""Build the saved icon index, once and offline: python tools/build_icon_index.py
Reads the Tabler icons already in the project (scene_kit/library/tabler.json: name + tags) and the generic everyday-word
synonyms (scene_kit/library/synonyms.json), and writes scene_kit/index/tabler.json for pipeline/asset_match.py.
No AI and no network. If an embedding or AI expansion is added later it belongs here (run once, its output saved into the
index file), never in pipeline/asset_match.py. Another library gets its own build function and its own file in the same shape."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import edit_config  # noqa: E402
from pipeline.asset_match import stem, tokens  # noqa: E402
from pipeline.schema import read_json, write_json  # noqa: E402


def build_tabler(library, synonyms, cfg):
    """library: {name: {"tags": [...], "paths": [...]}}; synonyms: {word: "space separated words"} -> the index dict."""
    items = {name: {"n": sorted(set(tokens(name, cfg))), "t": sorted({t for tag in p.get("tags") or [] for t in tokens(tag, cfg)})} for name, p in sorted(library.items())}
    syn = {stem(k, cfg): [stem(x, cfg) for x in v.split()] for k, v in sorted(synonyms.items())}
    return {"source": "tabler", "data": "scene_kit/library/tabler.json", "synonyms": syn, "items": items}


def main():
    cfg = edit_config.load()["asset_match"]
    out = ROOT / cfg["index_dir"] / "tabler.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    idx = build_tabler(read_json(ROOT / "scene_kit" / "library" / "tabler.json"), read_json(ROOT / "scene_kit" / "library" / "synonyms.json"), cfg)
    write_json(out, idx)
    print(f"wrote {out.relative_to(ROOT)}: {len(idx['items'])} icons, {len(idx['synonyms'])} synonym entries")


if __name__ == "__main__":
    main()
