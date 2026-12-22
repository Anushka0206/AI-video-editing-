"""Parts 5, 6, 7, 12: what the camera does. The planner reads the tags (beats, key point, punch words, energy, questions), the face report and the cuts and writes
zoom, shake, blur and cutout events for timeline.json. It decides; it draws nothing (pipeline/edit_render.py does).

Order of decisions: cutouts first (they need clear time), then zoom moves by priority (a move too close to a better one is dropped), then the slow camera-feel pushes in
stretches where nothing else happens. Every number is in config/rules.yaml (framing); every pick is drawn with the seed.
"""
import numpy as np

from . import captions, view

CENTRE = (1 / 2, 1 / 2)   # the middle of the picture
from .edit_config import load, pick_range, pick_weighted, rng


class Plan:
    def __init__(self, words, tags, energy, face_shots, face_frames, report, cfg, seed, fps, frame):
        self.words, self.tags, self.cfg, self.fps, self.frame = words, tags, cfg, fps, frame
        self.f = cfg["framing"]
        self.seed = seed
        self.face_shots = face_shots
        self.face_frames = face_frames
        self.report = report
        self.energy = energy
        self.rng = lambda name: rng(seed, name)
        self.notes = []
        self.src = (report["width"], report["height"])
        self.cap = (report["resolution"] or {}).get("zoom_cap")
        self.extra_cuts, self.reactions, self.initial = [], [], 1.0
        self.sentences = tags["sentences"]
        self.n = len(words)

    def fr(self, t):
        return round(t * self.fps)

    def sentence_frames(self, s):
        return self.fr(self.words[s["start_word"]].start), self.fr(self.words[s["end_word"]].end)

    def shot_at(self, frame):
        t = frame / self.fps
        return next((s for s in self.face_shots if s["start"] <= t < s["end"]), self.face_shots[-1] if self.face_shots else None)

    def shot_end_frame(self, frame):
        s = self.shot_at(frame)
        return self.fr(s["end"]) if s else frame

    def level(self, name, frame):
        """Scale of wide / medium / close at a frame. Close only when the face is narrow in the frame; never past the low-resolution cap."""
        levels = self.f["levels"]
        if name == "close":
            shot = self.shot_at(frame)
            box = shot.get("face_box") if shot else None
            if not box or box[2] - box[0] >= self.f["close_max_face_width"]:
                name = "medium"
        value = 1 + (levels[name] - 1) * self.f["intensity"]
        return min(value, self.cap) if self.cap else value


# ---------- the face track ----------
def middle(box):
    x0, y0, x1, y1 = box
    return (x0 + x1) / 2, (y0 + y1) / 2


def area(box):
    x0, y0, x1, y1 = box
    return (x1 - x0) * (y1 - y0)



def face_track(faces, face_shots, fps, total, cfg):
    """Per frame (cx, cy) of the face in 0..1 of the source, smoothed (moving average + speed limit), restarted at every cut. cy follows the shot's zoom centre rule (headroom)."""
    f = cfg["framing"]["feel"]
    raw, starts = [], []
    for k, s in enumerate(face_shots):
        a, b = round(s["start"] * fps), min(total, round(s["end"] * fps))
        starts.append(a)
        box = s.get("face_box")
        mid = middle(box) if box else CENTRE
        shift = (s["zoom_centre_y"] - mid[1]) if box and s.get("zoom_centre_y") is not None else 0
        last = (mid[0], mid[1] + shift)
        for i in range(a, b):
            boxes = faces.frames[min(i, len(faces.frames) - 1)].boxes if faces else []
            if boxes:
                mid = middle(max(boxes, key=area))
                last = (mid[0], mid[1] + shift)
            raw.append(last)
    raw += [raw[-1] if raw else CENTRE] * (total - len(raw))
    smooth = view.smooth_track(raw[:total], starts, f["track_window_frames"], f["track_max_speed"])
    return [[round(x, cfg["precision"]), round(y, cfg["precision"])] for x, y in smooth]


# ---------- cutouts and blur ----------
def headline_of(plan, s):
    """The headline of a sentence, at most headline_max_words words (the first words of the first run)."""
    text = s.get("headline")
    if not text:
        return None
    first = text.split(plan.cfg["tagger"]["headline_gap"].strip())[0]
    return " ".join(first.split()[:plan.f["cutout"]["headline_max_words"]])


def plan_cutouts(plan, mask_ok):
    """Cutout and blur events. mask_ok(a, b) -> bool says whether the person mask is clean between two frames (None = no mask model: no cutouts, no blur)."""
    c, b, fps = plan.f["cutout"], plan.f["blur"], plan.fps
    r = plan.rng("cutout")
    out_cut, out_blur, notes = [], [], []
    if mask_ok is None:
        return out_cut, out_blur, ["no person-mask model: no cutouts and no background blur (python fetch_model.py modnet)"]
    gap = pick_range(r, c["gap_s"])
    per_minute = c["max_per_minute"]
    taken = []
    total_s = plan.words[-1].end if plan.words else 0

    def length(room_s):
        lo, hi = c["length_s"]
        return min(pick_range(r, [lo, hi]), room_s) if room_s >= lo else None

    def free(start_s):
        return all(abs(start_s - t) >= gap for t in taken) and sum(1 for t in taken if abs(t - start_s) < c["minute_s"]) < per_minute * (max(total_s, c["minute_s"]) / c["minute_s"])

    uses = []
    if plan.sentences:
        uses.append(("hook", plan.sentences[0]))
    key = plan.tags["key_point"]
    ks = next((s for s in plan.sentences if s["start_word"] <= key["start_word"] <= s["end_word"]), None)
    if ks:
        uses.append(("key_point", ks))
    beats = plan.tags["beats"]
    for beat in beats[1:]:
        s = next((x for x in plan.sentences if x["start_word"] == beat["start_word"]), None)
        if s and s is not ks:
            uses.append(("beat", s))
    for s in plan.sentences:
        if s.get("visualizable") and s not in (ks, plan.sentences[0]) and s not in [u[1] for u in uses]:
            uses.append(("shown", s))
    for use, s in uses:
        start_f, end_f = plan.sentence_frames(s)
        if use == "hook":
            end_f = min(end_f, plan.fr(plan.words[0].start + c["hook_window_s"]))
        text = headline_of(plan, s)
        if use != "shown" and not text:
            continue
        start_s = start_f / fps
        room = min((end_f - start_f) / fps, (plan.shot_end_frame(start_f) - start_f) / fps)
        span = length(room)
        if span is None or not free(start_s):
            continue
        a, z = start_f, start_f + round(span * fps)
        shot = plan.shot_at(start_f) or {}
        kinds = list(c["kinds_by_use"][use])
        room_above = (shot.get("head_top_y") or 0) >= c["face_top_min"]
        kind = pick_weighted(r, {k: 1 for k in kinds if k != "text_behind" or room_above}) if any(k != "text_behind" or room_above for k in kinds) else None
        if kind in ("text_behind", "cutout_on_bg", "cutout_shrink") and not mask_ok(a, z):
            notes.append(f"{use} cutout at {start_s:.1f} s: the person mask flickers (overlap below {c['mask_iou_min']}), so a blurred background and a headline are used instead")
            kind = None
        elif kind is None and use in ("hook", "key_point"):
            notes.append(f"{use} cutout at {start_s:.1f} s: the head is too high in the frame for text behind the person (head top {shot.get('head_top_y')}), so a blurred background and a headline are used instead")
        if kind:
            taken.append(start_s)
            out_cut.append(dict(type="cutout", kind=kind, use=use, start_frame=a, end_frame=z, headline=text, sentence=plan.sentences.index(s)))
        elif text and use in ("hook", "key_point") and mask_ok(a, z):
            px = pick_range(r, b["px"])
            taken.append(start_s)
            out_blur.append(dict(type="blur", px=px, start_frame=a, end_frame=z, reason=f"{use}: headline over a blurred background (no room behind the person)", fallback_headline=dict(text=text, use=use, sentence=plan.sentences.index(s))))
    # blur that grows before a reveal: the sentence before the key point, when its energy is lower
    if ks:
        k = plan.sentences.index(ks)
        prev = plan.sentences[k - 1] if k else None
        if prev and ks["energy"] - prev["energy"] >= b["rising_min_energy_gain"]:
            a, z = plan.sentence_frames(prev)
            z = min(z, plan.shot_end_frame(a))
            if (z - a) / fps >= b["min_s"] and mask_ok(a, z) and all(z <= x["start_frame"] or a >= x["end_frame"] for x in out_cut + out_blur):
                out_blur.append(dict(type="blur", px=b["rising_px"], start_frame=a, end_frame=z, reason="energy is rising before the key point: the background blurs 0 to rising_px", rising=True))
    return out_cut, out_blur, notes


# ---------- zoom ----------
def plan_zoom(plan, occupied):  # plan.total = frames in the clip
    """Zoom events. occupied = [(start_frame, end_frame)] where a cutout or blur window owns the framing (no zoom moves start inside)."""
    f, fps, pr = plan.f, plan.fps, plan.f["priority"]
    r = plan.rng("zoom")
    personality = plan.personality
    snappy = personality == "snappy"
    key = plan.tags["key_point"]
    moves = []

    def inside(frame):
        return any(a <= frame < b for a, b in occupied)

    def add(frame, kind, **kw):
        if not inside(frame):
            moves.append(dict(frame=frame, kind=kind, priority=pr[kind if kind in pr else "push"], **kw))

    for k, s in enumerate(plan.sentences):
        a, z = plan.sentence_frames(s)
        shot_end = plan.shot_end_frame(a)
        z = min(z, shot_end)
        if s["start_word"] <= key["start_word"] <= s["end_word"]:
            add(a, "key_point", target="close", frames=f["smooth_in_frames"] if not snappy else pick_range(r, f["punch_in_frames"]), ease=f["eases"]["smooth" if not snappy else "punch"], sentence=k, hold_to=z)
        punch = s.get("punch")
        if punch is not None:
            w = plan.words[punch]
            wa = plan.fr(w.start) - f["punch_lead_frames"]
            if wa < shot_end and not (s["start_word"] <= key["start_word"] <= s["end_word"]):
                delay = round(pick_range(r, f["punch_out_delay_s"]) * fps)
                add(wa, "punch", target="close", frames=pick_range(r, f["punch_in_frames"]), ease=f["eases"]["punch" if snappy else "smooth"], sentence=k,
                    back_at=plan.fr(w.end) + delay, back_frames=pick_range(r, f["punch_out_frames"]))
        if k and any(b["start_word"] == s["start_word"] for b in plan.tags["beats"]):
            add(a, "beat", target="medium", frames=0, ease=f["eases"]["jump"], sentence=k)
        if s["kind"] == "question":
            add(a, "question", target="medium", frames=f["smooth_in_frames"], ease=f["eases"]["smooth"], sentence=k)
        if s["energy"] >= f["push_min_energy"]:
            add(a, "push", target="push", frames=max(1, z - a), ease=f["eases"]["push"], sentence=k)
        if s["energy"] <= f["calm_max_energy"] or s["kind"] == "list_item":
            add(a, "calm", target="wide", frames=f["smooth_in_frames"], ease=f["eases"]["smooth"], sentence=k)
        if k == len(plan.sentences) - 1 or any(b["type"] == "cta" and b["start_word"] == s["start_word"] for b in plan.tags["beats"]):
            add(a, "ending", target="wide", frames=f["ending_frames"], ease=f["eases"]["smooth"], sentence=k)
    # cuts of the clip: the framing alternates (wide <-> medium); no move crosses a cut
    reaction_starts = {a for a, _ in plan.reactions}
    cuts = sorted({plan.fr(s["start"]) for s in plan.face_shots[1:]} | set(plan.extra_cuts))   # shot changes and the cuts made by pause trimming
    forced = [dict(frame=c_, kind="cut", priority=pr["cut"], target="wide" if c_ in reaction_starts else "alternate", frames=0, ease="none", sentence=None) for c_ in cuts]
    for a, z in plan.reactions:                       # a reaction shot: kept, slowly zoomed 100 -> 108%
        forced.append(dict(frame=a + 1, kind="reaction", priority=pr["cut"], target="reaction", frames=max(1, z - a - 1), ease="none", sentence=None))
    accepted, counts = list(forced), {}
    gap = round(f["min_gap_s"] * fps)

    def span(m):
        """(first frame, last frame) a move occupies: a punch to the end of its ease back, the key point to the end of its sentence."""
        if m["kind"] == "punch":
            return m["frame"], m["back_at"] + m["back_frames"]
        if m["kind"] == "key_point":
            return m["frame"], max(m["hold_to"], m["frame"] + m["frames"])
        return m["frame"], m["frame"] + (m.get("frames") or 0)

    def clash(m):
        a, z = span(m)
        for o in accepted:
            oa, oz = span(o)
            if o["kind"] == "cut":
                if a <= oa < z:
                    return True
            elif a < oz + gap and oa < z + gap:
                return True
        return False

    for m in sorted(moves, key=lambda m: (-m["priority"], m["frame"])):
        limit = f["max_changes_energy5"] if plan.sentences[m["sentence"]]["energy"] >= f["max_energy"] else f["max_changes_per_sentence"]
        if counts.get(m["sentence"], 0) >= limit or clash(m):
            continue
        accepted.append(m)
        counts[m["sentence"]] = counts.get(m["sentence"], 0) + 1
    accepted.sort(key=lambda m: m["frame"])
    # camera feel: a slow push through every stretch longer than push_after_s with no other move
    events, scale = [], plan.initial
    last_end, alt = 0, 0
    last_shot_end = max(plan.total - 1, 0)
    names = f["cut_alternate"]

    def emit(kind, a, b, frm, to, ease_name, reason):
        events.append(dict(type="zoom", id=f"zoom_{len(events)}", kind=kind, start_frame=a, end_frame=max(a + 1, b), from_scale=round(frm, plan.cfg["precision"]), to_scale=round(to, plan.cfg["precision"]), ease=ease_name, reason=reason))

    for m in accepted:
        m_end = m["frame"]
        if m["frame"] - last_end > round(f["feel"]["push_after_s"] * fps):
            a, z = last_end, m["frame"]
            if plan.shot_at(a) is plan.shot_at(z - 1):
                amount = pick_range(plan.rng(f"feel{a}"), f["feel"]["push_amount"])
                emit("feel_push", a, z, scale, min(scale * (1 + amount), plan.level("close", a)), f["eases"]["push"], "a long stretch with nothing else happening: slow push-in")
                scale = events[-1]["to_scale"]
        kind = m["kind"]
        if kind == "reaction":
            to = min(f["reaction_zoom"], plan.cap or f["reaction_zoom"])
            emit(kind, m["frame"], m["frame"] + m["frames"], scale, max(to, scale), "none", "a reaction shot is kept and slowly zoomed in")
            scale = events[-1]["to_scale"]
            m_end = m["frame"] + m["frames"]
        elif kind == "cut":
            alt = (alt + 1) % len(names)
            to = plan.level(m["target"] if m["target"] in f["levels"] else names[alt], m["frame"])
            emit("cut", m["frame"], m["frame"] + 1, to, to, "none", "a cut in the clip: the framing alternates wide / medium")
            scale = to
        elif kind in ("key_point", "beat", "question", "calm", "ending"):
            to = plan.level(m["target"], m["frame"])
            emit(kind, m["frame"], m["frame"] + max(1, m["frames"]), scale, to, m["ease"], {"key_point": "the key point: close, held for the whole sentence", "beat": "a new beat: medium, as a jump cut", "question": "a question to the viewer: medium, then hold",
                                                                                          "calm": "a calm sentence or a list: wide", "ending": "the ending: wide, slow"}[kind])
            scale = to
            m_end = m["frame"] + max(1, m["frames"])
        elif kind == "push":
            to = min(scale * (1 + f["push_amount"]), plan.level("close", m["frame"]))
            emit("push", m["frame"], m["frame"] + m["frames"], scale, to, m["ease"], "a high-energy sentence: slow push over the sentence")
            scale = to
            m_end = m["frame"] + m["frames"]
        elif kind == "punch":
            to = plan.level(m["target"], m["frame"])
            emit("punch_in", m["frame"], m["frame"] + m["frames"], scale, max(to, scale), m["ease"], "a punch word: punch-in on the word")
            emit("punch_out", m["back_at"], m["back_at"] + m["back_frames"], events[-1]["to_scale"], scale, f["eases"]["out"], "after the punch line: ease back")
            m_end = m["back_at"] + m["back_frames"]
        last_end = m_end
    if last_shot_end - last_end > round(f["feel"]["push_after_s"] * fps) and plan.shot_at(last_end) is plan.shot_at(last_shot_end):   # the stretch after the last move
        amount = pick_range(plan.rng(f"feel{last_end}"), f["feel"]["push_amount"])
        emit("feel_push", last_end, last_shot_end, scale, min(scale * (1 + amount), plan.level("close", last_end)), f["eases"]["push"], "a long stretch with nothing else happening: slow push-in")
    return events


def plan_shake(plan):
    """Micro shake only on the key-point punch word, only for the personalities in feel.shake_personalities."""
    f = plan.f["feel"]
    key = plan.tags["key_point"]
    s = next((x for x in plan.sentences if x["start_word"] <= key["start_word"] <= x["end_word"]), None)
    if plan.personality not in f["shake_personalities"] or not s or s.get("punch") is None:
        return []
    at = plan.fr(plan.words[s["punch"]].start)
    px = pick_range(plan.rng(f"shake{at}"), f["shake_px"])
    offsets = [[px * dx, px * dy] for dx, dy in f["shake_pattern"][:f["shake_frames"]]]
    return [dict(type="shake", id="shake_0", start_frame=at, end_frame=at + f["shake_frames"], offsets=offsets, reason="micro shake on the key-point punch word (snappy)")]


def reaction_shots(plan):
    """[(start_frame, end_frame)] of shots of another person between two shots of the same person, at most reaction.max_s long (Part 22; who is not speaking is not known, so this is the usual A-B-A pattern)."""
    r = plan.cfg["pacing"]["reaction"]
    shots = plan.face_shots
    out = []
    for k in range(1, len(shots) - 1):
        a, b, c = shots[k - 1].get("person"), shots[k].get("person"), shots[k + 1].get("person")
        if a and c and b and a == c and a != b and shots[k]["end"] - shots[k]["start"] <= r["max_s"]:
            out.append((plan.fr(shots[k]["start"]), plan.fr(shots[k]["end"])))
    return out


# ---------- the whole stage ----------
def plan_camera(words, tags, energy, faces, face_report, report, cfg, seed, fps, frame, total_frames, mask_ok=None, extra_cuts=()):
    """dict(personality, zoom, shake, blur, cutout, face_track, notes). mask_ok(a, b) -> bool, or None without a mask model."""
    p = Plan(words, tags, energy, face_report["shots"], faces, report, cfg, seed, fps, frame)
    p.total = total_frames
    p.extra_cuts = list(extra_cuts)
    p.initial = p.level(cfg["pacing"]["hook"]["start_level"], 0)               # frame 0 is already zoomed (Part 14)
    p.reactions = reaction_shots(p)
    p.personality = pick_weighted(rng(seed, "personality"), cfg["framing"]["personality_weights"])
    cuts, blurs, notes = plan_cutouts(p, mask_ok)
    occupied = [(c["start_frame"], c["end_frame"]) for c in cuts + blurs if not c.get("rising")]
    zooms, shakes = plan_zoom(p, occupied), plan_shake(p)
    track = face_track(faces, face_report["shots"], fps, total_frames, cfg)
    return dict(plan=p, personality=p.personality, zoom=zooms, shake=shakes, blur=blurs, cutout=cuts, face_track=track, notes=notes, initial_scale=p.initial)


# ---------- where the headlines and backgrounds go ----------
def camera_matrix(plan_result, src, frame, fps):
    """A function frame -> the 2x3 warp of the source (zoom curve + shake + face track). The planner, the caption placement and the renderer all use this one."""
    zooms, shakes, track, initial = plan_result["zoom"], plan_result["shake"], plan_result["face_track"], plan_result["initial_scale"]

    def at(f):
        z = view.scale_at(zooms, f, initial)
        centre = track[min(max(f, 0), len(track) - 1)] if track else CENTRE
        return view.geometry(z, centre, src, frame, view.shake_at(shakes, f))[0]
    return at


def person_matrix(cut, src, frame):
    """The warp of the source when the person is shrunk (cutout_on_bg, cutout_shrink): scaled about the frame and anchored; None for text_behind (the zoom curve is used)."""
    p = cut.get("person")
    if not p:
        return None
    W, H = frame
    s0, _, _ = captions.cover_map(src[0], src[1], W, H)
    _, ox, oy = captions.cover_map(src[0], src[1], W, H)
    sc, (ax, ay) = p["scale"], p["anchor"]
    return np.float32([[s0 * sc, 0, -ox * sc + ax * W - W * sc / 2], [0, s0 * sc, -oy * sc + ay * H - H * sc / 2]])


def headline_block(text, px, cfg):
    """Words, lines and size of a headline that fits the safe width: one line when it fits, else the most even two lines; shrunk if needed."""
    c = cfg["captions"]
    typo = c["typography"]
    words = text.split()
    weight = typo["headline_weight"]
    em = [captions.text_em(w, weight, cfg) for w in words]
    gap = typo["word_gap"]
    max_w = cfg["_frame"][0] * (1 - 2 * c["place"]["safe_side"])
    row = lambda a, b: (sum(em[a:b]) + gap * max(0, b - a - 1)) * px
    options = [([list(range(len(words)))], row(0, len(words)))]
    if cfg["framing"]["cutout"]["headline_lines"] > 1:
        options += [([list(range(k)), list(range(k, len(words)))], max(row(0, k), row(k, len(words)))) for k in range(1, len(words))]
    fit = [o for o in options if o[1] <= max_w]
    lines, widest = (fit[0] if fit and fit[0][1] <= max_w else min(fit, key=lambda o: o[1])) if fit else min(options, key=lambda o: o[1])
    factor = min(1.0, max_w / widest) if widest else 1.0
    px = round(px * factor, cfg["precision"])
    return dict(words=[dict(text=w, px=px, weight=weight) for w in words], lines=lines, px=px, width=widest * factor, height=len(lines) * px * typo["line_height"])


def layout_overlays(res, theme, theme_name, frame_size, context, cfg, seed):
    """Fills in headline boxes, person transforms and backgrounds. Returns the headline events (front layer) for blurred-background fallbacks."""
    plan = res["plan"]
    cfg = dict(cfg, _frame=tuple(frame_size))
    W, H = frame_size
    c = cfg["framing"]["cutout"]
    r = rng(seed, "headline")
    typo = cfg["captions"]["typography"]
    camera = camera_matrix(res, plan.src, (W, H), plan.fps)
    heads = []
    fix = captions.fix_style("shadow_stroke", theme, cfg)

    def head_top_on_screen(M, frame_no):
        shot = plan.shot_at(frame_no) or {}
        top = shot.get("head_top_y")
        box = shot.get("face_box")
        if top is None or not box:
            return None
        x0, _, x1, y1 = box
        return view.box_on_screen((x0, top, x1, y1), M, plan.src)[1]

    for cut in res["cutout"]:
        mid = (cut["start_frame"] + cut["end_frame"]) // 2
        if cut["kind"] in ("cutout_on_bg", "cutout_shrink"):
            sc = c["on_bg_scale"] if cut["kind"] == "cutout_on_bg" else c["shrink_scale"]
            anchor = [1 / 2, 1 - sc / 2] if cut["kind"] == "cutout_on_bg" else list(c["shrink_anchor"])
            cut["person"] = dict(scale=sc, anchor=anchor, enter_frames=c["enter_frames"], exit_frames=c["exit_frames"])
            M = person_matrix(cut, plan.src, (W, H))
            blobs = [dict(x=round(r.random(), cfg["precision"]), y=round(r.random(), cfg["precision"]), r=round(pick_range(r, c["bg_blob_size"]), cfg["precision"]), colour=theme["accent" if i % 2 == 0 else "accent_2"], alpha=c["bg_blob_alpha"]) for i in range(c["bg_blobs"])]
            cut["background"] = dict(from_colour=theme["bg_dark"], to_colour=theme["scrim"], blobs=blobs)
        else:
            cut["person"], cut["background"] = None, None
            M = camera(mid)
        px = pick_range(r, typo["headline_px"])
        block = headline_block(cut["headline"] or "", px, cfg) if cut["headline"] else None
        if block:
            top_out = head_top_on_screen(M, mid)
            floor = cfg["captions"]["place"]["safe_top"] * H
            ceiling = (top_out if top_out is not None else H / 2) - c["text_gap"] * H
            y = max(floor + block["height"] / 2, min(ceiling - block["height"] / 2, (floor + ceiling) / 2))
            cut["headline_block"] = dict(block, centre_y=round(y, cfg["precision"]), colour=theme["text_on_video"], box=[round((W - block["width"]) / 2, cfg["precision"]), round(y - block["height"] / 2, cfg["precision"]), round((W + block["width"]) / 2, cfg["precision"]), round(y + block["height"] / 2, cfg["precision"])],
                                         anim=c["headline_anim"], fix_style=fix if cut["kind"] == "text_behind" else {})
            if ceiling - floor < block["height"]:
                plan.notes.append(f"headline at {cut['start_frame'] / plan.fps:.1f} s is squeezed: little room above the head")
    for b in res["blur"]:
        h = b.pop("fallback_headline", None)
        if not h:
            continue
        px = pick_range(r, typo["headline_px"])
        block = headline_block(h["text"], px, cfg)
        shots = context["shots"]
        t0, t1 = b["start_frame"] / plan.fps, b["end_frame"] / plan.fps
        y, position, warn = captions.place(block["width"], block["height"], t0, t1, shots, context["zones"], plan.src, dict(cfg, _frame=(W, H)), captions.sample_cameras(camera, t0, t1, plan.fps, cfg["contrast"]["samples"]))
        heads.append(dict(type="headline", id=f"headline_{len(heads)}", layer="front", start_frame=b["start_frame"], end_frame=b["end_frame"], use=h["use"], text=h["text"],
                          headline_block=dict(block, centre_y=round(y, cfg["precision"]), colour=theme["text_on_video"], box=[round((W - block["width"]) / 2, cfg["precision"]), round(y - block["height"] / 2, cfg["precision"]), round((W + block["width"]) / 2, cfg["precision"]), round(y + block["height"] / 2, cfg["precision"])],
                                              anim=c["headline_anim"], fix_style=fix), reason="no room behind the person: headline over a blurred background", position=position))
    for i, cut in enumerate(res["cutout"]):
        cut["id"] = f"cutout_{i}"
        cut["layer"] = "back"
    for i, b in enumerate(res["blur"]):
        b["id"] = f"blur_{i}"
    return heads
