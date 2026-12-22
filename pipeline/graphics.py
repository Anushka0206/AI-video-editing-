"""Parts 8, 9, 10, 11: what is shown besides the face. Cutaway scenes built from parts (container x content x motion x decor), pop-in icons and name chips, the motion
presets per personality, and the transitions between face and scene.

The planner decides; it draws nothing. Text on screen is always words of the transcript (never made up). Every number is in config/rules.yaml (graphics, motion).
Offline only: icons come from the local Tabler library (scene_kit/library); stock photos and logos need a network or an upload and are not used (the report says so).
"""
import re

from . import captions, scene_library, view
from .edit_config import pick_range, pick_weighted, rng

DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")


# ---------- helpers ----------
def frames_of(words, a, b, fps):
    return round(words[a].start * fps), round(words[b].end * fps)


def gaps(words, fps, cfg):
    """[(frame in the middle of the gap, gap seconds)] between two words, for gaps of at least min_word_gap_s: the places where a cut is clean."""
    t = cfg["graphics"]["transition"]
    out = []
    for w, nxt in zip(words, words[1:]):
        gap = nxt.start - w.end
        if gap >= t["min_word_gap_s"]:
            out.append((round((w.end + gap / 2) * fps), gap))
    return out


def snap(frame, found, fps, cfg, before=None):
    """The nearest clean gap to `frame` (within snap_s); `before` = the gap must lie before this frame. The frame itself when there is none."""
    reach = cfg["graphics"]["transition"]["snap_s"] * fps
    near = [g for g, _ in found if abs(g - frame) <= reach and (before is None or g <= before)]
    return min(near, key=lambda g: abs(g - frame)) if near else frame


def word_parts(words, idx, cfg):
    """A sentence (word indices) cut at its marks into runs; a run with too many words is cut into even pieces."""
    marks = tuple(cfg["graphics"]["cutaway"]["split_marks"])
    runs, cur = [], []
    for i in idx:
        cur.append(i)
        if words[i].text.endswith(marks):
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


def clean(text):
    return text.strip(" ,;:.?!…\"'")


def phrase(words, idx):
    return clean(" ".join(words[i].text for i in idx))


def preset(element, personality, r, used, cfg):
    """The motion preset for an element and a personality; never the same preset `no_repeat` times in a row (the personality's first alternative otherwise)."""
    m = cfg["motion"]
    name = m["table"][element][personality]
    tail = used[-(m["no_repeat"] - 1):]
    if len(tail) == m["no_repeat"] - 1 and all(u == name for u in tail):
        others = [n for n in m["table"][element].values() if n != name]
        name = others[int(r.random() * len(others))] if others else name
    used.append(name)
    return dict(name=name, **m["presets"][name])


# ---------- scenes ----------
def scene_kind(s, cfg):
    c = cfg["graphics"]["cutaway"]
    kind = c["kind_by_visual_type"].get(s["visual_type"]) if s["visualizable"] else None
    kind = kind or (c["kind_by_sentence_kind"].get(s["kind"]) if s["visualizable"] or s["kind"] in c["kind_by_sentence_kind"] else None)
    return c["fallbacks"].get(kind, kind) if kind else None, kind


def build_items(kind, words, tags, k, cfg):
    """(items or number or title, problem) for a scene, only from the transcript. items = [dict(text, first_word, last_word)]."""
    c = cfg["graphics"]["cutaway"]
    s = tags["sentences"][k]
    idx = list(range(s["start_word"], s["end_word"] + 1))
    trim = lambda run: run[:c["item_max_words"]]
    if kind == "number_roll":
        hit = next((i for i in idx if DIGITS.fullmatch(re.sub(r"[^\d.,]", "", words[i].text) or "x")), None)
        if hit is None:
            return None, "no digits in the sentence to roll"
        raw = re.sub(r"[^\d.,]", "", words[hit].text).replace(",", "")
        unit = re.sub(r"[\d.,\s]", "", words[hit].text)
        tail = [i for i in idx if i > hit][:c["item_max_words"] - 1]
        return dict(value=float(raw), decimals=len(raw.split(".")[1]) if "." in raw else 0, unit=clean(unit), label=phrase(words, tail), word=hit), None
    if kind in ("phone_quote", "phone_build"):
        runs = [r for r in word_parts(words, idx, cfg)]
        runs = [r[:c["quote_max_words"]] for r in runs][:c["max_items"]]
        return [dict(text=phrase(words, r), first=r[0], last=r[-1]) for r in runs if r], None
    if kind == "compare_split":
        cut = next((i for i in idx[1:-1] if clean(words[i].text).lower() in c["compare_marks"]), None)
        mid = cut if cut is not None else idx[len(idx) // 2]
        left, right = [i for i in idx if i < mid], [i for i in idx if i > mid or (cut is None and i == mid)]
        if not left or not right:
            return None, "nothing to compare"
        left, right = left[-c["item_max_words"]:], right[:c["item_max_words"]]
        return [dict(text=phrase(words, left), first=left[0], last=left[-1], side="left"), dict(text=phrase(words, right), first=right[0], last=right[-1], side="right")], None
    if kind in ("list_build", "process_flow", "card_stack"):
        run = [k]
        while k + len(run) < len(tags["sentences"]) and tags["sentences"][k + len(run)]["kind"] == s["kind"] == "list_item":
            run.append(k + len(run))
        if len(run) >= c["min_items"]:
            parts = [list(range(tags["sentences"][j]["start_word"], tags["sentences"][j]["end_word"] + 1)) for j in run]
        else:
            parts = word_parts(words, idx, cfg)
            if len(parts) < c["min_items"]:                         # one long run: even pieces
                size = max(1, -(-len(idx) // c["min_items"]))
                parts = [idx[a:a + size] for a in range(0, len(idx), size)]
        parts = [trim(p) for p in parts if p][:c["max_items"]]
        if len(parts) < c["min_items"]:
            return None, "not enough items"
        return [dict(text=phrase(words, p), first=p[0], last=p[-1]) for p in parts], None
    head = s.get("headline") or phrase(words, trim(idx))
    return dict(title=head.split("…")[0].strip()), None


def space_items(items, fps, cfg):
    """Items appear on their word (2 frames early) and at least build_gap_s apart: an item too close to the one before is merged into it."""
    c, lead = cfg["graphics"]["cutaway"], cfg["graphics"]["lead_frames"]
    out = []
    for it in items:
        it["at"] = it["start"] - lead
        if out and (it["at"] - out[-1]["at"]) / fps < c["build_gap_s"]:
            out[-1]["text"] += " " + it["text"]
            out[-1]["last"] = it["last"]
            continue
        out.append(it)
    return out


def plan_scenes(words, tags, theme, cfg, seed, fps, frame, total, busy, personality):
    """Cutaway scene events and notes. busy = [(start_frame, end_frame)] of other things that own the screen (cutouts, blurs)."""
    g = cfg["graphics"]
    c, parts = g["cutaway"], g["parts"]
    r = rng(seed, "scenes")
    found = gaps(words, fps, cfg)
    key = tags["key_point"]
    key_k = next((k for k, s in enumerate(tags["sentences"]) if s["start_word"] <= key["start_word"] <= s["end_word"]), None)
    W, H = frame
    area = [round(cfg["captions"]["place"]["safe_side"] * W), round(c["area"]["top"] * H), round((1 - cfg["captions"]["place"]["safe_side"]) * W), round(c["area"]["bottom"] * H)]
    events, notes, used, taken, last_end = [], [], [], 0, None
    for k, s in enumerate(tags["sentences"]):
        kind, wanted = scene_kind(s, cfg)
        if not kind:
            continue
        label = f"sentence {k} ({wanted})"
        if s["end_word"] - s["start_word"] + 1 < c["min_sentence_words"] and wanted != "number_roll":
            notes.append(f"{label}: too short to build a scene")
            continue
        if wanted != kind:
            notes.append(f"{label}: no stock photos offline, so a text scene with a generated background is used instead")
        if k == key_k and s["kind"] != c["key_point_exception"]:
            notes.append(f"{label}: this is the key point; only a {c['key_point_exception']} may cut away here")
            continue
        content, why = build_items(kind, words, tags, k, cfg)
        if content is None:
            notes.append(f"{label}: {why}")
            continue
        first, last = frames_of(words, s["start_word"], s["end_word"], fps)
        lo, hi = (round(x * fps) for x in c["length_s"])
        start = snap(first - g["lead_frames"], found, fps, cfg, before=first)
        end = snap(max(last, start + lo), found, fps, cfg)
        end = min(end, start + hi, total)
        if key_k is not None and k < key_k and s["kind"] != c["key_point_exception"]:
            key_start = round(words[tags["sentences"][key_k]["start_word"]].start * fps)
            end = min(end, key_start - g["lead_frames"])
        if end - start < lo:
            notes.append(f"{label}: no room for {c['length_s'][0]} s")
            continue
        if start / fps < c["first_s"]:
            notes.append(f"{label}: inside the first {c['first_s']} s (the face is seen first)")
            continue
        if any(start < b and a < end for a, b in busy):
            notes.append(f"{label}: another camera effect is there")
            continue
        if last_end is not None and (start - last_end) / fps < c["face_between_s"]:
            notes.append(f"{label}: less than {c['face_between_s']} s of face since the last cutaway")
            continue
        if (taken + end - start) / total > c["max_share"]:
            notes.append(f"{label}: cutaways would pass {round(c['max_share'] * 100)}% of the video")
            continue
        container = pick_weighted(r, {n: parts.get("container_weights", {}).get(n, 1) for n in parts["containers_by_kind"][kind]})
        decor = r.sample(parts["decor"], pick_range(r, parts["decor_count"]))
        blobs = [dict(x=round(r.random(), cfg["precision"]), y=round(r.random(), cfg["precision"]), r=round(pick_range(r, parts["blob_size"]), cfg["precision"]),
                      colour=theme["accent" if n % 2 == 0 else "accent_2"], alpha=parts["blob_alpha"]) for n in range(pick_range(r, parts["background_blobs"]))]
        ev = dict(type="scene", id=f"scene_{len(events)}", layer="scene", kind=kind, container=container, decor=decor, start_frame=start, end_frame=end, area=area,
                  background=dict(from_colour=theme["bg_dark"], to_colour=theme["scrim"], blobs=blobs), px=pick_range(r, parts["item_px"]),
                  number_px=pick_range(r, cfg["captions"]["typography"]["number_roll_px"]), title_px=pick_range(r, cfg["captions"]["typography"]["title_px"]),
                  source=dict(sentence=k, visual_type=s["visual_type"], idea=s["visual_idea"]), motion=dict(item=preset("ui_item", personality, r, used, cfg), typing=cfg["graphics"]["typing"]),
                  reason=f"sentence {k} is {s['visual_type'] if s['visualizable'] else s['kind']}: {kind} cutaway ({container})")
        if isinstance(content, dict) and "value" in content:
            roll = cfg["motion"]["number_roll"][personality]
            at = round(words[content["word"]].start * fps)
            ev["number"] = dict(content, roll_from=max(start, at - round(roll["duration"] * fps)), roll_to=at, **roll)
            ev["motion"]["roll"] = roll
        elif isinstance(content, dict):
            ev["title"] = content["title"]
        else:
            items = space_items([dict(it, start=round(words[it["first"]].start * fps)) for it in content], fps, cfg)
            ev["items"] = [dict(text=it["text"], at_frame=it["at"], side=it.get("side")) for it in items if it["at"] < end]
        events.append(ev)
        taken += end - start
        last_start = start
    return events, notes


# ---------- transitions ----------
def plan_transitions(scenes, tags, words, cutouts, personality, cfg, seed, fps):
    """face -> scene, scene -> face and the flash into the key point. Never two identical non-hard transitions in a row; 6-10 frames."""
    t = cfg["graphics"]["transition"]
    r = rng(seed, "transitions")
    rows, last = [], None

    def choose(options, frame, role):
        nonlocal last
        options = [o for o in options if o != last] or []
        kind = options[int(r.random() * len(options))] if options else "hard_cut"
        last = None if kind == "hard_cut" else kind
        frames = 0 if kind == "hard_cut" else pick_range(r, t["frames"])
        rows.append(dict(type="transition", id=f"transition_{len(rows)}", kind=kind, role=role, start_frame=frame, end_frame=frame + frames, frames=frames))
        return rows[-1]

    for sc in scenes:
        sc["transition_in"] = choose(t["face_to_scene"][personality], sc["start_frame"], "face_to_scene")
        sc["transition_out"] = choose(t["scene_to_face"][personality], sc["end_frame"] - 0, "scene_to_face")
        sc["transition_out"].update(start_frame=sc["end_frame"] - sc["transition_out"]["frames"], end_frame=sc["end_frame"])
    key = tags["key_point"]
    key_start = round(words[key["start_word"]].start * fps)
    flash = t["into_key_point"][personality]
    if flash != "none" and not any(c["start_frame"] <= key_start + cfg["graphics"]["lead_frames"] and c["start_frame"] >= key_start - round(t["snap_s"] * fps) for c in cutouts) \
            and not any(sc["start_frame"] <= key_start < sc["end_frame"] for sc in scenes):
        start = key_start - cfg["graphics"]["lead_frames"]
        rows.append(dict(type="transition", id=f"transition_{len(rows)}", kind=flash, role="into_key_point", start_frame=start, end_frame=start + pick_range(r, t["frames"]), frames=pick_range(r, t["frames"]), layer="front",
                         peak=t["flash"]["peak"], colour=t["flash"]["colour_role"]))
    return sorted(rows, key=lambda e: e["start_frame"])


# ---------- pop-ins ----------
def popin_candidates(words, tags, cfg):
    """[(word index, label, kind, concept)] for objects and for words tagged brand / name, in time order."""
    p = cfg["graphics"]["popin"]
    out, seen = [], set()
    for s in tags["sentences"]:                       # a name or a brand is a name chip, even when it is also listed as an object
        for w in s["words"]:
            if w["role"] in p["name_roles"] and w["i"] not in seen:
                seen.add(w["i"])
                out.append((w["i"], clean(words[w["i"]].text), "name_chip", clean(words[w["i"]].text)))
    for s in tags["sentences"]:
        for o in s["objects"]:
            kind = p["object_kinds"].get(o["kind"])
            if kind and o["i"] not in seen:
                seen.add(o["i"])
                out.append((o["i"], clean(words[o["i"]].text), kind, o["name"]))
    return sorted(out)


def boxes_free(box, blocked):
    x0, y0, x1, y1 = box
    return not any(x0 < bx1 and bx0 < x1 and y0 < by1 and by0 < y1 for bx0, by0, bx1, by1 in blocked)


def inside(box, area):
    """True when box lies inside area (both x0, y0, x1, y1)."""
    ax0, ay0, ax1, ay1 = area
    x0, y0, x1, y1 = box
    return ax0 <= x0 and ay0 <= y0 and x1 <= ax1 and y1 <= ay1


def plan_popins(words, tags, theme, cfg, seed, fps, frame, context, camera, cap_events, windows, head_boxes, personality, total, recent=()):
    """Pop-in events, placed above the head, beside the face or in the top corner: the first place that is free of faces, objects, zones, captions and headlines."""
    g = cfg["graphics"]["popin"]
    r = rng(seed, "popins")
    W, H = frame
    place = cfg["captions"]["place"]
    typo = cfg["captions"]["typography"]
    used, events, notes, last_start = [], [], [], None
    label_px = pick_range(r, typo["label_px"])
    for i, label, kind, concept in popin_candidates(words, tags, cfg):
        lead = cfg["graphics"]["lead_frames"]
        start = round(words[i].start * fps) - lead
        end = start + round(pick_range(r, g["stay_s"]) * fps)
        why = None
        if kind == "emoji" and not g["emoji_allowed"]:
            kind = "icon"
        stop = min([a for a, z in windows if start < z and a > start] or [end])      # a window that starts while it is shown ends it
        if any(a <= start < z for a, z in windows):
            why = "a scene, cutout or headline is on screen"
        elif stop - start < round(g["stay_s"][0] * fps):
            why = f"a scene, cutout or headline starts less than {g['stay_s'][0]} s later"
        elif last_start is not None and start < last_start + round(g["min_gap_s"] * fps):
            why = f"less than {g['min_gap_s']} s after the last pop-in"
        found = None
        if not why and kind in ("icon", "name_chip"):
            hit = scene_library.search(concept, recent=recent, allow_emoji=False) if kind == "icon" else None
            if kind == "icon" and (not hit or hit[1] < g["min_icon_score"]):
                why = f"no icon in the library fits \"{concept}\""
            else:
                found = hit[0] if hit else None
        if why:
            notes.append(f"pop-in \"{label}\": {why}")
            continue
        icon = dict(id=found, paths=scene_library.paths(found)) if found else None
        size = g["icon_share"] * W
        text_w = captions.text_em(label, typo["label_weight"], cfg) * label_px if kind == "name_chip" else 0
        chip = g["chip"]
        pad = chip["pad"] * label_px
        side = size / 2                                       # the icon inside a name chip
        w = size if kind == "icon" else (side + chip["gap"] * label_px if icon else 0) + text_w + 2 * pad
        h = size if kind == "icon" else max(label_px, side if icon else 0) + 2 * pad
        end = min(end, stop)
        t0, t1 = start / fps, end / fps
        cams = captions.sample_cameras(camera, t0, t1, fps, cfg["contrast"]["samples"])
        clear = [b for _, b in captions.keep_clear(t0, t1, context["shots"], context["zones"] if g["clear_zones"] else [], context["source"], W, H, place["avoid_margin"], cams)]
        clear += [e["box"] for e in cap_events if e["start_frame"] < end and start < e["end_frame"]]
        clear += [b for a, z, b in head_boxes if a < end and start < z]
        shot = next((s for s in context["shots"] if s["start"] <= t0 < s["end"]), context["shots"][-1])
        M = cams[len(cams) // 2]
        face = view.box_on_screen(shot["face_box"], M, context["source"]) if shot.get("face_box") and M is not None else (captions.to_frame(shot["face_box"], context["source"], W, H) if shot.get("face_box") else None)
        top = None
        if face and shot.get("head_top_y") is not None:
            x0, _, x1, y1 = shot["face_box"]
            top = (view.box_on_screen((x0, shot["head_top_y"], x1, y1), M, context["source"]) if M is not None else captions.to_frame((x0, shot["head_top_y"], x1, y1), context["source"], W, H))[1]
        margin = g["margin"] * H
        safe = [place["safe_side"] * W, place["safe_top"] * H, (1 - place["safe_side"]) * W, (1 - place["safe_bottom"]) * H]
        options = {}
        if face and top is not None:
            cx = (face[0] + face[2]) / 2
            options["above_head"] = [cx - w / 2, top - margin - h, cx + w / 2, top - margin]
            side_left = face[0] - safe[0] > safe[2] - face[2]
            cy = sum(face[1::2]) / 2
            options["beside_face"] = [face[0] - margin - w, cy - h / 2, face[0] - margin, cy + h / 2] if side_left else [face[2] + margin, cy - h / 2, face[2] + margin + w, cy + h / 2]
        right = face is None or face[0] - safe[0] <= safe[2] - face[2]
        options["top_corner"] = [safe[2] - w, safe[1], safe[2], safe[1] + h] if right else [safe[0], safe[1], safe[0] + w, safe[1] + h]
        spot = next(((n, options[n]) for n in g["placement"] if n in options and inside(options[n], safe) and boxes_free(options[n], clear)), None)
        if not spot:
            notes.append(f"pop-in \"{label}\": no free place (above the head, beside the face, top corner)")
            continue
        events.append(dict(type="popin", id=f"popin_{len(events)}", layer="front", kind=kind, label=label if kind == "name_chip" else None, concept=concept, icon=icon, start_frame=start, end_frame=end,
                           box=[round(v, cfg["precision"]) for v in spot[1]], placement=spot[0], label_px=label_px, colour=theme["accent"], text_colour=theme["text_on_light"], chip=chip, motion=preset("popin", personality, r, used, cfg),
                           reason=f"word \"{words[i].text}\" is an object or a name: {kind}"))
        last_start = start
    return events, notes


# ---------- reaction bubbles and comment stacks ----------
def density_cap(section, cfg):
    """How many of a component the edit may carry at the current graphics.density."""
    return section["max_count"][cfg["graphics"]["density"]]


def reaction_candidates(words, tags, cfg):
    """[(word index first, last, text, kind)] in time order, only from the transcript. A run of 1..max_words words that the speaker sets off with a mark
    ("yo,", "no.") and that is not the whole sentence is a text reaction; a 'feeling' object is an emoji reaction (only where emoji are allowed)."""
    rc, marks = cfg["graphics"]["reaction"], tuple(cfg["graphics"]["cutaway"]["split_marks"])
    out = []
    for s in tags["sentences"]:
        idx = list(range(s["start_word"], s["end_word"] + 1))
        runs = word_parts(words, idx, cfg)
        if len(runs) > 1:
            for run in runs:
                text = phrase(words, run)
                if len(run) <= rc["max_words"] and len(text) >= rc["min_chars"] and words[run[-1]].text.endswith(marks):
                    out.append((run[0], run[-1], text, "text"))
        if cfg["graphics"]["popin"]["emoji_allowed"]:
            for o in s["objects"]:
                if rc["emoji_kinds"] and o["kind"] in rc["emoji_kinds"]:
                    out.append((o["i"], o["i"], o["name"], "emoji"))
    return sorted(out)


def place_box(w, h, start, end, fps, cfg, W, H, context, camera, cap_events, head_boxes, placement):
    """(name, box) of the first place in `placement` (above_head, beside_face, top_corner) that is free of faces, zones, captions and headlines, or None. The pop-in rules."""
    g, place = cfg["graphics"]["popin"], cfg["captions"]["place"]
    t0, t1 = start / fps, end / fps
    cams = captions.sample_cameras(camera, t0, t1, fps, cfg["contrast"]["samples"])
    clear = [b for _, b in captions.keep_clear(t0, t1, context["shots"], context["zones"] if g["clear_zones"] else [], context["source"], W, H, place["avoid_margin"], cams)]
    clear += [e["box"] for e in cap_events if e["start_frame"] < end and start < e["end_frame"]]
    clear += [b for a, z, b in head_boxes if a < end and start < z]
    shot = next((s for s in context["shots"] if s["start"] <= t0 < s["end"]), context["shots"][-1])
    M = cams[len(cams) // 2]
    face = view.box_on_screen(shot["face_box"], M, context["source"]) if shot.get("face_box") and M is not None else (captions.to_frame(shot["face_box"], context["source"], W, H) if shot.get("face_box") else None)
    top = None
    if face and shot.get("head_top_y") is not None:
        x0, _, x1, y1 = shot["face_box"]
        top = (view.box_on_screen((x0, shot["head_top_y"], x1, y1), M, context["source"]) if M is not None else captions.to_frame((x0, shot["head_top_y"], x1, y1), context["source"], W, H))[1]
    margin = g["margin"] * H
    safe = [place["safe_side"] * W, place["safe_top"] * H, (1 - place["safe_side"]) * W, (1 - place["safe_bottom"]) * H]
    options = {}
    if face and top is not None:
        cx = (face[0] + face[2]) / 2
        options["above_head"] = [cx - w / 2, top - margin - h, cx + w / 2, top - margin]
        cy = sum(face[1::2]) / 2
        left = face[0] - safe[0] > safe[2] - face[2]
        options["beside_face"] = [face[0] - margin - w, cy - h / 2, face[0] - margin, cy + h / 2] if left else [face[2] + margin, cy - h / 2, face[2] + margin + w, cy + h / 2]
    right = face is None or face[0] - safe[0] <= safe[2] - face[2]
    options["top_corner"] = [safe[2] - w, safe[1], safe[2], safe[1] + h] if right else [safe[0], safe[1], safe[0] + w, safe[1] + h]
    return next(((n, options[n]) for n in placement if n in options and inside(options[n], safe) and boxes_free(options[n], clear)), None)


def plan_reactions(words, tags, theme, cfg, seed, fps, frame, context, camera, cap_events, windows, head_boxes, personality, total):
    """Reaction bubble events: a short pop-in with a word or emoji of the transcript. `windows` = (start, end) frames of scenes, cutouts, headlines AND pop-ins:
    no reaction starts inside one. Few of them (density), far apart (min_gap_s); nothing when the sentence gives nothing usable."""
    g, rc = cfg["graphics"], cfg["graphics"]["reaction"]
    r = rng(seed, "reactions")
    W, H = frame
    place, typo = cfg["captions"]["place"], cfg["captions"]["typography"]
    used, events, notes, last_start = [], [], [], None
    px = pick_range(r, typo["label_px"])
    cap = density_cap(rc, cfg)
    for first, last, text, kind in reaction_candidates(words, tags, cfg):
        label = f"reaction \"{text}\""
        start = round(words[first].start * fps) - g["lead_frames"]
        end = start + round(pick_range(r, rc["stay_s"]) * fps)
        glyph = None
        if kind == "emoji":
            hit = scene_library.search(text, allow_emoji=True)
            if not hit or not hit[0].startswith("emoji:") or hit[1] < g["popin"]["min_icon_score"]:
                notes.append(f"{label}: no emoji fits")
                continue
            glyph = "".join(chr(int(c, rc["hex_base"])) for c in hit[0].split(":", 1)[1].split("_"))
        why = None
        stop = min([a for a, z in windows if start < z and a > start] or [end])
        if len(events) >= cap:
            why = f"density {g['density']} allows {cap}"
        elif any(a <= start < z for a, z in windows):
            why = "a scene, cutout, headline or pop-in is on screen"
        elif stop - start < round(rc["stay_s"][0] * fps):
            why = f"something starts less than {rc['stay_s'][0]} s later"
        elif last_start is not None and start < last_start + round(rc["min_gap_s"] * fps):
            why = f"less than {rc['min_gap_s']} s after the last reaction"
        elif start / fps < rc["first_s"]:
            why = f"inside the first {rc['first_s']} s"
        if why:
            notes.append(f"{label}: {why}")
            continue
        end = min(end, stop, total)
        pad = rc["pad"] * px
        w = (px * rc["glyph_scale"] if glyph else captions.text_em(text, typo["label_weight"], cfg) * px) + 2 * pad
        h = px * (rc["glyph_scale"] if glyph else 1) + 2 * pad
        spot = place_box(w, h, start, end, fps, cfg, W, H, context, camera, cap_events, head_boxes, rc["placement"])
        if not spot:
            notes.append(f"{label}: no free place")
            continue
        events.append(dict(type="reaction", id=f"reaction_{len(events)}", layer="front", kind=kind, label=None if glyph else text, glyph=glyph, start_frame=start, end_frame=end,
                           box=[round(v, cfg["precision"]) for v in spot[1]], placement=spot[0], px=px, radius=rc["radius"], colour=theme[rc["colour_role"]], text_colour=theme[rc["text_role"]],
                           tilt=round(pick_range(r, rc["tilt_deg"]), cfg["precision"]), motion=preset("popin", personality, r, used, cfg),
                           reason=f"\"{text}\" is set off by the speaker: {kind} reaction"))
        last_start = start
    return events, notes


def comment_runs(words, tags, cfg):
    """[(sentence, [runs])] for sentences whose visual type is a comment-like one and that hold enough short runs. Words only from the transcript."""
    cs, c = cfg["graphics"]["comment_stack"], cfg["graphics"]["cutaway"]
    out = []
    for k, s in enumerate(tags["sentences"]):
        if s["visual_type"] not in cs["visual_types"]:
            continue
        runs = [run[:cs["item_max_words"]] for run in word_parts(words, list(range(s["start_word"], s["end_word"] + 1)), cfg)]
        runs = [run for run in runs if len(phrase(words, run)) >= cs["min_chars"]][:cs["max_items"]]
        if len(runs) >= cs["min_items"]:
            out.append((k, runs))
    return out


def plan_comment_stack(words, tags, theme, cfg, seed, fps, frame, windows, personality, total):
    """Comment / notification stack events: cards that arrive one after another on their words, newest at the bottom, in the top band (the caption place stays free)."""
    g, cs = cfg["graphics"], cfg["graphics"]["comment_stack"]
    r = rng(seed, "comment_stack")
    W, H = frame
    place, typo = cfg["captions"]["place"], cfg["captions"]["typography"]
    used, events, notes = [], [], []
    px = pick_range(r, typo["label_px"])
    cap = density_cap(cs, cfg)
    for k, runs in comment_runs(words, tags, cfg):
        label = f"comment stack (sentence {k})"
        start = round(words[runs[0][0]].start * fps) - g["lead_frames"]
        end = min(round(words[runs[-1][-1]].end * fps) + round(cs["hold_s"] * fps), total)
        if len(events) >= cap:
            notes.append(f"{label}: density {g['density']} allows {cap}")
        elif start / fps < cs["first_s"]:
            notes.append(f"{label}: inside the first {cs['first_s']} s")
        elif any(start < z and a < end for a, z in windows):
            notes.append(f"{label}: a scene, cutout, headline or pop-in is there")
        elif events and start < events[-1]["end_frame"] + round(cs["min_gap_s"] * fps):
            notes.append(f"{label}: less than {cs['min_gap_s']} s after the last stack")
        else:
            card_w = min(cs["width"], 1 - 2 * place["safe_side"]) * W
            card_h = px * cs["card_lines"] + 2 * cs["pad"] * px
            x0, y0 = (W - card_w) / 2, place["safe_top"] * H
            if y0 + len(runs) * (card_h + cs["gap"] * px) > cfg["graphics"]["cutaway"]["area"]["bottom"] * H:
                runs = runs[:max(1, int((cfg["graphics"]["cutaway"]["area"]["bottom"] * H - y0) // (card_h + cs["gap"] * px)))]
            if len(runs) < cs["min_items"]:
                notes.append(f"{label}: not enough room for {cs['min_items']} cards")
                continue
            cards = [dict(text=phrase(words, run), at_frame=round(words[run[0]].start * fps) - g["lead_frames"], box=[round(v, cfg["precision"]) for v in (x0, y0 + n * (card_h + cs["gap"] * px), x0 + card_w, y0 + n * (card_h + cs["gap"] * px) + card_h)]) for n, run in enumerate(runs)]
            events.append(dict(type="comment_stack", id=f"comment_stack_{len(events)}", layer="front", start_frame=start, end_frame=end, cards=cards, px=px, radius=cs["radius"], bar_em=cs["bar_em"], side_pad_em=cs["side_pad_em"],
                               colour=theme[cs["colour_role"]], text_colour=theme[cs["text_role"]], bar_colour=theme[cs["bar_role"]], motion=preset("ui_item", personality, r, used, cfg),
                               source=dict(sentence=k), reason=f"sentence {k} is {tags['sentences'][k]['visual_type']}: {len(cards)} short runs become a stack"))
    return events, notes
