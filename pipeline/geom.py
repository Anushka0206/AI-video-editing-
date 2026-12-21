"""Shared geometry: source frame -> camera window -> output frame. Plan, compose and QC all use this, so they always agree."""
from bisect import bisect_left, bisect_right

import numpy as np

from .schema import ROOT, read_json

TRANSITIONS = read_json(ROOT / "templates" / "transitions" / "transitions.json")


def zone(rules, name):
    """Zone as an output-pixel box, inside the side margins."""
    w, h = rules["frame"]["width"], rules["frame"]["height"]
    top, bottom = rules["zones"][name]
    return [round(w * rules["side_margin"]), round(h * top), round(w * (1 - rules["side_margin"])), round(h * bottom)]


def intersects(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def segment_at(segments, t):
    for s in segments:
        if t < s.end - 1e-6:
            return s
    return segments[-1]


def transition_state(seg, t, duration):
    """(config, strength) of the transition at time t; strength goes 1 -> 0 over its duration."""
    if not seg.transition or t - seg.start >= duration:
        return None, 0.0
    return TRANSITIONS[seg.transition], (1 - max(0.0, t - seg.start) / duration) ** 3


def window(seg, t, sw, sh, rules):
    """Visible part of the source, in source pixels: x, y, width, height."""
    W, H = rules["frame"]["width"], rules["frame"]["height"]
    cfg, strength = transition_state(seg, t, rules["graphics"]["transition"]["duration"])
    cam=rules["camera"]
    ease=lambda u: u*u*(3-2*u)
    elapsed=max(0.,t-seg.start)
    zoom=1+(seg.zoom-1)*ease(min(1.,elapsed/cam["ease_s"]))+seg.push*min(1.,elapsed/max(.001,seg.end-seg.start))
    for at,amount in seg.punches:
        u=(t-at)/cam["punch_s"]
        if 0<=u<1: zoom*=1+amount*ease(1-abs(2*u-1))
    zoom*=1+(cfg["zoom"]*strength if cfg else 0)
    scale = max(W / sw, H / sh) * zoom
    w, h = W / scale, H / scale
    return min(max(seg.cx * sw - w / 2, 0), sw - w), min(max(seg.cy * sh - h / 2, 0), sh - h), w, h


def to_output(box, seg, t, sw, sh, rules):
    x, y, w, h = window(seg, t, sw, sh, rules)
    kx, ky = rules["frame"]["width"] / w, rules["frame"]["height"] / h
    return [(box[0] * sw - x) * kx, (box[1] * sh - y) * ky, (box[2] * sw - x) * kx, (box[3] * sh - y) * ky]


def pad_face(b, rules, layer="front"):
    """MediaPipe boxes run from brow to chin, so the top gets more padding to cover the hair.
    Back graphics may go behind the hair: they get the same small padding on every side."""
    f, w, h = rules["face"], b[2] - b[0], b[3] - b[1]
    if layer == "back":
        p = rules["back_layer"]["face_pad"]
        return [b[0] - p * w, b[1] - p * h, b[2] + p * w, b[3] + p * h]
    return [b[0] - f["pad_sides"] * w, b[1] - f["pad_top"] * h, b[2] + f["pad_sides"] * w, b[3] + f["pad_bottom"] * h]


def faces_by_frame(faces, segments, t0, t1, rules, layer="front"):
    """Padded face boxes in output pixels, one list per analysed frame in [t0, t1]."""
    times = [f.t for f in faces.frames]
    out = []
    for f in faces.frames[max(0, bisect_left(times, t0) - 1):bisect_right(times, t1) + 1]:
        seg = segment_at(segments, f.t)
        out.append([pad_face(to_output(b, seg, f.t, faces.width, faces.height, rules), rules, layer) for b in f.boxes])
    return out


def faces_between(faces, segments, t0, t1, rules, layer="front"):
    """The same boxes in one flat list."""
    return [b for boxes in faces_by_frame(faces, segments, t0, t1, rules, layer) for b in boxes]


def title_bands(box, lines, px):
    """Top and bottom of the capital letters of each title line. The lines are centred in the box, one font size apart."""
    top = (box[1] + box[3] - len(lines) * px) / 2
    return [(top + (i + 0.15) * px, top + (i + 0.85) * px) for i in range(len(lines))]


def hidden_share(x0, y0, x1, y1, frames):
    """Largest share of a text line that heads cover in any frame. A head with its hair is close to an ellipse in the front-padded face box."""
    xs, ys = np.meshgrid(np.linspace(x0, x1, 80), np.linspace(y0, y1, 8))
    worst = 0.0
    for heads in frames:
        covered = np.zeros(xs.shape, bool)
        for a, b, c, d in heads:
            covered |= ((2 * xs - a - c) / (c - a)) ** 2 + ((2 * ys - b - d) / (d - b)) ** 2 < 1
        worst = max(worst, float(covered.mean()))
    return worst
