"""PROJECT_MASTER section 6: the same video run three times gives three different professional edits, and ten videos do not share a visible pattern.
A direction (scene_kit/directions.json) is a style family: themes, motion personality, pacing, caption entry, containers, zoom intensity. It is chosen from the topic, the setting
(podcast, mic, two speakers), the video's own colours and the seed, and written into a copy of the rules (apply), so every other module reads it the way it reads any setting.
History: the last runs of this video (a new run must not look more than similarity_max like them) and the last videos in general (what they used gets a lower weight)."""
import copy
import hashlib
import re

from .edit_config import pick_weighted, rng
from .schema import ROOT, read_json, write_json


def load(cfg):
    return read_json(ROOT / cfg["variety"]["directions_file"])


def video_hash(path, cfg):
    """A short id of the video's content (first bytes and size): the same file under another name is the same video."""
    p = ROOT / path if not path.is_absolute() else path
    h = hashlib.sha1()
    with open(p, "rb") as f:
        h.update(f.read(cfg["variety"]["hash_bytes"]))
    h.update(str(p.stat().st_size).encode())
    return h.hexdigest()[:cfg["variety"]["hash_chars"]]


# ---------- history ----------
def runs_dir(cfg, root=None):
    return (root or ROOT) / cfg["variety"]["runs_dir"]


def load_video_history(vhash, cfg, root=None):
    path = runs_dir(cfg, root) / vhash / "history.json"
    return read_json(path) if path.exists() else []


def load_global(cfg, root=None):
    path = runs_dir(cfg, root) / "global_history.json"
    return read_json(path) if path.exists() else []


def similarity(a, b):
    """Jaccard overlap of two sets of look features (0 = nothing shared, 1 = the same look)."""
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def too_similar(features, history, cfg):
    """(highest similarity to a recent run of this video, whether that is above similarity_max)."""
    recent = history[-cfg["variety"]["history_runs"]:]
    top = max((similarity(features, h["features"]) for h in recent), default=0.0)
    return top, top > cfg["variety"]["similarity_max"]


def recent_use(glob, key, cfg):
    """{thing: how many of the last videos used it} for one kind of thing (container, icon, theme, direction)."""
    counts = {}
    for video in glob[-cfg["variety"]["global_videos"]:]:
        for thing in set(video.get(key, [])):
            counts[thing] = counts.get(thing, 0) + 1
    return counts


def weight(counts, name, cfg):
    v = cfg["variety"]
    return max(v["min_weight"], 1 - v["history_penalty"] * counts.get(name, 0))


def record(vhash, name, seed, features, used, cfg, root=None):
    """Writes this run to the video's history and to the global history (what it used)."""
    base = runs_dir(cfg, root)
    mine = load_video_history(vhash, cfg, root) + [dict(name=name, seed=seed, features=sorted(features))]
    (base / vhash).mkdir(parents=True, exist_ok=True)
    write_json(base / vhash / "history.json", mine[-cfg["variety"]["history_runs"] * 2:])
    glob = [g for g in load_global(cfg, root) if g["video"] != vhash] + [dict(video=vhash, **{k: sorted(set(v)) for k, v in used.items()})]
    write_json(base / "global_history.json", glob[-cfg["variety"]["global_videos"]:])


# ---------- choosing ----------
def words_of(*texts):
    return {w for t in texts for w in re.findall(r"[a-z]+", str(t).lower())}


def choose(directions, tags, report, colour, glob, seed, cfg, exclude=(), force=None):
    """(name, ranking). Score = base + topic words matched + the setting + how far its best theme is from the video's colours; times the recent-use weight; drawn with the seed.
    colour = {direction: best hue distance in degrees} (or {}); exclude = directions that other variants already use; force = a name given by the user."""
    v = cfg["variety"]
    if force:
        if force not in directions:
            raise SystemExit(f"unknown direction {force}; choose one of: {', '.join(sorted(directions))}")
        return force, [dict(direction=force, score=None, why="chosen by the user")]
    topic = words_of(tags.get("topic"), tags.get("niche"), tags.get("overall_mood"))
    used = recent_use(glob, "directions", cfg)
    half = cfg["accent"]["hue_circle"] / 2
    ranking = []
    for name, d in directions.items():
        hits = sorted(w for w in topic if any(w in s or s in w for s in d["suits_topics"]) and len(w) > 2)
        setting = report.get("podcast_likely") and "podcast" in d["settings"]
        dist = colour.get(name)
        score = v["base_score"] + v["topic_weight"] * min(len(hits), v["topic_cap"]) + (v["setting_weight"] if setting else 0) + (v["colour_weight"] * dist / half if dist is not None else 0)
        ranking.append(dict(direction=name, score=round(score, cfg["precision"]), weight=round(score * weight(used, name, cfg), cfg["precision"]),
                            why=(f"topic: {', '.join(hits)}; " if hits else "") + ("podcast setting; " if setting else "") + (f"theme {round(dist)}° from the video's colours" if dist is not None else "")))
    ranking.sort(key=lambda r: -r["weight"])
    pool = {r["direction"]: r["weight"] for r in ranking if r["direction"] not in exclude} or {r["direction"]: r["weight"] for r in ranking}
    return pick_weighted(rng(seed, "direction"), pool), ranking


def density(cfg):
    """Write the chosen graphics level over the graphics settings (in place; the caller passes a copy)."""
    g = cfg["graphics"]
    level = g["density_levels"][g["density"]]
    if "cutaway_max_share" in level:
        g["cutaway"]["max_share"] = level["cutaway_max_share"]
    for key in ("decor_count", "background_blobs", "blob_alpha"):
        if key in level:
            g["parts"][key] = level[key]
    if "bg_blobs" in level:
        cfg["framing"]["cutout"]["bg_blobs"] = level["bg_blobs"]
    if "popin_min_gap_s" in level:
        g["popin"]["min_gap_s"] = level["popin_min_gap_s"]
    return cfg


def apply(cfg, name, direction, glob):
    """A copy of the rules with the direction written in. Nothing else changes; every module keeps reading the settings it always read."""
    out = copy.deepcopy(cfg)
    v = cfg["variety"]
    out["pacing"]["direction_default"] = direction["pacing"]
    out["framing"]["intensity"] = v["zoom_intensity"][direction["zoom_intensity"]]
    out["framing"]["personality_weights"] = {direction["personality"]: 1}
    out["captions"]["animation"]["entry_weights"] = dict(direction["caption_entry_weights"])
    used = recent_use(glob, "containers", cfg)
    out["graphics"]["parts"]["container_weights"] = {c: w * weight(used, c, cfg) for c, w in direction["container_weights"].items()}
    out["graphics"]["popin"]["emoji_allowed"] = direction["emoji_allowed"]
    density(out)
    out["theme_pool"] = list(direction["themes"])
    themes_used = recent_use(glob, "themes", cfg)
    out["theme_weights"] = {t: weight(themes_used, t, cfg) for t in direction["themes"]}
    out["direction"] = name
    return out


def look_features(direction_name, theme, personality, entry):
    """The cheap description of a look, known before the heavy planning: used to see that a new run is not the old one again."""
    return {f"direction:{direction_name}", f"theme:{theme}", f"personality:{personality}", f"entry:{entry}"}


def used_things(events, theme, direction_name):
    """What a finished run used (for the history): containers, decor, icons, themes, directions."""
    scenes = [e for e in events if e["type"] == "scene"]
    return dict(containers=[e["container"] for e in scenes], decor=[d for e in scenes for d in e["decor"]],
                icons=[e["icon"]["id"] for e in events if e["type"] == "popin" and e.get("icon")], themes=[theme], directions=[direction_name])


def run_features(events, base):
    """The look features plus what the plan did (containers, scene kinds), for the history."""
    extra = {f"container:{e['container']}" for e in events if e["type"] == "scene"} | {f"scene:{e['kind']}" for e in events if e["type"] == "scene"}
    return set(base) | extra
