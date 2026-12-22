"""Part 16: timeline.json = a sorted list of events, all times in frames. The renderer reads only this file, so a run can be re-rendered (or edited by hand) without any AI.
Group C writes caption_group events; later groups add zoom, cutout, scene, pop-in, transition and sfx_hook events to the same list."""
from .schema import read_json, write_json

ORDER = ("start_frame", "end_frame")


def build(events, fps, size, duration_s, source, seed, theme_name, theme, cfg, devanagari=False, source_size=None, camera=None):
    typo = cfg["captions"]["typography"]
    stack = ("Hindi", "Sans") if devanagari else ("Sans", "Hindi")   # the second family is used for glyphs the first does not have
    return dict(
        version=1, fps=fps, width=size[0], height=size[1], duration_frames=round(duration_s * fps), source=str(source), seed=seed, theme=theme_name, roles={r: theme[r] for r in cfg["theme"]["roles"]},
        font_stack=", ".join(f'"{n}"' for n in stack), pop_scale=cfg["captions"]["pop_scale"], pop_s=cfg["captions"]["pop_s"], duration=round(duration_s, cfg["precision"]),
        fonts=dict(latin=cfg["captions"]["fonts"]["latin"], devanagari=cfg["captions"]["fonts"]["devanagari"]), letter_spacing=typo["letter_spacing"], line_height=typo["line_height"], word_gap=typo["word_gap"],
        styles=cfg["graphics"]["transition"]["styles"], exit=cfg["motion"]["exit"], label_weight=typo["label_weight"],
        source_size=list(source_size or size), initial_scale=(camera or {}).get("initial_scale", 1.0), personality=(camera or {}).get("personality"), face_track=(camera or {}).get("face_track", []),
        events=sorted(events, key=lambda e: (e["start_frame"], e["end_frame"], e["id"])))


def save(path, timeline):
    write_json(path, timeline)


def load(path):
    return read_json(path)
