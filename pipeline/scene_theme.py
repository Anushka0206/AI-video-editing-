"""Colour theme of a scene video. The AI picks a name; the colours in the picture decide which themes are allowed. Nothing but numbers and names leaves the computer."""
import colorsys

import cv2
import numpy as np

from .schema import ROOT, read_json, write_json

KIT = ROOT / "scene_kit"
HISTORY = ROOT / "output" / "scene_themes.json"
DEFAULT = "acid"  # videos made before themes existed
NAMES = ["red", "orange", "yellow", "lime", "green", "teal", "cyan", "azure", "blue", "violet", "magenta", "pink"]
CLOSE = .3  # share of the colourful picture that may be near the accent


def themes():
    return {p.stem: read_json(p) for p in sorted((KIT / "themes").glob("*.json"))}


def hue(colour):
    """Degrees."""
    return colorsys.rgb_to_hsv(*(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] * 360


def look(faces, shots):
    """Colours of background and clothes, faces left out: hue histogram (36 bins, share of the picture) and brightness."""
    total, light, weight = np.zeros(36), 0.0, 0.0
    for s in shots.shots:
        img = cv2.imdecode(np.fromfile(s.key_frame, np.uint8), cv2.IMREAD_COLOR) if s.key_frame else None
        if img is None:
            continue
        img = cv2.resize(img, (90, 160), interpolation=cv2.INTER_AREA)
        keep = np.ones((160, 90), bool)
        near = min(faces.frames, key=lambda f: abs(f.t - (s.start + s.end) / 2), default=None)
        for x0, y0, x1, y1 in near.boxes if near else []:
            w, h = x1 - x0, y1 - y0  # with ears, hair and neck
            keep[max(0, int((y0 - .4 * h) * 160)):max(0, int((y1 + .35 * h) * 160)), max(0, int((x0 - .25 * w) * 90)):max(0, int((x1 + .25 * w) * 90))] = False
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[keep].astype(float)
        if not len(hsv):
            continue
        strength, length = hsv[:, 1] * hsv[:, 2] / 65025, s.end - s.start
        total += np.bincount((hsv[:, 0] // 5).astype(int), weights=strength, minlength=36)[:36] / len(hsv) * length
        light, weight = light + hsv[:, 2].mean() / 255 * length, weight + length
    return dict(hues=(total / max(weight, 1e-6)).round(4).tolist(), brightness=round(light / max(weight, 1e-6), 2))


def closeness(theme, seen):
    """Share of the colourful part of the picture within 30 degrees of the accent. Grey pictures clash with nothing."""
    hues = np.array(seen["hues"])
    if hues.sum() < .02:
        return 0.0
    centre = np.arange(36) * 10 + 5
    away = np.abs((centre - hue(theme["accent"]) + 180) % 360 - 180)
    return float(hues[away <= 30].sum() / hues.sum())


def recent():
    return read_json(HISTORY) if HISTORY.exists() else {}


def remember(video, name):
    """The last theme of each video, newest last."""
    seen = recent()
    seen.pop(video, None)
    write_json(HISTORY, dict(list({**seen, video: name}.items())[-30:]))


def for_ai(seen, video):
    """What the AI is told about the picture: colour names and theme names, no image."""
    hues, sets = np.array(seen["hues"]), themes()
    named = {NAMES[i]: round(float(hues[[(3 * i - 1) % 36, 3 * i, 3 * i + 1]].sum() / max(hues.sum(), 1e-6)), 2) for i in range(12)}
    return dict(themes=[dict(name=n, use_for=t["use_for"]) for n, t in sets.items()],
                video_colours=dict(brightness=seen["brightness"], shares={k: v for k, v in sorted(named.items(), key=lambda x: -x[1]) if v >= .08} if hues.sum() >= .02 else "mostly grey"),
                too_close=[n for n, t in sets.items() if closeness(t, seen) > CLOSE],
                recently_used=[n for v, n in recent().items() if v != video][-2:])


def choose(wanted, seen, video):
    """(theme name, note). The wanted theme unless it disappears against the picture."""
    sets = themes()
    if wanted in sets and closeness(sets[wanted], seen) <= CLOSE:
        return wanted, None
    used = [n for v, n in recent().items() if v != video][-2:]
    best = min(sets, key=lambda n: (closeness(sets[n], seen) > CLOSE, n in used, closeness(sets[n], seen), n))
    return best, None if wanted is None else f"theme {wanted} is unknown or too close to the colours in the video, so {best} is used"
