"""Resolve transcript-grounded scenes into a dedicated video layer."""
import math
from itertools import combinations

from . import geom
from .fill_templates import text_width
from .rulebook import clean
from .schema import CaptionWord, RenderScene, SceneCue, SceneTransitionCue


def overlaps(start, end, other_start, other_end):
    return start < other_end - 1e-6 and other_start < end - 1e-6


def scene_boxes(event, plan, faces, rules, start, end):
    w, h = plan.width, plan.height
    if event.template == "mirror_illustration":
        box = (0, 0, w, h)
        return box, (round(.12 * w), round(.50 * h), round(.88 * w), round(.665 * h))

    blocked = geom.faces_between(faces, plan.segments, start, end, rules)
    blocked += [i.box for i in plan.items if overlaps(start, end, i.start, i.end)]
    width, height = round(w * .80), round(h * .124)
    for zone in ("graphics", "free", "upper"):
        x0, y0, x1, y1 = geom.zone(rules, zone)
        left, mid = round((x0 + x1 - width) / 2), round((y0 + y1 - height) / 2)
        ys = range(y0 + 8, y1 - height - 7, rules["placement"]["step_px"])
        for top in sorted(ys, key=lambda y: abs(y - mid)):
            box = (left, top, left + width, top + height)
            if not any(geom.intersects(box, rect) for rect in blocked):
                content = (left + round(.155 * width), top + round(.12 * height),
                           left + round(.94 * width), top + round(.88 * height))
                return box, content
    return None


def fit_quote(words, box, fonts, minimum, preferred):
    widths = [text_width(word.text, fonts) for word in words]
    w, h = box[2] - box[0], box[3] - box[1]
    best = 0, []
    for count in range(1, min(3, len(words)) + 1):
        for breaks in combinations(range(1, len(words)), count - 1):
            spans = list(zip((0, *breaks), (*breaks, len(words))))
            widest = max(sum(widths[a:b]) + .27 * (b - a - 1) for a, b in spans)
            px = math.floor(min(preferred, w / (1.04 * max(.01, widest)), h / (1.12 * count)))
            if px > best[0]:
                best = px, [words[a:b] for a, b in spans]
        if best[0] == preferred:
            break
    return best if best[0] >= minimum else None


def activate(plan, editorial, timing, faces, rules):
    """Use Phase 1's resolved windows, then apply placement, typography and transition checks."""
    fps = plan.fps
    results = []
    for decision in sorted((d for d in editorial.decisions if isinstance(d.event, SceneCue) and d.status == "pending"),
                           key=lambda d: d.event.window.first):
        event = decision.event
        if (decision.start is None or decision.end is None or event.window.last >= len(timing.words)
                or not event.window.contains(event.quote.first) or not event.window.contains(event.quote.last)
                or event.quote.last - event.quote.first + 1 > 12):
            raise ValueError(f"{event.id}: invalid scene window or transcript span")
        first, last = timing.words[event.window.first], timing.words[event.window.last]
        start_frame, end_frame = round(decision.start * fps), round(decision.end * fps)
        if (start_frame != math.ceil(first.start * fps - 1e-6)
                or end_frame != min(round(plan.duration * fps), math.ceil(last.end * fps - 1e-6))):
            raise ValueError(f"{event.id}: scene timing disagrees with the supplied transcript")
        transcript = timing.words[event.quote.first:event.quote.last + 1]
        if clean(" ".join(w.text for w in transcript)) != decision.text:
            raise ValueError(f"{event.id}: scene copy disagrees with the supplied transcript")
        start, end = start_frame / fps, end_frame / fps
        if event.template == "mirror_illustration" and any(overlaps(start, end, i.start, i.end) for i in plan.items):
            decision.status, decision.reason = "dropped", "fullscreen scene overlaps an existing overlay"
            continue
        boxes = scene_boxes(event, plan, faces, rules, start, end)
        if boxes is None:
            decision.status, decision.reason = "dropped", "no safe space for the UI mockup"
            continue
        box, content = boxes
        words = [CaptionWord(text=clean(w.text) or w.text, start=w.start, end=w.end) for w in transcript]
        minimum = rules["text"]["min_font_px"]
        fit = fit_quote(words, content, plan.style.fonts, minimum,
                        round(plan.height * (.051 if event.template == "mirror_illustration" else .029)))
        if fit is None:
            decision.status, decision.reason = "dropped", "scene quote does not fit at the minimum type size"
            continue
        px, lines = fit
        results.append(RenderScene(id=event.id, template=event.template, box=box, content_box=content,
                                   start_frame=start_frame, end_frame=end_frame, font_px=px, lines=lines))
        decision.status, decision.reason = "applied", "scene placed and quote fitted"

    by_id = {scene.id: scene for scene in results}
    for decision in (d for d in editorial.decisions if isinstance(d.event, SceneTransitionCue) and d.status == "pending"):
        event = decision.event
        scene = by_id.get(event.scene)
        if scene is None:
            decision.status, decision.reason = "dropped", "parent scene could not be placed"
            continue
        span = scene.end_frame - scene.start_frame
        frames = min(round(rules["editorial"]["scene_wipe_s"] * fps), span // 4) if event.preset == "wipe" else 0
        if event.edge == "entry":
            scene.entry_frames = frames
            start, end = scene.start_frame, scene.start_frame + frames
        else:
            scene.exit_frames = frames
            start, end = scene.end_frame - frames, scene.end_frame
        decision.start, decision.end = round(start / fps, 6), round(end / fps, 6)
        decision.status, decision.reason = "applied", "scene wipe" if frames else "plain scene cut"
    return results
