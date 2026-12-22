"""Part 2.1 and Part 20: which theme accent suits this video. The accent is the one with the biggest hue distance from the video's own colours:
the wall and furniture (the person is masked out) and the clothes. Colours with no hue (white tee, grey wall, black) do not count.
"""
import colorsys

import cv2
import numpy as np

from . import camera, themes
from .edit_config import load, pick_weighted, rng


def _kmeans(pixels, k, c):
    """[(share, hue degrees, saturation, value)] of the k main colours of an (n, 3) BGR array."""
    if len(pixels) < k:
        return []
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, c["kmeans_iterations"], c["kmeans_epsilon"])
    _, labels, centres = cv2.kmeans(pixels.astype(np.float32), k, None, criteria, c["kmeans_attempts"], cv2.KMEANS_PP_CENTERS)
    top, out = load()["contrast"]["max_channel"], []
    for i in range(k):
        b, g, r = (float(x) for x in centres[i] / top)
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        out.append((float((labels == i).mean()), h * c["hue_circle"], s, v))
    return sorted(out, reverse=True)


def torso(frame, face, cfg):
    """The clothes under the face: the same region the people check uses (0..1 face box in, pixels out)."""
    p, (h, w) = cfg["people"], frame.shape[:2]
    x0, y0, x1, y1 = face
    fw, fh = x1 - x0, y1 - y0
    top, bottom = round(min(h, (y0 + fh * p["torso_top"]) * h)), round(min(h, (y0 + fh * p["torso_bottom"]) * h))
    left, right = round(max(0, (x0 - p["torso_side"] * fw) * w)), round(min(w, (x1 + p["torso_side"] * fw) * w))
    channels = frame.shape[-1]
    return frame[top:bottom, left:right].reshape(-1, channels) if bottom > top and right > left else np.zeros((0, channels), np.uint8)


def scan(video, shots, face_shots, cfg=None, segmenter="auto"):
    """{colours: [{source, share, hue, saturation, value, has_hue}], frames}. shots = shots.json shots, face_shots = face_report["shots"]."""
    cfg = cfg or load()
    c, cam = cfg["accent"], cfg["camera"]
    segment = camera.load_segmenter(cam) if segmenter == "auto" else segmenter
    cap = cv2.VideoCapture(str(video))
    walls, clothes, seen = [], [], 0
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 1
        duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
        for t in np.linspace(0, duration, c["frames"] + 2)[1:-1]:
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
            ok, frame = cap.read()
            info = next((s for s, sh in zip(face_shots, shots.shots) if sh.start <= t < sh.end), face_shots[-1] if face_shots else {})
            if not ok:
                continue
            small = cv2.resize(frame, (c["work_width"], round(c["work_width"] * frame.shape[0] / frame.shape[1])))
            mask = camera.person_mask(small, info.get("face_box"), info.get("body_box"), cam, segment)
            walls.append(small[~mask])
            if info.get("face_box"):
                clothes.append(torso(small, info["face_box"], cfg))
            seen += 1
    finally:
        cap.release()
    out = []
    for source, pools, k in (("wall and furniture", walls, c["kmeans_k"]), ("clothes", clothes, c["clothes_k"])):
        usable = [p for p in pools if len(p)]
        if not usable:
            continue
        pixels = np.concatenate(usable)
        for share, hue, sat, val in _kmeans(pixels, k, c):
            out.append(dict(source=source, share=round(share, cfg["precision"]), hue=round(hue, 1), saturation=round(sat, cfg["precision"]), value=round(val, cfg["precision"]),
                            has_hue=sat >= c["min_saturation"] and val >= c["min_value"] and share >= c["min_share"]))
    return dict(colours=out, frames=seen)


def distances(seen, all_themes, cfg):
    """{theme: hue distance (degrees) of its accent from the nearest colour of the video that has a hue; half the circle when the video has none}."""
    c = cfg["accent"]
    hues = [x["hue"] for x in seen["colours"] if x["has_hue"]]
    far = c["hue_circle"] / 2
    return {n: min((themes.hue_distance(themes.hue_of(t["accent"]), h, c["hue_circle"]) for h in hues), default=far) for n, t in all_themes.items()}


def choose(seen, all_themes, podcast_likely, seed, cfg=None):
    """(theme name, ranking, note). The theme whose accent is furthest (in hue) from every colour of the video that has a hue; ties within tie_degrees are drawn with the seed."""
    cfg = cfg or load()
    c = cfg["accent"]
    wanted = cfg.get("theme_pool")                      # a direction names its themes
    pool = {n: t for n, t in all_themes.items() if n in wanted} if wanted else {}
    pool = pool or {n: t for n, t in all_themes.items() if podcast_likely and c["family_for_podcast"] in t["family"]} or all_themes
    hues = [x["hue"] for x in seen["colours"] if x["has_hue"]]
    far = c["hue_circle"] / 2   # nothing in the picture has a hue: every theme is equally good
    score = {n: min((themes.hue_distance(themes.hue_of(t["accent"]), h, c["hue_circle"]) for h in hues), default=far) for n, t in pool.items()}
    best = max(score.values())
    near = sorted(n for n, s in score.items() if s >= best - c["tie_degrees"])
    name = pick_weighted(rng(seed, "theme"), {n: cfg.get("theme_weights", {}).get(n, 1) for n in near})
    ranking = [dict(theme=n, accent=pool[n]["accent"], hue_distance=round(s, cfg["precision"])) for n, s in sorted(score.items(), key=lambda kv: -kv[1])]
    why = (f"{name}: its accent (hue {round(themes.hue_of(pool[name]['accent']))}°) is {round(score[name])}° away from the nearest colour of the video "
           f"({', '.join(f'{x['source']} {round(x['hue'])}°' for x in seen['colours'] if x['has_hue']) or 'the video has no colour with a hue'})"
           + ("; pool = the direction's themes" if wanted and pool is not all_themes else "; pool = podcast themes" if pool is not all_themes else ""))
    return name, ranking, why
