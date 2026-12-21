"""Stage 3b + 4: candidates + AI choices + style profile + seed -> plan.json. Every fixed rule is enforced here, after the AI."""
import math
import random

from . import geom, scenes
from .fill_templates import layout_item, layout_caption, text_width
from .rulebook import CLAUSE_END, SENTENCE_END, clean
from .schema import (SCENE_PRESENTATION, CameraCue, Caption, CaptionWord, Choices, CutCue, Dropped, EditorialDecision,
                     EditorialPlan, Item, OverlayCue, Plan, SceneCue, SceneTransitionCue, Segment, Style)


def pick_style(profile, seed):
    """The seed decides everything; each choice has its own random stream, so adding one never changes the others."""
    pick = lambda name, options: random.Random(f"{seed}:{name}").choice(list(options))
    colours = pick("colours", sorted(profile.colour_sets))
    return Style(profile=profile.name, colour_set=colours, colours=profile.colour_sets[colours].model_dump(), fonts=profile.fonts,
                 icon_source=profile.icon_source, speed=profile.speed, animation=pick("animation", profile.animations),
                 layout=pick("layout", profile.layouts), captions=pick("captions", profile.templates["captions"]),
                 transition=pick("transition", profile.templates["transition"]))


def combo(style):
    return [style.profile, style.colour_set, style.animation, style.layout, style.captions]


def make_segments(faces, shots, rules, seed, moods):
    """Each shot gets one smooth camera path."""
    cam, rnd, out = rules["camera"], random.Random(f"{seed}:camera"), []

    def centre(a, b):
        best = [max(f.boxes, key=lambda x: (x[2] - x[0]) * (x[3] - x[1])) for f in faces.frames if a <= f.t < b and f.boxes]
        if not best:
            return 0.5, 0.5
        xs, ys = sorted((b[0] + b[2]) / 2 for b in best), sorted((b[1] + b[3]) / 2 for b in best)
        return round(xs[len(xs) // 2], 4), round(ys[len(ys) // 2], 4)

    for i, s in enumerate(shots.shots):
        cx, cy = centre(s.start, s.end)
        calm=moods.get(i)=="serious"
        out.append(Segment(start=s.start,end=s.end,cx=cx,cy=cy,zoom=1+cam["ease_zoom"],push=cam["push"]*(.35 if calm else 1)))
    return out


def place(kind, t0, t1, faces, segments, rules, layout, wanted=None):
    """First safe box in rule book order -> (box, scale, zone) or None."""
    cfg, p = rules["graphics"][kind], rules["placement"]
    heads = geom.faces_between(faces, segments, t0, t1, rules)
    zones = [wanted] * (wanted is not None) + [z for z in cfg["zones"] if z != wanted]
    if not heads:
        zones = ["graphics"]
    H = rules["frame"]["height"]
    if not heads or any((b[1] + b[3]) / 2 < H / 2 for b in heads):
        zones = [z for z in zones if z != "upper"]  # upper zone only when the face is in the lower half
    for scale in (1.0, p["fallback_scale"]):
        w, h = round(cfg["size"][0] * scale), round(cfg["size"][1] * scale)
        if kind=="icon_pop" and w<rules["text"]["min_card_width"]: continue
        for name in zones:
            x0, y0, x1, y1 = geom.zone(rules, name)
            x0, y0, x1, y1 = x0 + p["inset_px"], y0 + p["inset_px"], x1 - p["inset_px"], y1 - p["inset_px"]
            xs = {"left": x0, "center": (x0 + x1 - w) // 2, "right": x1 - w}
            order = [xs.pop(layout)] + sorted(xs.values())
            middle = (y0 + y1 - h) / 2
            for x in order:  # keep the layout's side if any height works there
                for y in sorted(range(y0, y1 - h + 1, p["step_px"]), key=lambda v: abs(v - middle)):
                    box = [x, y, x + w, y + h]
                    if not any(geom.intersects(box, b) for b in heads):
                        return box, scale, name
    return None


def place_back(item, faces, segments, style, rules):
    """Put a title behind the person, as low as every line stays readable: first with the chosen line breaks, then on one line.
    Sets the box and the lines and returns True, or returns False when the title belongs in front."""
    cfg = rules["back_layer"]
    span = item.start, item.end, rules
    heads = geom.faces_between(faces, segments, *span, "back")
    if not heads: return False
    w, h = cfg["size"][item.kind]
    x0, y0, x1, y1 = geom.zone(rules, cfg["zone"])
    x, highest = (x0 + x1 - w) // 2, y0 + rules["placement"]["inset_px"]
    top = sorted(b[1] for b in heads)[len(heads) // 2]
    if max(b[2] - b[0] for b in heads) > .88 * w: return False
    item.box = (x, highest, x + w, highest + h)
    if not select_copy(item, style, rules): return False
    hair = geom.faces_by_frame(faces, segments, *span)
    broken = item.data["lines"]
    for lines in [broken] + [[" ".join(broken)]] * (len(broken) > 1):
        item.data["lines"] = lines
        item.box = (x, highest, x + w, highest + h)
        d = layout_item(item, style, rules)
        if d["min_px"] < rules["text"]["title_min"]: continue
        px, tall = d["px"], math.ceil(len(lines) * d["px"] / .91)
        half = [text_width(line, style.fonts) * px * d["squish"] / 2 for line in lines]
        lowest = round(max(highest, min(y1 - tall - 18, top - tall * .68)))
        if top > lowest + tall: continue  # the head is far below, so there is nothing to be behind of
        for y in [*range(lowest, highest, -rules["placement"]["step_px"]), highest]:
            box, middle = [x, y, x + w, y + tall], x + w / 2
            if all(geom.hidden_share(middle - r, a, middle + r, b, hair) <= cfg["plan_line_hidden"] for r, (a, b) in zip(half, geom.title_bands(box, lines, px))):
                item.box = tuple(box)
                return True
    return False


def group_captions(timing, rules, duration):
    cfg, words = rules["captions"], [w for w in timing.words if w.start < duration]
    runs, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not nxt or SENTENCE_END.search(w.text) or nxt.start - w.end > cfg["pause_break_s"] or (len(cur) >= 3 and CLAUSE_END.search(w.text)):
            runs.append(cur)
            cur = []
    groups = []
    for run in runs:  # even groups: 5 words become 3 + 2, never 4 + 1
        n = -(-len(run) // cfg["max_words"])
        cut = [round(k * len(run) / n) for k in range(n + 1)]
        groups += [run[a:b] for a, b in zip(cut, cut[1:])]
    out = []
    for k, g in enumerate(groups):
        limit = groups[k + 1][0].start if k + 1 < len(groups) else duration
        end = min(max(g[-1].end + cfg["hold_s"], g[0].start + 0.3), limit, duration)
        if end - g[0].start > 0.02:
            out.append(Caption(start=round(g[0].start, 3), end=round(end, 3), words=[
                CaptionWord(text=w.text, start=round(w.start, 3), end=round(min(w.end, end), 3)) for w in g]))
    return out


def allowed_templates(kind, data, profile):
    names = list(profile.templates[kind])
    if kind == "stat_card":
        if data.get("percent") is None:
            names = [n for n in names if n != "ring"]
        if not data.get("label"):
            names = [n for n in names if n != "split_accent"]
    return names


def schedule_cuts(segments, cands, requests, rules, style, duration, decisions, dropped):
    length = rules["graphics"]["transition"]["duration"]
    gap = max(length, rules["editorial"]["cut_gap_s"])
    first, last = rules["density"]["no_graphics_first_s"], rules["density"]["no_graphics_last_s"]
    by_shot = {e.shot: e for e in requests if isinstance(e, CutCue)}
    times = []
    cuts = {c.data["shot"] for c in cands.candidates if c.kind == "transition"}
    for shot in sorted(cuts | by_shot.keys(), key=lambda i: (i not in by_shot, i)):
        event = by_shot.get(shot)
        seg = segments[shot]
        preset = event.preset if event else style.transition
        reason = ""
        if preset == "cut":
            decisions[event.id] = EditorialDecision(event=event, status="applied", reason="plain source cut", start=seg.start)
            continue
        if seg.start < first or seg.start + length > min(seg.end, duration - last) + 1e-6:
            reason = "transition exceeds the shot or clip timing limits"
        elif any(abs(t - seg.start) < gap - 1e-6 for t in times):
            reason = "transition is too close to another cut effect"
        if reason:
            dropped.append(Dropped(what=f"transition_{shot}", t=seg.start, reason=reason))
        else:
            seg.transition = preset
            times.append(seg.start)
        if event:
            decisions[event.id] = EditorialDecision(event=event, status="dropped" if reason else "applied",
                reason=reason or "source cut effect", start=seg.start, end=None if reason else round(seg.start + length, 6))


def crop_is_safe(seg, start, amount, faces, rules):
    length = rules["camera"]["punch_s"]
    limit = rules["editorial"]["max_extra_face_crop"]
    width, height = rules["frame"]["width"], rules["frame"]["height"]
    test = seg.model_copy(update={"punches": [*seg.punches, (start, amount)]})

    def visible(box):
        x0, y0, x1, y1 = box
        w, h = max(0, min(width, x1) - max(0, x0)), max(0, min(height, y1) - max(0, y0))
        return w * h / ((x1 - x0) * (y1 - y0))

    for f in faces.frames:
        if f.t < start:
            continue
        if f.t >= start + length:
            break
        for box in f.boxes:
            before = geom.to_output(box, seg, f.t, faces.width, faces.height, rules)
            after = geom.to_output(box, test, f.t, faces.width, faces.height, rules)
            if visible(before) - visible(after) > limit:
                return False
    return True


def schedule_camera(timing, faces, segments, cands, choices, requests, rules, duration, decisions):
    cam = rules["camera"]
    length, fps = cam["punch_s"], rules["frame"]["fps"]
    peaks = []
    cut_end = rules["graphics"]["transition"]["duration"]

    def add(word, amount, exact):
        peak = round(word.start * fps) / fps if exact else word.start + length / 2
        start = peak - length / 2 if exact else word.start
        seg = geom.segment_at(segments, peak)
        end = start + length
        reason = ""
        if not cam["punch_in"]:
            reason = "punch-ins are disabled"
        elif start < seg.start + cam["ease_s"] - 1e-6 or end > min(seg.end, duration) + 1e-6:
            reason = "the punch would cross a shot or clip boundary or its camera settle time"
        elif seg.transition and start < seg.start + cut_end - 1e-6:
            reason = "the punch would overlap a cut effect"
        elif choices.shot_moods.get(segments.index(seg)) == "serious":
            reason = "serious shot calls for calm framing"
        elif any(abs(t - peak) < max(length, cam["min_rest_s"]) - 1e-6 for t in peaks):
            reason = "camera cooldown"
        elif not crop_is_safe(seg, start, amount, faces, rules):
            reason = "the punch would crop too much of a face"
        if not reason:
            seg.punches.append((start, amount))
            peaks.append(peak)
        return start, peak, end, reason

    explicit = {e.word: e for e in requests if isinstance(e, CameraCue)}
    for word_id, event in sorted(explicit.items()):
        start, peak, end, reason = add(timing.words[word_id], cam["punch"][int(event.intensity == "strong")], True)
        decisions[event.id] = EditorialDecision(event=event, status="dropped" if reason else "applied",
            reason=reason or "peak aligned to the requested word", start=None if reason else round(start, 6),
            peak=None if reason else round(peak, 6), end=None if reason else round(end, 6))

    triggers = {c.data["word"].casefold() for c in cands.candidates if c.kind == "icon_pop"}
    for i, word in enumerate(timing.words):
        if word.start >= duration:
            break
        if not cam["punch_in"] or i in explicit:
            continue
        token = word.text.strip(".,!?").casefold()
        numeric = any(char.isdigit() for char in token)
        if token in triggers or numeric or SENTENCE_END.search(word.text):
            add(word, cam["punch"][int(numeric)], False)
    for seg in segments:
        seg.punches.sort()


def preview_scenes(timing, requests, rules, duration, decisions):
    fps = rules["frame"]["fps"]
    cfg = rules["editorial"]
    windows = []
    for event in sorted((e for e in requests if isinstance(e, SceneCue)), key=lambda e: e.window.first):
        first, last = timing.words[event.window.first], timing.words[event.window.last]
        start = math.ceil(first.start * fps - 1e-6) / fps
        end = min(duration, math.ceil(last.end * fps - 1e-6) / fps)
        reason = ""
        if not cfg["scene_min_s"] <= round(end - start, 6) <= cfg["scene_max_s"]:
            reason = "scene duration is outside the allowed range"
        elif timing.words[event.quote.last].end > end + 1e-6:
            reason = "scene quote would be cut off"
        elif any(start < b + cfg["scene_gap_s"] and a < end + cfg["scene_gap_s"] for a, b in windows):
            reason = "scene overlaps or is too close to another scene"
        if not reason:
            windows.append((start, end))
        decisions[event.id] = EditorialDecision(event=event, status="dropped" if reason else "pending",
            reason=reason or "awaiting the scene renderer", start=round(start, 6), end=round(end, 6),
            presentation=SCENE_PRESENTATION[event.template],
            text=clean(" ".join(w.text for w in timing.words[event.quote.first:event.quote.last + 1])))
    for event in (e for e in requests if isinstance(e, SceneTransitionCue)):
        parent = decisions[event.scene]
        at = parent.start if event.edge == "entry" else parent.end
        valid = parent.status == "pending"
        decisions[event.id] = EditorialDecision(event=event, status="pending" if valid else "dropped",
            reason="awaiting the scene renderer" if valid else "parent scene was dropped", start=at)


def build(timing, faces, shots, cands, choices, rules, profile, seed, duration=None, back=()):
    return build_editorial(timing, faces, shots, cands, choices, rules, profile, seed, duration, back)[0]


def place_captions(timing, plan, faces, rules):
    plan.warnings = [w for w in plan.warnings if not w.startswith("captions at ")]
    placed = []
    for cap in group_captions(timing, rules, plan.duration):
        heads = geom.faces_between(faces, plan.segments, cap.start, cap.end, rules)
        blocked = heads + [it.box for it in plan.items if scenes.overlaps(cap.start, cap.end, it.start, it.end)]
        for scene in plan.scenes:
            if scenes.overlaps(cap.start, cap.end, scene.start_frame / plan.fps, scene.end_frame / plan.fps):
                blocked.append(scene.content_box if scene.fullscreen else scene.box)
        for name in ("captions", "upper", "free", "graphics"):
            box = geom.zone(rules, name)
            if not any(geom.intersects(box, b) for b in blocked):
                cap.box = box
                placed.append(cap)
                break
        if not cap.box:
            plan.warnings.append(f"captions at {cap.start}: no safe zone, review required")
    plan.captions = placed


def compile_scenes(plan, editorial, timing, faces, rules):
    plan.scenes = scenes.activate(plan, editorial, timing, faces, rules)
    plan.version = 2 if plan.scenes else 1
    place_captions(timing, plan, faces, rules)
    editorial.warnings = plan.warnings
    return Plan.model_validate(plan.model_dump())


def build_editorial(timing, faces, shots, cands, choices, rules, profile, seed, duration=None, back=()):
    choices = choices or Choices()
    requests = getattr(choices, "events", ())
    overlays = {e.candidate: e for e in requests if isinstance(e, OverlayCue)}
    decisions = {}
    back, warnings = {*back, *rules["back_layer"]["kinds"]}, cands.warnings + choices.warnings
    duration = min(duration or faces.duration, faces.duration)
    d, dropped = rules["density"], list(cands.dropped)
    style = pick_style(profile, seed)
    segments = make_segments(faces, shots, rules, seed, choices.shot_moods)
    schedule_cuts(segments, cands, requests, rules, style, duration, decisions, dropped)
    schedule_camera(timing, faces, segments, cands, choices, requests, rules, duration, decisions)
    preview_scenes(timing, requests, rules, duration, decisions)
    by_id = {c.id: c for c in choices.candidates}
    rnd = random.Random(f"{seed}:templates")

    def drop(c, reason):
        dropped.append(Dropped(what=f"{c.id} ({c.trigger})", t=c.start, reason=reason))
        event = overlays.get(c.id)
        if event:
            decisions[event.id] = EditorialDecision(event=event, status="dropped", reason=reason)

    used=set()
    taken, items = [], []  # taken: (start, end, kind)
    for c in sorted((c for c in cands.candidates if c.kind != "transition"),
                    key=lambda c: (-rules["graphics"][c.kind]["priority"], c.start)):
        choice, data = by_id.get(c.id), dict(c.data)
        if c.kind == "hook_title" and getattr(choices, "decline_hook", False):
            drop(c, "director declined the hook")
            continue
        if choice and not choice.keep:
            drop(c, f"removed by the AI: {choice.reason}")
            continue
        idea=c.idea if c.idea>=0 else None
        if c.kind=="hook_title" and choices.hook_line is not None:
            at=cands.hook_lines[choices.hook_line].start
            idea=next((v.idea for v in cands.candidates if v.kind=="keyword_text" and abs(v.start-at)<.2),idea)
        data["idea"]=idea
        if idea is not None and idea in used:
            drop(c,"one visual per idea")
            continue
        if c.kind=="keyword_text" and choice is None and sum(1 for word in c.context.lower().split() if word.strip(",") in {"like","um","uh","basically","matlab","actually"})>=2:
            drop(c,"conversational setup, preserve expression")
            continue
        if c.kind == "icon_pop" and profile.icon_source == "none":
            drop(c, f"the {profile.name} style has no icons")
            continue
        event = overlays.get(c.id)
        at = c.start
        if event and event.anchor_word is not None:
            fps = rules["frame"]["fps"]
            at = round(timing.words[event.anchor_word].start * fps) / fps
        start = max(at, d["no_graphics_first_s"])
        end = min(start + c.duration, duration - d["no_graphics_last_s"])
        if end - start < d["min_on_screen_s"]:
            drop(c, "too close to the start or end of the video")
            continue
        clash = next((k for a, b, k in taken if start < b + d["min_gap_s"] - 1e-6 and a < end + d["min_gap_s"] - 1e-6), None)
        if clash:
            drop(c, f"less than {d['min_gap_s']} s from a {clash}")
            continue
        starts = sorted([a for a, _, _ in taken] + [start])
        if any(sum(x <= s < x + d["window_s"] for s in starts) > d["max_in_window"] for x in starts):
            drop(c, f"more than {d['max_in_window']} graphics in {d['window_s']:.0f} s")
            continue
        if c.kind == "icon_pop" and any(k == "icon_pop" and abs(a - start) < d["icon_gap_s"] for a, _, k in taken):
            drop(c, f"another icon within {d['icon_gap_s']} s")
            continue
        if c.kind == "hook_title":
            line = cands.hook_lines[choices.hook_line or 0]
            data.update(text=line.text, lines=line.lines)
        if c.kind in ("hook_title","keyword_text","icon_pop"):
            source=data.get("text") or c.context
            phrase=choice.phrase if choice and choice.phrase else ""
            data["source"]=source
            data["selected"]=phrase
        if idea is not None: used.add(idea)
        items.append((c, choice, data, start, end))
        taken.append((start, end, c.kind))

    # Placement uses the final camera geometry shared with the compositor and mask.
    placed, last = [], None
    for c, choice, data, start, end in sorted(items, key=lambda x: x[3]):
        def make(layer, box, scale, position):
            return Item(id=c.id, kind=c.kind, layer=layer, start=round(start, 3), end=round(end, 3), box=box, scale=scale, position=position,
                        template="", animation=style.animation, data=dict(data))

        layer = "back"
        item = make(layer, [0, 0, 1, 1], 1., rules["back_layer"]["zone"])
        if not (c.kind in back and c.kind in ("hook_title","keyword_text") and place_back(item, faces, segments, style, rules)):
            layer = "front"
            if c.kind in back:
                warnings.append(f"{c.id}: no readable place behind the person, so it is in front")
            spot = place(c.kind, start, end, faces, segments, rules, style.layout, choice.position if choice else None)
            if not spot:
                drop(c, "no place that keeps the face free")
                continue
            item = make(layer, *spot)
            if c.kind in ("hook_title","keyword_text","icon_pop") and not select_copy(item,style,rules):
                drop(c,"no safe phrase fits at minimum type size")
                continue
        size = lambda name: layout_item(item.model_copy(update=dict(template=name)), style, rules)["min_px"]
        options = allowed_templates(c.kind, data, profile)
        if layer == "back":
            options = [rules["back_layer"]["template"].get(c.kind)] if c.kind in rules["back_layer"]["template"] else options
        names = [n for n in options if (size(n) or 999) >= rules["text"]["min_font_px"]]
        if not names:
            drop(c, "the text would be too small to read")
            continue
        fresh = [n for n in names if (c.kind, n) != last] or names
        template = choice.template if choice and choice.template in fresh else rnd.choice(fresh)
        if (c.kind, template) == last and len(options)>1:
            drop(c, "would repeat the same template twice in a row")
            continue
        last = (c.kind, template)
        shot = next((i for i, s in enumerate(shots.shots) if s.start <= start < s.end), 0)
        calm = choices.shot_moods.get(shot) == "serious" and "smooth" in profile.animations
        item.template = template
        item.animation = choice.animation if choice and choice.animation in profile.animations else "smooth" if calm else style.animation
        placed.append(item)
        event = overlays.get(c.id)
        if event:
            adjusted = (event.template and event.template != item.template or event.position and event.position != item.position
                        or event.quote and item.data.get("text", "").casefold() != choice.phrase.casefold())
            decisions[event.id] = EditorialDecision(event=event, status="applied",
                reason="adjusted for placement, template or copy rules" if adjusted else "placed",
                start=item.start, end=item.end, text=item.data.get("text"))

    plan = Plan(seed=seed, width=rules["frame"]["width"], height=rules["frame"]["height"], fps=rules["frame"]["fps"], duration=round(duration, 3),
                style=style, segments=segments, items=placed, captions=[], choices=choices,
                dropped=sorted(dropped, key=lambda x: x.t), warnings=warnings)
    editorial = EditorialPlan(seed=seed, duration=plan.duration, fps=plan.fps, source=choices.source,
                             decisions=[decisions[e.id] for e in requests], warnings=warnings)
    return compile_scenes(plan, editorial, timing, faces, rules), editorial

def select_copy(it,style,rules):
    from .rulebook import clean,norm
    cfg=rules["text"]
    d=it.data
    card=it.kind=="icon_pop"
    words=d["source"].split()
    neg={"never","not","no","don't","don’t","nahi","nahin","नहीं","can't","won't"}
    weak=set("i it a the is in for if to and but then of so that this like with where at my me i'm you're".split())
    options=[]
    for i in range(len(words)):
        for n in range(2,1+(5 if card else 4)):
            chunk=words[i:i+n]
            if len(chunk)!=n:continue
            keys=[norm(x) for x in chunk]
            if card and norm(d["word"]) not in keys:continue
            if any(norm(x) in neg for x in words[max(0,i-2):i]) or keys[-1] in neg:continue
            if it.kind=="hook_title" and any(norm(x) in neg for x in words) and not neg.intersection(keys):continue
            if not d["selected"]:
                if keys[-1] in weak.union({"than","actually","all","when","then","until","because","has","have","only","going","more","very","just","about","do","make","get","take","feel","are","or","on","from","who","what","which","your","their","too","every"}):continue
                if keys[0] in {"all","do","than","and","but","until","because","actually","literally","when","about","that","who","then","you're","of","where","a","the","so","like","i"}:continue
                if it.kind=="keyword_text" and any(x in {"who's","actually","literally","that's","i'm","you're","what's","like","guy"} for x in keys):continue
            phrase=clean(" ".join(chunk))
            if not phrase:continue
            text=phrase if card else phrase.upper()
            choices=[[text]]+[[ " ".join(text.split()[:j])," ".join(text.split()[j:])] for j in range(1,n)]
            lines=min(choices,key=lambda ls:max(text_width(l,style.fonts) for l in ls)+.8*len(ls))
            old=dict(d)
            d.update(text=phrase,lines=lines)
            result=layout_item(it,style,rules)
            d.clear();d.update(old)
            if result["min_px"]<cfg["label_min" if card else "title_min"]:continue
            score=(100 if phrase.casefold()==d["selected"].casefold() else 0)+sum(min(7,len(x)) if x not in weak else -5 for x in keys)-abs(3-n)*3
            if keys[0] in {"take","make","feel","start","stop","get","look","pain"}:score+=8
            if keys[0] in {"be","is","has","are","in","for","to","my","your"}:score-=8
            options.append((score,-i,phrase,lines))
    if not options:return False
    _,_,d["text"],d["lines"]=max(options)
    return True
