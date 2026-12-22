"""Parts 13, 14, 21: how often something changes, the hook and the ending, and what the loudness says. Works on the finished event list of timeline.json: it checks the rules,
fixes what it can (a zoom change or a slow push where nothing changes for too long, a punch for a weak hook) and says what it did and what it could not do.
All numbers: config/rules.yaml (pacing, framing)."""
from . import view
from .edit_config import pick_range, rng

CHANGING = ("caption_group", "popin", "scene", "transition", "cutout", "blur")
FEEL = ("feel_push",)


def sentence_at(tags, words, frame, fps):
    for k, s in enumerate(tags["sentences"]):
        if round(words[s["start_word"]].start * fps) <= frame <= round(words[s["end_word"]].end * fps):
            return k
    return None


def factor(report, cfg):
    p = cfg["pacing"]
    f = p["direction_factor"][p["direction_default"]]
    low = (report.get("loudness") or {}).get("lra")
    return f * (p["low_lra_factor"] if low is not None and low < p["low_lra_lu"] else 1.0), low is not None and low < p["low_lra_lu"]


def changes(events, shots, extra_cuts, fps):
    """Sorted frames where the picture changes: cuts, zoom moves (not the slow push), caption groups, pop-ins, scenes and their builds, transitions, cutouts, blurs."""
    out = {round(s["start"] * fps) for s in shots[1:]} | set(extra_cuts)
    for e in events:
        if e["type"] == "zoom" and e["kind"] not in FEEL:
            out.add(e["start_frame"])
        elif e["type"] in CHANGING:
            out.add(e["start_frame"])
            if e["type"] == "scene":
                out |= {i["at_frame"] for i in e.get("items", [])}
    return sorted(out)


def rechain(zooms, initial, cfg):
    """After zoom moves were added, every move starts from where the one before it ended; moves with an absolute target keep it, slow pushes keep their ratio."""
    ratio_kinds = ("feel_push", "push")
    zooms.sort(key=lambda z: (z["start_frame"], z["end_frame"]))
    scale, p = initial, cfg["precision"]
    for z in zooms:
        ratio = z["to_scale"] / z["from_scale"] if z["from_scale"] else 1.0
        z["from_scale"] = round(scale, p)
        if z["kind"] in ratio_kinds:
            z["to_scale"] = round(scale * ratio, p)
        scale = z["to_scale"]
    for n, z in enumerate(zooms):
        z["id"] = f"zoom_{n}"


def cfg_precision(plan):
    return plan.cfg["precision"]


def add_zoom(events, plan, kind, frame, target, frames, ease, reason, gap_frames, personality):
    """A zoom move at `frame` unless it is too close to another one, inside a cutout, scene or blur, or across a cut. True when added."""
    cap = plan.cap
    zooms = [e for e in events if e["type"] == "zoom"]
    if any(abs(frame - z["start_frame"]) < gap_frames or (z["start_frame"] <= frame < z["end_frame"] and z["kind"] not in FEEL) for z in zooms if z["kind"] not in FEEL):
        return False
    if any(e["type"] in ("cutout", "scene", "blur") and e["start_frame"] <= frame < e["end_frame"] and not e.get("rising") for e in events):
        return False
    end = frame + max(1, frames)
    if plan.shot_end_frame(frame) < end:
        return False
    now = view.scale_at(sorted(zooms, key=lambda z: z["start_frame"]), frame, plan.initial)
    to = min(target, cap) if cap else target
    if round(to - now, cfg_precision(plan)) == 0:
        return False                                                      # no visible move (the zoom cap leaves no room)
    events.append(dict(type="zoom", id="zoom_x", kind=kind, start_frame=frame, end_frame=end, from_scale=now, to_scale=to, ease=ease, reason=reason))
    return True


# ---------- Part 13 ----------
def pace(events, plan, words, tags, report, cfg, seed, fps, total, notes):
    """Gaps longer than the energy allows get a fix, in the order of pacing.fixes. Returns a list of what was found and done."""
    p, f = cfg["pacing"], cfg["framing"]
    mult, low = factor(report, cfg)
    if low:
        notes.append(f"loudness range {report['loudness']['lra']} LU is below {p['low_lra_lu']}: a calm, even speaker, so the pacing gaps are {p['low_lra_factor']} times shorter")
    r = rng(seed, "pacing")
    done = []
    gap_frames = round(f["min_gap_s"] * fps)
    for _ in range(total):                                              # one fix per pass, until nothing is left (bounded)
        marks = [0] + changes(events, plan.face_shots, plan.extra_cuts, fps) + [total]
        found = None
        for a, b in zip(marks, marks[1:]):
            k = sentence_at(tags, words, a, fps)
            energy = tags["sentences"][k]["energy"] if k is not None else min(p["max_gap_s"])
            allowed = p["max_gap_s"][energy] * mult
            if (b - a) / fps > allowed and not any(d["from"] == a for d in done):
                found = (a, b, allowed, energy)
                break
        if not found:
            break
        a, b, allowed, energy = found
        entry = dict(**{"from": a}, to=b, allowed_s=round(allowed, cfg["precision"]), energy=energy, fix="none")
        at = a + round(allowed * p["fix_zoom_after_s"] * fps)
        current = view.scale_at(sorted([e for e in events if e["type"] == "zoom"], key=lambda z: z["start_frame"]), at, plan.initial)
        target = plan.level("medium", at) if round(current - plan.level("medium", at), cfg["precision"]) < 0 else plan.level("wide", at)
        if "zoom_change" in p["fixes"] and add_zoom(events, plan, "pacing_change", at, target, f["smooth_in_frames"], f["eases"]["smooth"],
                                                    f"nothing changed for {(b - a) / fps:.1f} s (energy {energy} allows {allowed:.1f} s): a zoom change", gap_frames, plan.personality):
            entry["fix"] = "zoom_change"
        elif "slow_push" in p["fixes"] and b - a > 0 and plan.shot_at(a) is plan.shot_at(b - 1):
            amount = pick_range(r, f["feel"]["push_amount"])
            now = view.scale_at(sorted([e for e in events if e["type"] == "zoom"], key=lambda z: z["start_frame"]), a, plan.initial)
            if not any(e["type"] in ("cutout", "scene") and e["start_frame"] < b and a < e["end_frame"] for e in events):
                events.append(dict(type="zoom", id="zoom_x", kind="feel_push", start_frame=a, end_frame=b, from_scale=now, to_scale=min(now * (1 + amount), plan.level("close", a)), ease=f["eases"]["push"],
                                   reason=f"nothing changed for {(b - a) / fps:.1f} s (energy {energy} allows {allowed:.1f} s) and no zoom change fits: a slow push"))
                entry["fix"] = "slow_push"
        done.append(entry)
        rechain([e for e in events if e["type"] == "zoom"], plan.initial, cfg)
    rest = [d for d in done if d["fix"] == "none"]
    if rest:
        notes.append(f"{len(rest)} stretch(es) are longer than the pacing rule allows and could not be fixed (a blurred background with a headline, or a pop-in, needs a headline or an object there): "
                     + ", ".join(f"{d['from'] / fps:.1f}-{d['to'] / fps:.1f} s" for d in rest))
    return done


def calm_before_key(events, words, tags, cfg, seed, fps, notes):
    """0.3-0.5 s before the key point with fewer events: optional ones (pop-ins, slow pushes) are dropped there."""
    p = cfg["pacing"]
    span = round(pick_range(rng(seed, "calm"), p["calm_before_key_s"]) * fps)
    key = round(words[tags["key_point"]["start_word"]].start * fps)
    drop = [e for e in events if (e["type"] == "popin" or (e["type"] == "zoom" and e["kind"] in p["calm_kinds"])) and key - span <= e["start_frame"] < key]
    for e in drop:
        events.remove(e)
    if drop:
        notes.append(f"{len(drop)} event(s) dropped in the {span / fps:.1f} s before the key point so that it hits harder: " + ", ".join(e.get("kind", e["type"]) for e in drop))
    return len(drop), span / fps


# ---------- Part 14 ----------
def hook(events, plan, words, tags, energy, cfg, fps, notes):
    """The hook checklist for the first 3 s. Returns [(rule, result)]; fixes a weak hook with a punch zoom on the loudest word."""
    h, f = cfg["pacing"]["hook"], cfg["framing"]
    out = []
    first = lambda kinds, pred=lambda e: True: min([e["start_frame"] for e in events if e["type"] in kinds and pred(e)] or [None], key=lambda v: (v is None, v))
    scale0 = view.scale_at([e for e in events if e["type"] == "zoom"], 0, plan.initial)
    out.append(("frame 0: face visible and already zoomed to medium", "pass" if round(scale0 - plan.level(h["start_level"], 0), cfg["precision"]) == 0 else f"fail (scale {scale0})"))
    cap = first(("caption_group", "headline"))
    cap_cut = first(("cutout",), lambda e: bool(e.get("headline")))
    cap = min([v for v in (cap, cap_cut) if v is not None] or [None], key=lambda v: (v is None, v))
    out.append((f"a caption or headline by {h['caption_by_s']} s", "pass" if cap is not None and cap <= round(h["caption_by_s"] * fps) else f"missing (first at {None if cap is None else round(cap / fps, 2)} s: the first word comes later)"))

    def strong():
        lim = round(h["strong_by_s"] * fps)
        return any((e["type"] == "cutout" and e["kind"] in h["strong_cutouts"] and e["start_frame"] <= lim)
                   or (e["type"] == "scene" and e["kind"] in h["strong_scenes"] and e["start_frame"] <= lim)
                   or (e["type"] == "zoom" and e["kind"] in h["strong_zooms"] and e["start_frame"] <= lim)
                   or (e["type"] == "headline" and e.get("use") == "hook" and e["start_frame"] <= lim) for e in events)
    if strong():
        out.append((f"one strong element within {h['strong_by_s']} s", "pass"))
    else:
        lim = round(h["strong_by_s"] * fps)
        window = round(h["emphasis_window_s"] * fps)
        cand = [(energy[i]["rel_db"], i) for i, w in enumerate(words) if round(w.start * fps) <= min(lim + f["punch_lead_frames"], window)]
        done = False
        if cand:
            _, i = max(cand)
            at = max(0, round(words[i].start * fps) - f["punch_lead_frames"])
            gap = round(f["min_gap_s"] * fps)
            if add_zoom(events, plan, "hook_punch", at, plan.level("close", at), pick_range(rng(1, "hook"), f["punch_in_frames"]), f["eases"]["punch"], f"the hook had no strong element: punch on the loudest word (\"{words[i].text}\")", gap, plan.personality):
                back = at + round(f["punch_out_delay_s"][0] * fps)
                add_zoom(events, plan, "hook_punch_out", back, plan.level(h["start_level"], 0), f["punch_out_frames"][0], f["eases"]["out"], "ease back after the hook punch", 0, plan.personality)
                rechain([e for e in events if e["type"] == "zoom"], plan.initial, cfg)
                done = True
        out.append((f"one strong element within {h['strong_by_s']} s", "fixed: punch zoom on the loudest word" if done else "missing (no room for a punch zoom)"))
    lim = round(h["change_by_s"] * fps)
    changed = any((e["type"] == "zoom" and e["kind"] in h["change_kinds"] and e["start_frame"] <= lim) or (e["type"] in ("scene", "transition", "cutout", "blur") and e["start_frame"] <= lim) for e in events) \
        or any(round(s["start"] * fps) <= lim for s in plan.face_shots[1:]) or any(c <= lim for c in plan.extra_cuts)
    if not changed:
        at = lim - round(f["min_gap_s"] * fps / 2)
        target = plan.level("close", at) if view.scale_at([e for e in events if e["type"] == "zoom"], at, plan.initial) < plan.level("medium", at) else plan.level("medium", at)
        changed = add_zoom(events, plan, "pacing_change", at, plan.level("wide", at) if target == plan.level("medium", at) else target, f["smooth_in_frames"], f["eases"]["smooth"], f"the hook needs a framing change by {h['change_by_s']} s", 0, plan.personality)
        rechain([e for e in events if e["type"] == "zoom"], plan.initial, cfg)
        out.append((f"a transition or framing change by {h['change_by_s']} s", "fixed: framing change" if changed else "missing"))
    else:
        out.append((f"a transition or framing change by {h['change_by_s']} s", "pass"))
    notes += [f"hook: {r} - {v}" for r, v in out if not v.startswith("pass")]
    return out


# ---------- Part 14 ending, Part 21 ----------
def ending_beat(tags, cfg):
    e = cfg["pacing"]["ending"]
    named = [b for b in tags["beats"] if b["type"] in e["beat_types"]]
    return named[-1] if named else (tags["beats"][-1] if tags["beats"] else None)


def calm_tags(tags, cfg):
    """A copy of the tags for the captions: in the ending only the roles in ending.keep_roles keep their emphasis (the CTA verb)."""
    import copy
    out = copy.deepcopy(tags)
    beat = ending_beat(out, cfg)
    if not beat:
        return out
    keep = cfg["pacing"]["ending"]["keep_roles"]
    for s in out["sentences"]:
        if s["start_word"] >= beat["start_word"]:
            s["words"] = [w for w in s["words"] if w["role"] in keep]
            s["punch"] = None
    return out


def energy_rules(events, plan, words, tags, energy, cfg, seed, fps, total, notes):
    """Part 21: a loud last phrase gets a punch zoom instead of the quiet wide ending; a loud phrase in the middle that the key point is much quieter than gets a punch too."""
    p, f = cfg["pacing"], cfg["framing"]
    did = []
    db = [e["rel_db"] for e in energy]
    mean = sum(db) / len(db)
    last = tags["sentences"][-1]
    last_db = sum(db[last["start_word"]:last["end_word"] + 1]) / (last["end_word"] - last["start_word"] + 1)
    ending = next((e for e in events if e["type"] == "zoom" and e["kind"] == "ending"), None)
    if last_db > mean + p["ending"]["strong_margin_db"] and ending and plan.level("close", ending["start_frame"]) > ending["from_scale"]:
        at = ending["start_frame"]
        ending.update(kind="ending_punch", to_scale=plan.level("close", at), end_frame=at + pick_range(rng(seed, "ending"), f["punch_in_frames"]), ease=f["eases"]["punch"],
                      reason=f"the last phrase is louder than the average ({last_db:.1f} vs {mean:.1f} dB): a strong ending, a punch instead of the slow zoom out")
        rechain([e for e in events if e["type"] == "zoom"], plan.initial, cfg)
        did.append("strong ending")
    lo, hi = p["loud_phrase"]["middle_share"]
    mid = [i for i, w in enumerate(words) if lo * total <= w.start * fps <= hi * total]
    key = tags["key_point"]
    if mid:
        loud = max(mid, key=lambda i: db[i])
        key_db = max(db[key["start_word"]:key["end_word"] + 1])
        if db[loud] - key_db > p["loud_phrase"]["quieter_db"] and not key["start_word"] <= loud <= key["end_word"]:
            at = round(words[loud].start * fps) - f["punch_lead_frames"]
            if add_zoom(events, plan, "loud_punch", at, plan.level("close", at), pick_range(rng(seed, "loud"), f["punch_in_frames"]), f["eases"]["punch"],
                        f"the loudest phrase (\"{words[loud].text}\", {db[loud]:.1f} dB) is {db[loud] - key_db:.1f} dB louder than the key point: a punch there too", round(f["min_gap_s"] * fps), plan.personality):
                back = at + round(f["punch_out_delay_s"][0] * fps) + f["punch_in_frames"][1]
                add_zoom(events, plan, "loud_punch_out", back, plan.level("wide", at), f["punch_out_frames"][0], f["eases"]["out"], "ease back after the loud phrase", 0, plan.personality)
                rechain([e for e in events if e["type"] == "zoom"], plan.initial, cfg)
                did.append("punch on the loud phrase")
    notes += [f"loudness: {d}" for d in did]
    return did


def ending_check(words, tags, duration_s, cfg, trimmed):
    """The last words must not be cut off: hold at least ending.hold_s after the last word."""
    hold = duration_s - words[-1].end
    ok = round(hold - cfg["pacing"]["ending"]["hold_s"], cfg["precision"]) >= 0
    return dict(hold_s=round(hold, cfg["precision"]), ok=ok, note=None if ok else f"only {hold:.2f} s after the last word (the rule is {cfg['pacing']['ending']['hold_s']} s): a loop will not be clean" + ("" if trimmed else "; --trim-pauses keeps it"))
