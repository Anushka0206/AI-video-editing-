"""EDITING_RULES.md Part 15 (QC rules) and Part 26 (more QC checks) for --mode edit. Scene mode has its own pipeline/qc.py: this file does not touch it.

run(timeline, face_report, input_report, cfg) reads the timeline (the dict that goes into timeline.json), checks every rule and edits the events in place where that is safe.
Every check says pass, warn or auto-fixed, with the reason. After the fixes a second pass looks again, so a fix that broke another rule shows up as a warning.

Auto-fixed (safe: nothing is invented, only moved, trimmed, swapped or dropped): captions moved or trimmed, pop-ins dropped, transitions shortened or turned into a hard cut, a repeated preset swapped, the last cutaways dropped to stay under the share.
Warned (a human or the planner must decide): a headline that is in the way, a cutaway too early or too close to the last one, a transition inside a word, a zoom across a cut, too many elements starting together.
"""
from itertools import combinations

from . import captions, framing

PASS, WARN, FIXED = "pass", "warn", "auto-fixed"
CAPTION, HEADLINE, POPIN = "caption", "headline", "popin"


def result(check, status, reason, ids=()):
    return dict(check=check, status=status, reason=reason, ids=list(ids))


def hit(a, b):
    """Two boxes (x0, y0, x1, y1) share some area."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def overlap_time(a, b):
    return a["start_frame"] < b["end_frame"] and b["start_frame"] < a["end_frame"]


class Context:
    """The timeline and everything the checks look things up in. fix=False only looks."""

    def __init__(self, tl, faces_report, input_report, cfg, fix):
        self.tl, self.faces, self.inp, self.cfg, self.fix = tl, faces_report, input_report, cfg, fix
        self.q = cfg["qc"]
        self.fps = tl["fps"]
        self.W, self.H = tl["width"], tl["height"]
        self.src = tuple(tl["source_size"])
        self.place = cfg["captions"]["place"]
        self.dropped = set()
        self.camera = framing.camera_matrix(dict(zoom=self.of("zoom"), shake=self.of("shake"), face_track=tl.get("face_track", []), initial_scale=tl.get("initial_scale", 1.0)), self.src, (self.W, self.H), self.fps)

    def of(self, kind):
        return [e for e in self.tl["events"] if e["type"] == kind]

    def safe(self):
        p = self.place
        return [p["safe_side"] * self.W, p["safe_top"] * self.H, (1 - p["safe_side"]) * self.W, (1 - p["safe_bottom"]) * self.H]

    def frame_box(self):
        return [0, 0, self.W, self.H]

    def elements(self):
        """(id, kind, event, box) of everything that has a box on screen, in time order."""
        out = []
        for e in self.tl["events"]:
            if e["id"] in self.dropped:
                continue
            if e["type"] == "caption_group":
                out.append((e["id"], CAPTION, e, e["box"]))
            elif e["type"] in ("headline", "cutout") and e.get("headline_block"):
                out.append((e["id"], HEADLINE, e, e["headline_block"]["box"]))
            elif e["type"] == "popin":
                out.append((e["id"], POPIN, e, e["box"]))
        return out

    # ---- what is on screen ----
    def sample_frames(self, e):
        n = self.q["samples"]
        span = max(1, e["end_frame"] - 1 - e["start_frame"])
        return sorted({e["start_frame"] + round(span * k / max(1, n - 1)) for k in range(n)})

    def faces_in(self, e):
        """[(label, box in pixels)]: the face (with the head) and the objects at it, as the camera shows them over the time of event e. A scene hides all of them."""
        out = []
        scenes = self.of("scene")
        cuts = [c for c in self.of("cutout") if c.get("person")]
        for f in self.sample_frames(e):
            if any(s["start_frame"] <= f < s["end_frame"] for s in scenes):
                continue
            shot = next((s for s in self.faces["shots"] if s["start"] <= f / self.fps < s["end"]), self.faces["shots"][-1] if self.faces["shots"] else None)
            if not shot or not shot.get("face_box"):
                continue
            cut = next((c for c in cuts if c["start_frame"] <= f < c["end_frame"]), None)
            M = (framing.person_matrix(cut, self.src, (self.W, self.H)) if cut else None)
            M = self.camera(f) if M is None else M
            x0, y0, x1, y1 = shot["face_box"]
            top = shot.get("head_top_y")
            box = (x0, min(y0, top) if top is not None else y0, x1, y1)
            out.append(("face", captions.to_frame(box, self.src, self.W, self.H, M)))
            out += [(o["label"], captions.to_frame(o["box"], self.src, self.W, self.H, M)) for o in shot["near_face"] if not o["uncertain"]]
        return out

    def zones_in(self, e):
        t0, t1 = e["start_frame"] / self.fps, e["end_frame"] / self.fps
        zones = [z for z in self.inp.get("burned_in_text", {}).get("no_caption_zones", []) if z["start"] < t1 and z["end"] > t0]
        return [(z["source"], captions.to_frame(z["box"], self.src, self.W, self.H, self.camera(e["start_frame"]))) for z in zones]

    # ---- edits ----
    def move(self, kind, e, dx, dy):
        if kind == CAPTION:
            e["box"] = [round(v + d, self.cfg["precision"]) for v, d in zip(e["box"], (dx, dy, dx, dy))]
            e["centre_y"] = round(e["centre_y"] + dy, self.cfg["precision"])
            e["position"] = "upper" if e["centre_y"] < self.H / 2 else "lower third"
        elif kind == HEADLINE:
            b = e["headline_block"]
            b["box"] = [round(v + d, self.cfg["precision"]) for v, d in zip(b["box"], (dx, dy, dx, dy))]
            b["centre_y"] = round(b["centre_y"] + dy, self.cfg["precision"])

    def drop(self, e):
        self.dropped.add(e["id"])
        self.tl["events"][:] = [x for x in self.tl["events"] if x["id"] != e["id"]]

    def others(self, e):
        return [box for i, k, o, box in self.elements() if o["id"] != e["id"] and overlap_time(o, e)]

    def relocate(self, kind, e, box, extra=()):
        """Move a caption up or down to the nearest place that is inside the safe area and free of faces, zones and other elements. True when it moved."""
        if kind != CAPTION:
            return False
        z, step = self.safe(), self.place["scan_step"] * self.H
        h = box[-1] - box[1]
        pad = self.place["block_pad"] * self.H
        blocked = [b for _, b in self.faces_in(e) + self.zones_in(e)] + self.others(e) + list(extra)
        top, tops = z[1], []
        while top + h <= z[-1]:
            tops.append(top)
            top += step
        for y in sorted(tops, key=lambda v: abs(v - box[1])):
            cand = [box[0] - pad, y - pad, box[2] + pad, y + h + pad]
            if not any(hit(cand, b) for b in blocked):
                self.move(kind, e, 0, y - box[1])
                return True
        return False


def shift_into(box, area):
    """(dx, dy) that brings a box inside an area, or None when the box is bigger than the area."""
    x0, y0, x1, y1 = box
    ax0, ay0, ax1, ay1 = area
    if x1 - x0 > ax1 - ax0 or y1 - y0 > ay1 - ay0:
        return None
    return (max(0, ax0 - x0) - max(0, x1 - ax1), max(0, ay0 - y0) - max(0, y1 - ay1))


def outside(box, area, tol):
    x0, y0, x1, y1 = box
    ax0, ay0, ax1, ay1 = area
    return x0 < ax0 - tol or y0 < ay0 - tol or x1 > ax1 + tol or y1 > ay1 + tol


def say(kind, e):
    return f"{kind} {e['id']} ({e['start_frame']}-{e['end_frame']})"


# ---------- checks (each returns a list of results) ----------
def check_off_screen(c):
    out = []
    for i, kind, e, box in c.elements():
        if kind != CAPTION or not outside(box, c.frame_box(), c.q["tolerance_px"]):
            continue
        d = shift_into(box, c.frame_box())
        if c.fix and d is not None:
            c.move(kind, e, *d)
            out.append(result("caption_off_screen", FIXED, f"{say(kind, e)} was partly outside the frame, moved by {tuple(round(v, c.cfg['precision']) for v in d)} px", [i]))
        else:
            out.append(result("caption_off_screen", WARN, f"{say(kind, e)} is partly outside the frame" + (" and wider than the frame" if d is None else ""), [i]))
    return out or [result("caption_off_screen", PASS, "every caption is inside the frame")]


def check_safe_zones(c):
    out, zone = [], c.safe()
    for i, kind, e, box in c.elements():
        if not outside(box, zone, c.q["tolerance_px"]):
            continue
        d = shift_into(box, zone)
        if kind == POPIN and c.fix:
            c.drop(e)
            out.append(result("safe_zones", FIXED, f"{say(kind, e)} was outside the safe zones: dropped", [i]))
        elif c.fix and d is not None and kind != POPIN:
            c.move(kind, e, *d)
            out.append(result("safe_zones", FIXED, f"{say(kind, e)} was outside the safe zones, moved by {tuple(round(v, c.cfg['precision']) for v in d)} px", [i]))
        else:
            out.append(result("safe_zones", WARN, f"{say(kind, e)} is outside the safe zones (top {c.place['safe_top']}, bottom {c.place['safe_bottom']}, sides {c.place['safe_side']})", [i]))
    return out or [result("safe_zones", PASS, "every caption, headline and pop-in is inside the safe zones")]


def check_overlap(c):
    """Caption, headline and pop-in must not cover each other while they are on screen together."""
    out = []
    for (ia, ka, ea, ba), (ib, kb, eb, bb) in combinations(c.elements(), 2):
        if ea["id"] in c.dropped or eb["id"] in c.dropped or ea["id"] == eb["id"] or not overlap_time(ea, eb) or not hit(ba, bb):
            continue
        what = f"{say(ka, ea)} overlaps {say(kb, eb)}"
        pop = next(((k, e) for k, e in ((ka, ea), (kb, eb)) if k == POPIN), None)
        if pop and c.fix:
            c.drop(pop[1])
            out.append(result("overlap", FIXED, f"{what}: the pop-in was dropped", [ia, ib]))
        elif ka == kb == CAPTION:
            first, second = sorted((ea, eb), key=lambda e: e["start_frame"])
            last_word = max(w["start_frame"] for w in first["words"])
            if c.fix and second["start_frame"] > last_word:
                first["end_frame"] = second["start_frame"]
                out.append(result("overlap", FIXED, f"{what}: the first group now ends where the second starts", [ia, ib]))
            else:
                out.append(result("overlap", WARN, f"{what}: not safe to trim, a word of the first group would be cut", [ia, ib]))
        elif CAPTION in (ka, kb):
            kind, e, box = (ka, ea, ba) if ka == CAPTION else (kb, eb, bb)
            if c.fix and c.relocate(kind, e, box):
                out.append(result("overlap", FIXED, f"{what}: the caption moved to a free place", [ia, ib]))
            else:
                out.append(result("overlap", WARN, f"{what}: no free place for the caption", [ia, ib]))
        else:
            out.append(result("overlap", WARN, what, [ia, ib]))
    return out or [result("overlap", PASS, "no caption, headline or pop-in covers another")]


def check_face(c):
    """No text, card or icon over the face box (a text_behind headline is meant to be there), nor over a burned-in watermark (Part 26)."""
    out = []
    for i, kind, e, box in c.elements():
        if e["id"] in c.dropped or (e["type"] == "cutout" and e.get("kind") == "text_behind"):
            continue
        for name, blocked in (("element_over_face", c.faces_in(e)), ("watermark_zone", c.zones_in(e))):
            bad = [label for label, b in blocked if hit(box, b)]
            if not bad:
                continue
            what = f"{say(kind, e)} covers {', '.join(sorted(set(bad)))}"
            if kind == POPIN and c.fix:
                c.drop(e)
                out.append(result(name, FIXED, f"{what}: the pop-in was dropped", [i]))
                break
            if c.fix and c.relocate(kind, e, box):
                out.append(result(name, FIXED, f"{what}: the caption moved to a free place", [i]))
                box = e["box"]
            else:
                out.append(result(name, WARN, what + (": no free place" if kind == CAPTION else ""), [i]))
    return out or [result("element_over_face", PASS, "nothing covers the face, an object at it or a no-caption zone")]


def check_contrast(c):
    out, minimum = [], c.cfg["contrast"]["min_ratio"]
    for e in c.of("caption_group"):
        look = e["contrast"]
        ratio = look.get("ratio_after") if look.get("ratio_after") is not None else look.get("ratio_before")
        if ratio is None:
            out.append(result("contrast", WARN, f"{say(CAPTION, e)} was not checked (no picture behind it)", [e["id"]]))
        elif ratio < minimum:
            bg = look.get("background")
            roles = {w["colour_role"] for w in e["words"] if not w["box_role"]} or {"text_on_video"}
            again = captions.assess((bg["mean_luminance"], bg["std"]), roles, c.tl["roles"], c.cfg) if bg else None
            if c.fix and again and (again["ratio_after"] or 0) >= minimum:
                e["contrast"], e["fix_style"] = again, captions.fix_style(again["fix"], c.tl["roles"], c.cfg)
                out.append(result("contrast", FIXED, f"{say(CAPTION, e)}: contrast {ratio} < {minimum}; now {again['fix']} ({again['ratio_after']})", [e["id"]]))
            else:
                out.append(result("contrast", WARN, f"{say(CAPTION, e)}: contrast {ratio} is below {minimum} and no fix reaches it", [e["id"]]))
    return out or [result("contrast", PASS, f"every caption has contrast >= {minimum}")]


def check_too_many(c):
    """Pop-ins: at most max_on_screen at once and one per min_gap_s (Part 9). Any element type: at most max_same_window starting in one window_s (Part 10)."""
    out, g, m = [], c.cfg["graphics"]["popin"], c.cfg["motion"]
    kept = []
    for e in sorted(c.of("popin"), key=lambda e: e["start_frame"]):
        on = [k for k in kept if k["end_frame"] > e["start_frame"]]
        close = [k for k in kept if e["start_frame"] < k["start_frame"] + round(g["min_gap_s"] * c.fps)]
        if len(on) >= g["max_on_screen"] or close:
            if c.fix:
                c.drop(e)
                out.append(result("too_many_elements", FIXED, f"{say(POPIN, e)}: {'another pop-in is on screen' if on else 'less than ' + str(g['min_gap_s']) + ' s after the last pop-in'}: dropped", [e["id"]]))
            else:
                out.append(result("too_many_elements", WARN, f"{say(POPIN, e)} breaks the pop-in limits", [e["id"]]))
        else:
            kept.append(e)
    starts = sorted((e["start_frame"], e["id"]) for e in c.tl["events"] if e["type"] in ("caption_group", "popin", "headline", "cutout", "scene") and e["id"] not in c.dropped)
    span = round(m["window_s"] * c.fps)
    for n, (s, _) in enumerate(starts):
        inside = [i for t, i in starts[n:] if t < s + span]
        if len(inside) > m["max_same_window"] and not any(set(inside) <= set(o["ids"]) for o in out if o["check"] == "too_many_elements"):
            out.append(result("too_many_elements", WARN, f"{len(inside)} elements start within {m['window_s']} s from frame {s} (limit {m['max_same_window']})", inside))
    return out or [result("too_many_elements", PASS, "pop-ins and element starts are within the limits")]


def check_scene_share(c):
    scenes, cap = sorted(c.of("scene"), key=lambda e: e["start_frame"]), c.cfg["graphics"]["cutaway"]
    total = max(1, c.tl["duration_frames"])
    share = lambda: sum(s["end_frame"] - s["start_frame"] for s in scenes) / total
    out = []
    while scenes and share() > cap["max_share"] and c.fix:
        gone = scenes.pop()
        ids = [gone["id"]] + [t["id"] for t in (gone.get("transition_in"), gone.get("transition_out")) if t]
        c.tl["events"][:] = [x for x in c.tl["events"] if x["id"] not in ids]
        c.dropped.update(ids)
        out.append(result("scene_share", FIXED, f"cutaways took more than {round(cap['max_share'] * 100)}% of the video: the last one ({say('scene', gone)}) was dropped", ids))
    if share() > cap["max_share"]:
        out.append(result("scene_share", WARN, f"cutaways take {round(share() * 100)}% of the video (limit {round(cap['max_share'] * 100)}%)"))
    return out or [result("scene_share", PASS, f"cutaways take {round(share() * 100)}% of the video (limit {round(cap['max_share'] * 100)}%)")]


def check_face_time(c):
    """The face is seen first, and between two cutaways; a cutaway is 2-7 s (Part 8, Part 15). Moving a cutaway would break its words, so these only warn."""
    cap, fps, out = c.cfg["graphics"]["cutaway"], c.fps, []
    scenes = sorted(c.of("scene"), key=lambda e: e["start_frame"])
    for n, s in enumerate(scenes):
        seconds = (s["end_frame"] - s["start_frame"]) / fps
        if s["start_frame"] < round(cap["first_s"] * fps):
            out.append(result("min_face_time", WARN, f"{say('scene', s)} starts in the first {cap['first_s']} s: the viewer must see the face first", [s["id"]]))
        if not cap["length_s"][0] <= seconds <= cap["length_s"][1]:
            out.append(result("min_face_time", WARN, f"{say('scene', s)} is {round(seconds, c.cfg['precision'])} s long (allowed {cap['length_s'][0]}-{cap['length_s'][1]} s)", [s["id"]]))
        if n and (s["start_frame"] - scenes[n - 1]["end_frame"]) / fps < cap["face_between_s"]:
            out.append(result("min_face_time", WARN, f"only {round((s['start_frame'] - scenes[n - 1]['end_frame']) / fps, c.cfg['precision'])} s of face between {scenes[n - 1]['id']} and {s['id']} (needs {cap['face_between_s']} s)", [scenes[n - 1]["id"], s["id"]]))
    return out or [result("min_face_time", PASS, "the face is shown first and for long enough between cutaways")]


def swap(c, e, element, name):
    """Give the element another preset of its kind (the config lists the presets of each element)."""
    m = c.cfg["motion"]
    motion = dict(name=name, **m["presets"][name])
    if element == "ui_item":
        e["motion"]["item"] = motion
    else:
        e["motion"] = motion


def check_presets(c):
    """No preset 3 times in a row, no two neighbouring scenes with the same template (Part 15)."""
    out, m = [], c.cfg["motion"]
    for element, kind, getter in (("popin", "popin", lambda e: e["motion"]["name"]), ("ui_item", "scene", lambda e: e["motion"]["item"]["name"])):
        names = [(e, getter(e)) for e in sorted(c.of(kind), key=lambda e: e["start_frame"])]
        for n in range(m["no_repeat"] - 1, len(names)):
            e, name = names[n]
            run = [getter(names[n - k][0]) for k in range(m["no_repeat"])]
            if len(set(run)) > 1:
                continue
            options = sorted(set(m["table"][element].values()) - {name})
            if c.fix and options:
                swap(c, e, element, options[0])
                out.append(result("duplicate_presets", FIXED, f"{say(kind, e)}: preset {name} {m['no_repeat']} times in a row, now {options[0]}", [e["id"]]))
            else:
                out.append(result("duplicate_presets", WARN, f"{say(kind, e)}: preset {name} is used {m['no_repeat']} times in a row", [e["id"]]))
    scenes = sorted(c.of("scene"), key=lambda e: e["start_frame"])
    for a, b in zip(scenes, scenes[1:]):
        if a["kind"] == b["kind"]:
            out.append(result("duplicate_presets", WARN, f"{a['id']} and {b['id']} are neighbours with the same template ({a['kind']})", [a["id"], b["id"]]))
    return out or [result("duplicate_presets", PASS, "no preset repeats too often and neighbouring scenes use different templates")]


def set_transition(c, t, kind=None, frames=None):
    """Change a transition and the copies of it kept inside the scenes. The cut itself stays where it is: the start for a way in, the end for scene_to_face."""
    kind = kind or t["kind"]
    frames = t["frames"] if frames is None else frames
    cut = t["end_frame"] if t["role"] == "scene_to_face" else t["start_frame"]
    start, end = (cut - frames, cut) if t["role"] == "scene_to_face" else (cut, cut + frames)
    for copy in [t] + [x for s in c.of("scene") for x in (s.get("transition_in"), s.get("transition_out")) if x and x["id"] == t["id"]]:
        copy.update(kind=kind, frames=frames, start_frame=start, end_frame=end)


def check_transitions(c):
    out, lo_hi = [], c.cfg["graphics"]["transition"]["frames"]
    trs = sorted(c.of("transition"), key=lambda e: e["start_frame"])
    words = [w for g in c.of("caption_group") for w in g["words"]]
    last = None
    for t in trs:
        if t["kind"] == "hard_cut":
            last = None
            continue
        if not lo_hi[0] <= t["frames"] <= lo_hi[1]:
            n = min(max(t["frames"], lo_hi[0]), lo_hi[1])
            if c.fix:
                set_transition(c, t, frames=n)
                out.append(result("transitions", FIXED, f"{t['id']} ({t['kind']}) lasted {t['frames']} frames: now {n} (allowed {lo_hi[0]}-{lo_hi[1]})", [t["id"]]))
            else:
                out.append(result("transitions", WARN, f"{t['id']} ({t['kind']}) lasts {t['frames']} frames (allowed {lo_hi[0]}-{lo_hi[1]})", [t["id"]]))
        if last and last["kind"] == t["kind"]:
            if c.fix:
                set_transition(c, t, kind="hard_cut", frames=0)
                out.append(result("transitions", FIXED, f"{t['id']}: two {last['kind']} in a row: turned into a hard cut", [t["id"]]))
                last = None
                continue
            out.append(result("transitions", WARN, f"{t['id']}: two {t['kind']} in a row", [t["id"]]))
        last = t
        cut = t["end_frame"] if t["role"] == "scene_to_face" else t["start_frame"]
        word = next((w for w in words if w["start_frame"] < cut < w["end_frame"]), None)
        if word:
            out.append(result("transitions", WARN, f"{t['id']} ({t['kind']}) cuts at frame {cut}, inside the word \"{word['text']}\"", [t["id"]]))
    return out or [result("transitions", PASS, "transitions are the right length, never repeated in a row and never inside a word")]


def check_cuts(c):
    """Part 26: no zoom animation across a hard cut that is already in the clip."""
    cuts = [round(t * c.fps) for t in c.inp.get("existing_cuts", [])]
    out = [result("existing_cuts", WARN, f"{say('zoom', z)} moves across the cut at frame {f}", [z["id"]]) for z in c.of("zoom") for f in cuts if z["start_frame"] < f < z["end_frame"] and z["from_scale"] != z["to_scale"]]
    return out or [result("existing_cuts", PASS, "no zoom moves across a cut that was in the clip")]


CHECKS = (check_off_screen, check_safe_zones, check_overlap, check_face, check_contrast, check_too_many, check_scene_share, check_face_time, check_presets, check_transitions, check_cuts)


def run(tl, faces_report, input_report, cfg):
    """Check and fix the timeline. Returns dict(results, counts, ok, fixed, warned)."""
    results = []
    ctx = Context(tl, faces_report, input_report, cfg, True)
    for check in CHECKS:
        results += check(ctx)
    again = Context(tl, faces_report, input_report, cfg, False)
    known = {(r["check"], tuple(r["ids"])) for r in results if r["status"] == WARN}
    for check in CHECKS:
        results += [dict(r, reason="after the fixes: " + r["reason"]) for r in check(again) if r["status"] == WARN and (r["check"], tuple(r["ids"])) not in known]
    counts = {s: sum(r["status"] == s for r in results) for s in (PASS, FIXED, WARN)}
    return dict(results=results, counts=counts, ok=not counts[WARN], fixed=counts[FIXED], warned=counts[WARN])
