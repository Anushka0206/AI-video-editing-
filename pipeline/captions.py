"""Parts 2.3, 3, 4 and 20: caption groups. Words -> groups (<= 5 words, <= 2 lines) -> colours by role -> sizes -> a place that avoids the face,
the microphone and the zones -> a contrast check against the pixels behind each group -> `caption_group` events for timeline.json.

Nothing here is a number of its own: sizes, weights, margins and thresholds are in config/rules.yaml (captions, contrast); colours are theme roles.
The contrast fix is a MODEL of what shadow, stroke and box do to the pixels behind the glyphs (contrast.shadow_darkening, stroke_darkening); the rendered frames
are the real check and are saved in the golden folder.
"""
import math
import re
from functools import lru_cache

import cv2
import numpy as np
from PIL import ImageFont

from . import themes
from .edit_config import load, pick_range, pick_weighted, rng
from .schema import ROOT

DEVANAGARI = re.compile(r"([\u0900-\u097F\u200C\u200D\uA8E0-\uA8FF]+)")


def is_devanagari(words):
    return any(DEVANAGARI.search(w.text) for w in words)


# ---------- measuring text with the real font files ----------
@lru_cache(None)
def _latin(weight, px):
    cfg = load()["captions"]["fonts"]
    f = ImageFont.truetype(str(ROOT / "assets" / "fonts" / cfg["latin"]), px)
    f.set_variation_by_axes([weight])
    return f


@lru_cache(None)
def _devanagari(weight, px):
    cfg = load()["captions"]["fonts"]
    names = cfg["devanagari_weights"]
    near = min(names, key=lambda w: abs(w - weight))
    return ImageFont.truetype(str(ROOT / "assets" / "fonts" / f"{cfg['devanagari']}-{names[near]}.ttf"), px)


def text_em(text, weight, cfg=None):
    """Width of the text in em (at size 1), letter spacing included."""
    cfg = cfg or load()
    t = cfg["captions"]["typography"]
    total = 0.0
    for k, part in enumerate(DEVANAGARI.split(text)):
        if part:
            font = (_devanagari if k % 2 else _latin)(weight, t["measure_px"])
            total += font.getlength(part) / t["measure_px"]
    return total + t["letter_spacing"] * len(text)


# ---------- groups ----------
def build_groups(words, cfg=None):
    """Lists of word numbers. A group ends at a pause, at punctuation or after max_words."""
    c = (cfg or load())["captions"]
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = nxt.start - w.end if nxt else math.inf
        if nxt is None or gap > c["pause_break_s"] or w.text.rstrip("\"')]").endswith(tuple(c["break_marks"])) or len(cur) >= c["max_words"]:
            groups.append(cur)
            cur = []
    return groups


def split_group(idx, words):
    """Two groups, cut at the longest pause inside (or in the middle when the words are evenly spaced)."""
    gaps = [(words[b].start - words[a].end, k) for k, (a, b) in enumerate(zip(idx, idx[1:]), 1)]
    cut = max(gaps, key=lambda g: (g[0], -abs(g[1] - len(idx) / 2)))[1]
    return idx[:cut], idx[cut:]


# ---------- roles -> colours, sizes ----------
def roles_of(tags):
    """{word number: role} from tags.json; the punch word comes from the code's own pick."""
    return {w["i"]: w["role"] for s in tags["sentences"] for w in s["words"]}


def word_style(idx, words, roles, picks, cfg):
    """One dict per word of the group: role, colour role, box role, px, weight. At most max_coloured_words keep a colour (punch > number > keyword > ...)."""
    c = cfg["captions"]
    typo = c["typography"]
    wr = c["word_roles"]
    base_colour = "text_on_video"
    coloured = [i for i in idx if roles.get(i) in wr and wr[roles[i]]["colour"] != base_colour]
    order = c["colour_priority"]
    coloured.sort(key=lambda i: (order.index(roles[i]) if roles[i] in order else len(order), i))
    keep = set(coloured[:c["max_coloured_words"]])
    out = []
    for i in idx:
        role = roles.get(i)
        spec = wr.get(role) if role in wr else None
        plain = spec is None or (i in coloured and i not in keep)  # brand and name words stay in the text colour but are bold
        entry = dict(i=i, text=words[i].text, role=role if spec else None, colour=base_colour, box=None, size="normal", weight=typo["caption_weight"])
        if spec and not plain:
            entry.update(colour=spec["colour"], box=spec.get("box"), size=spec["size"], weight=typo["emphasis_weight"] if spec["weight"] == "emphasis" else typo["caption_weight"])
        out.append(entry)
    if any(e["colour"] == "accent" for e in out) and any(e["colour"] == "accent_2" for e in out):  # never two accents in one caption
        for e in out:
            if e["colour"] == "accent_2":
                e["colour"] = "accent"
    for e in out:
        e["px"] = picks["caption_px"] * (picks["emphasis_scale"] if e["size"] == "emphasis" else 1)
    return out


# ---------- layout: lines and fit ----------
def _widths(styled, cfg):
    gap = cfg["captions"]["typography"]["word_gap"]
    return [text_em(e["text"], e["weight"], cfg) * e["px"] for e in styled], gap


def layout(styled, max_width, cfg):
    """(lines as lists of positions, shrink factor) or None when it cannot fit above min_shrink. No single word alone on line 2."""
    c = cfg["captions"]
    w, gap = _widths(styled, cfg)
    base = styled[0]["px"] if styled else 0
    spacing = gap * max((e["px"] for e in styled), default=0)

    def row(a, b):
        return sum(w[a:b]) + spacing * max(0, b - a - 1)

    n = len(styled)
    options = [([list(range(n))], row(0, n))]
    if c["max_lines"] > 1:
        options += [([list(range(k)), list(range(k, n))], max(row(0, k), row(k, n))) for k in range(1, n) if n - k >= 2]
    if options[0][1] <= max_width:  # one line is preferred when it fits at full size
        return options[0][0], 1.0
    fitting = [o for o in options[1:] if o[1] <= max_width]
    if fitting:  # two lines: the most even split
        return min(fitting, key=lambda o: o[1])[0], 1.0
    lines, widest = min(options[1:] or options, key=lambda o: o[1])
    factor = max_width / widest
    return (lines, factor) if factor >= c["typography"]["min_shrink"] else None


def fit_groups(idx, words, roles, picks, max_width, cfg):
    """Styled, laid-out groups. A group that cannot fit is cut in two at its longest pause."""
    styled = word_style(idx, words, roles, picks, cfg)
    result = layout(styled, max_width, cfg)
    if result is None and len(idx) > 1:
        a, b = split_group(idx, words)
        return fit_groups(a, words, roles, picks, max_width, cfg) + fit_groups(b, words, roles, picks, max_width, cfg)
    lines, factor = result or ([list(range(len(styled)))], cfg["captions"]["typography"]["min_shrink"])
    for e in styled:
        e["px"] = round(e["px"] * factor, cfg["precision"])
    return [dict(idx=idx, words=styled, lines=lines, factor=factor)]


def block_size(g, cfg):
    t = cfg["captions"]["typography"]
    w, gap = _widths(g["words"], cfg)
    spacing = gap * max(e["px"] for e in g["words"])
    widest = max(sum(w[k] for k in line) + spacing * (len(line) - 1) for line in g["lines"])
    tall = sum(max(g["words"][k]["px"] for k in line) * t["line_height"] for line in g["lines"])
    return widest, tall


# ---------- placement ----------
def cover_map(src_w, src_h, W, H):
    """Source pixels -> frame pixels when the source is scaled to cover the frame and centred: (scale, offset_x, offset_y)."""
    s = max(W / src_w, H / src_h)
    return s, (src_w * s - W) / 2, (src_h * s - H) / 2


def to_frame(box, src, W, H, M=None):
    """A 0..1 box of the source -> pixels of the frame. M = the camera warp (2x3) at that moment; without it the plain cover scaling."""
    if M is None:
        s, ox, oy = cover_map(src[0], src[1], W, H)
        M = [[s, 0, -ox], [0, s, -oy]]
    (a, _, tx), (_, d, ty) = M
    x0, y0, x1, y1 = box
    return [x0 * src[0] * a + tx, y0 * src[1] * d + ty, x1 * src[0] * a + tx, y1 * src[1] * d + ty]


def sample_cameras(camera, t0, t1, fps, count):
    """The camera warps at `count` moments between t0 and t1 (seconds); [None] = no camera (the plain cover scaling)."""
    if camera is None:
        return [None]
    return [camera(round(t * fps)) for t in np.linspace(t0, t1, count)]


def _hit(a, b):
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a, b
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def keep_clear(t0, t1, shots, zones, src, W, H, margin, cams=(None,)):
    """Boxes in frame pixels a caption must not cover between t0 and t1: faces, microphones and other objects at the face, manual and found zones."""
    out = []
    for s in shots:
        if s["start"] < t1 and s["end"] > t0:
            if s.get("face_box"):
                out.append(("face", s["face_box"]))
            out += [(o["label"], o["box"]) for o in s["near_face"] if not o["uncertain"]]
    out += [(z["source"].split(":")[0] if z["source"].startswith("manual") else "zone", z["box"]) for z in zones if z["start"] < t1 and z["end"] > t0]
    pad = margin * H
    return [(name, [a - pad if k < 2 else a + pad for k, a in enumerate(to_frame(box, src, W, H, M))]) for name, box in out for M in cams]


def place(width, height, t0, t1, shots, zones, src, cfg, cams=(None,)):
    """(centre_y px, position name, notes). Default lower third; the upper area when the face is low; the nearest free height when something is in the way."""
    p = cfg["captions"]["place"]
    W, H = cfg["_frame"]
    lo, hi = p["safe_top"] * H + height / 2, (1 - p["safe_bottom"]) * H - height / 2
    clear = keep_clear(t0, t1, shots, zones, src, W, H, p["avoid_margin"], cams)
    pad = p["block_pad"] * H
    x0 = (W - width) / 2

    def free(y):
        r = [x0 - pad, y - height / 2 - pad, x0 + width + pad, y + height / 2 + pad]
        return not any(_hit(r, b) for _, b in clear)

    low = any(s.get("face_box") and s["face_box"][1] > p["face_low_top"] for s in shots if s["start"] < t1 and s["end"] > t0)
    wanted = [("upper", p["upper_y"] * H), ("lower third", p["default_y"] * H)] if low else [("lower third", p["default_y"] * H), ("upper", p["upper_y"] * H)]
    for name, y in wanted:
        y = min(hi, max(lo, y))
        if free(y):
            return y, name, []
    step = p["scan_step"] * H
    ys = sorted({lo + k * step for k in range(int((hi - lo) / step) + 1)} | {hi}, key=lambda y: abs(y - wanted[0][1]))
    for y in ys:
        if free(y):
            return y, "moved to a free place", []
    y = min(hi, max(lo, wanted[0][1]))
    return y, wanted[0][0], ["no free place in the safe area: kept at the default and the contrast fix is applied"]


# ---------- contrast ----------
class SourceFrames:
    """Reads frames of the source by time. Tests give a fake with the same .frame(t)."""
    def __init__(self, video):
        self.cap = cv2.VideoCapture(str(video))
        self.fps = self.cap.get(cv2.CAP_PROP_FPS)

    def frame(self, t):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * self.fps))
        ok, img = self.cap.read()
        return img if ok else None

    def close(self):
        self.cap.release()


@lru_cache(None)
def _lin_lut(knee, div, off, scale, gamma, top):
    v = np.arange(top + 1) / top
    return np.where(v <= knee, v / div, ((v + off) / scale) ** gamma)


def background_stats(frames, rect, src, t0, t1, cfg, camera=None, fps=None):
    """(mean, std) of the relative luminance of the pixels in rect (frame pixels) over the time the group is on screen. None when no frame could be read."""
    W, H = cfg["_frame"]
    s, ox, oy = cover_map(src[0], src[1], W, H)
    rx0, ry0, rx1, ry1 = rect
    luma = cfg["contrast"]["luma"]
    lut = _lin_lut(luma["srgb_knee"], luma["srgb_div"], luma["srgb_off"], luma["srgb_scale"], luma["srgb_gamma"], cfg["contrast"]["max_channel"])
    values = []
    for t in np.linspace(t0, t1, cfg["contrast"]["samples"]):
        if camera is None:
            a, tx, d, ty = s, -ox, s, -oy
        else:   # the caption is over another part of the source when the camera has zoomed
            (a, _, tx), (_, d, ty) = camera(round(t * fps))
        x0, y0, x1, y1 = (max(0, round(v)) for v in ((rx0 - tx) / a, (ry0 - ty) / d, (rx1 - tx) / a, (ry1 - ty) / d))
        img = frames.frame(t)
        if img is None or x1 <= x0 or y1 <= y0:
            continue
        crop = img[y0:y1, x0:x1]
        if crop.size:
            lin = lut[crop]  # b, g, r
            values.append((luma["b"] * lin[..., 0] + luma["g"] * lin[..., 1] + luma["r"] * lin[..., 2]).ravel())
    if not values:
        return None
    all_v = np.concatenate(values)
    return float(all_v.mean()), float(all_v.std())


def _to_srgb(lum, luma):
    return lum * luma["srgb_div"] if lum <= luma["srgb_knee"] / luma["srgb_div"] else luma["srgb_scale"] * lum ** (1 / luma["srgb_gamma"]) - luma["srgb_off"]


def blend(bg_lum, over_lum, amount, cfg):
    """What a browser shows when `over` is composited with `amount` over `bg`: the mix happens in sRGB, not in linear light."""
    luma = cfg["contrast"]["luma"]
    v = _to_srgb(bg_lum, luma) * (1 - amount) + _to_srgb(over_lum, luma) * amount
    return themes.luminance((v, v, v), cfg)


def worst_background(mean, std, text_lum, cfg):
    """The background as the text sees it: the mean moved by the variation towards the text's brightness (the hardest place under the text)."""
    k = cfg["contrast"]["variation_weight"] * std
    return min(1.0, mean + k) if text_lum >= mean else max(0.0, mean - k)


def theme_lum(theme, role, cfg):
    top = cfg["contrast"]["max_channel"]
    return themes.luminance(tuple(v / top for v in themes.hex_to_rgb(theme[role])), cfg)


def assess(stats, text_roles, theme, cfg):
    """The contrast fix for one group. stats = (mean, std) or None. Returns the dict that goes into the event."""
    c = cfg["contrast"]
    p = cfg["precision"]
    if stats is None:
        return dict(ratio_before=None, ratio_after=None, fix="none", note="no frame could be read behind the caption: no fix applied", background=None)
    mean, std = stats
    lums = {r: theme_lum(theme, r, cfg) for r in text_roles}

    def worst(bg_of):  # the lowest ratio over the text colours that are used, each against the background it would see
        return min(themes.ratio(l, bg_of(l), cfg) for l in lums.values())

    before = worst(lambda l: worst_background(mean, std, l, cfg))
    result = dict(background=dict(mean_luminance=round(mean, p), std=round(std, p)), ratio_before=round(before, p), fix="none")
    if before >= c["min_ratio"]:
        return dict(result, ratio_after=round(before, p))
    shadow_l, scrim_l = theme_lum(theme, "shadow", cfg), theme_lum(theme, "scrim", cfg)
    d = 1 - (1 - c["shadow"]["alpha"] * c["shadow_darkening"]) * (1 - c["stroke_darkening"])
    models = {"shadow_stroke": lambda l: blend(worst_background(mean, std, l, cfg), shadow_l, d, cfg),
              "box": lambda l: blend(worst_background(mean, std, l, cfg), scrim_l, c["box"]["alpha"], cfg)}
    tried = []
    for fix in c["fixes"]:
        if fix == "pill":  # dark text on an accent box: its contrast is the theme's own
            after = themes.colour_ratio(theme["text_on_light"], theme["accent"], cfg)
        else:
            after = worst(models[fix])
        tried.append(f"{fix} {round(after, p)}")
        if after >= c["min_ratio"] or fix == c["fixes"][-1]:
            return dict(result, fix=fix, ratio_after=round(after, p), tried=tried)
    return result


def fix_style(fix, theme, cfg):
    """What the renderer draws for a fix, as colours (hex from the theme roles) and sizes from the config."""
    c = cfg["contrast"]
    if fix == "shadow_stroke":
        return dict(shadow=dict(c["shadow"], colour=theme["shadow"]), stroke=dict(px=c["stroke_px"], colour=theme["shadow"]))
    if fix == "box":
        return dict(box=dict(c["box"], colour=theme["scrim"]))
    if fix == "pill":
        return dict(pill=dict(c["pill"], colour=theme["accent"], text=theme["text_on_light"]))
    return {}


# ---------- the whole stage ----------
def build(words, tags, theme, cfg, seed, context, frames, fps, theme_name=None, camera=None, quiet=()):
    """caption_group events for timeline.json (times in frames), and notes. camera = frame -> warp of the zoom (placement and contrast follow it); quiet = [(start_frame, end_frame)]
    where a headline or cutout owns the screen: no captions start there and the one before it ends at its start.
    context = dict(shots=face_report shots, zones=no-caption zones, source=(width, height))."""
    cfg = dict(cfg, _frame=(context["frame"][0], context["frame"][1]))
    W, H = cfg["_frame"]
    c = cfg["captions"]
    r = rng(seed, "typography")
    picks = dict(caption_px=pick_range(r, c["typography"]["caption_px"]), emphasis_scale=pick_range(r, c["typography"]["emphasis_scale"]))
    roles = roles_of(tags)
    anim = c["animation"]
    motion = dict(entry_name=pick_weighted(rng(seed, "caption_animation"), anim["entry_weights"]))
    motion.update(entry=anim["entry"][motion["entry_name"]], exit=anim["exit"], word=anim["word"], punch=anim["punch"], box_wipe_s=anim["box_wipe_s"])
    max_width = W * (1 - 2 * c["place"]["safe_side"])
    groups = [g for idx in build_groups(words, cfg) for g in fit_groups(idx, words, roles, picks, max_width, cfg)]
    events, notes = [], []
    for n, g in enumerate(groups):
        first, last = words[g["idx"][0]], words[g["idx"][-1]]
        start = max(0, round(first.start * fps) - c["lead_frames"])
        nxt = round(words[groups[n + 1]["idx"][0]].start * fps) - c["lead_frames"] if n + 1 < len(groups) else None
        end = round((last.end + c["hold_s"]) * fps)
        end = max(start + 1, min(end, nxt) if nxt is not None else end)
        w, h = block_size(g, cfg)
        hit = next((q for q in quiet if q[0] <= start < q[1]), None)
        if hit:
            notes.append(f"caption group {n} ({words[g['idx'][0]].text}...) not shown: a headline is on screen")
            continue
        end = min([end] + [q[0] for q in quiet if start < q[0] < end])
        t0, t1 = start / fps, end / fps
        y, position, warn = place(w, h, t0, t1, context["shots"], context["zones"], context["source"], cfg, sample_cameras(camera, t0, t1, fps, cfg["contrast"]["samples"]))
        rect = [(W - w) / 2, y - h / 2, (W + w) / 2, y + h / 2]
        plain = {e["colour"] for e in g["words"] if not e["box"]}
        look = assess(background_stats(frames, rect, context["source"], t0, t1, cfg, camera, fps), plain or {"text_on_video"}, theme, cfg) if frames else dict(fix="none", ratio_before=None, ratio_after=None)
        pill = look["fix"] == "pill"
        events.append(dict(
            type="caption_group", id=f"caption_{n}", start_frame=start, end_frame=end, theme=theme_name, position=position, centre_y=round(y, cfg["precision"]),
            box=[round(v, cfg["precision"]) for v in rect], lines=[[g["idx"][k] for k in line] for line in g["lines"]], contrast=look, fix_style=fix_style(look["fix"], theme, cfg),
            text_colour=theme["text_on_light" if pill else "text_on_video"], unspoken_opacity=c["unspoken_opacity"], notes=warn, animation=motion,
            words=[dict(i=e["i"], text=e["text"], role=e["role"], colour_role="text_on_light" if pill else e["colour"], colour=theme["text_on_light" if pill else e["colour"]],
                        box_role=None if pill else e["box"], box_colour=None if pill or not e["box"] else theme[e["box"]], px=round(e["px"], cfg["precision"]), weight=e["weight"],
                        start_frame=round(words[e["i"]].start * fps) - c["lead_frames"], end_frame=round(words[e["i"]].end * fps)) for e in g["words"]]))
        notes += [f"caption {n}: {x}" for x in warn]
    return events, notes


def srt(events, words, fps, cfg=None):
    """captions.srt from the groups (plain text, as spoken)."""
    u = (cfg or load())["captions"]["time_units"]

    def stamp(frame):
        hours, rest = divmod(round(frame * u["second_ms"] / fps), u["hour_ms"])
        minutes, rest = divmod(rest, u["minute_ms"])
        seconds, ms = divmod(rest, u["second_ms"])
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"
    out = []
    for n, e in enumerate(events, 1):
        lines = [" ".join(words[i].text for i in line) for line in e["lines"]]
        out.append(f"{n}\n{stamp(e['start_frame'])} --> {stamp(e['end_frame'])}\n" + "\n".join(lines) + "\n")
    return "\n".join(out)
