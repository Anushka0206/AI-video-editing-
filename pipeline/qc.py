"""Stage 8: automatic checks on the real output files + a contact sheet for the human reviewer."""
import cv2
import numpy as np

from . import geom, media
from .schema import QCReport


def audio_packets(path):
    text = media.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-c", "copy", "-f", "framemd5", "-"]).decode()
    return [line.rsplit(",", 1)[1].strip() for line in text.splitlines() if line and not line.startswith("#")]


def check_stream(final, video, plan, rules, fails):
    out, src = media.probe(final), media.probe(video)
    v, a = out["video"], out["audio"]
    num, den = map(int, v["r_frame_rate"].split("/"))
    if (out["width"], out["height"]) != (plan.width, plan.height):
        fails.append(f"size is {out['width']}x{out['height']}")
    if abs(num / den - plan.fps) > 0.01:
        fails.append(f"frame rate is {num / den:.2f}")
    if (v["codec_name"], v["pix_fmt"]) != ("h264", "yuv420p"):
        fails.append(f"video format is {v['codec_name']}/{v['pix_fmt']}")
    if abs(out["duration"] - plan.duration) > rules["qc"]["duration_tolerance_s"]:
        fails.append(f"duration is {out['duration']:.2f} s, the plan says {plan.duration:.2f} s")
    audio = "source has no audio"
    if src["audio"] and not a:
        fails.append("the audio is missing")
        audio = "missing"
    elif a and src["audio"]["codec_name"] == "aac":
        mine, original = audio_packets(final), audio_packets(video)
        same = bool(mine) and mine == original[:len(mine)]
        audio = "identical to the source" if same else "changed"
        if not same:
            fails.append("the audio is not identical to the source")
    elif a:
        audio = f"converted from {src['audio']['codec_name']} to aac"
    return dict(duration=round(out["duration"], 2), audio=audio)


def back_lines(plan, sizes):
    """(item, text, (top, bottom), measurements) for every text line behind the person. Titles are measured line by line:
    an average over the whole title hides one unreadable line."""
    out = []
    for it in (i for i in plan.items if i.layer == "back"):
        text = it.data.get("lines") or []
        if text and sizes.get(it.id):
            out += [(it, t, band, []) for t, band in zip(text, geom.title_bands(it.box, text, sizes[it.id]))]
        else:
            out.append((it, it.kind, (it.box[1], it.box[3]), []))
    return out


def scan_layer(graphics, plan, faces, rules, fails, layer="front", mask=None, sizes=None):
    """Look at the pixels that were really drawn, on every frame: unsafe zones, side margins and faces must stay empty.
    Back layer: also measure how much of every text line the person hides."""
    q = rules["qc"]
    w = q["scan_width_px"]
    k = w / plan.width
    h = round(plan.height * k)
    unsafe = np.zeros((h, w), bool)
    for name in ("top_unsafe", "bottom_unsafe"):
        a, b = rules["zones"][name]
        unsafe[round(a * h):round(b * h)] = True
    m = round(rules["side_margin"] * w)
    unsafe[:, :m] = unsafe[:, w - m:] = True
    bad_zone, bad_face, drawn, count = [], [], 0, 0
    lines = back_lines(plan, sizes or {}) if mask else []
    person = media.frames(mask, plan.fps, w, h, "gray") if mask else None
    for i, alpha in enumerate(media.frames(graphics, plan.fps, w, h, "gray", filters="alphaextract,")):
        count, t = i + 1, i / plan.fps
        ink = alpha > q["alpha_threshold"]
        body = next(person) if person else None
        if not ink.any():
            continue
        drawn += 1
        if body is not None:
            for it, _, (a, b), seen in lines:
                part = slice(round(a * k), round(b * k))
                if it.start <= t < it.end and ink[part].any():
                    seen.append((int(ink[part].sum()), float((ink[part] & (body[part] > 127)).sum() / ink[part].sum())))
        if (ink & unsafe).sum() > q["max_bad_pixels"]:
            bad_zone.append(t)
        f = faces.frames[min(i, len(faces.frames) - 1)]
        seg = geom.segment_at(plan.segments, f.t)
        for b in (f.boxes if layer=="front" else []):
            x0, y0, x1, y1 = (max(0, round(v * k)) for v in geom.pad_face(geom.to_output(b, seg, f.t, faces.width, faces.height, rules), rules, layer))
            if ink[y0:y1, x0:x1].sum() > q["max_bad_pixels"]:
                bad_face.append(t)
                break
    if bad_zone:
        fails.append(f"{layer} graphics in an unsafe zone on {len(bad_zone)} frames, first at {bad_zone[0]:.2f} s")
    if bad_face:
        fails.append(f"{layer} graphics over the padded face on {len(bad_face)} frames, first at {bad_face[0]:.2f} s")
    mine = [i for i in plan.items if i.layer == layer]
    need = plan.duration if layer == "front" else max(i.end for i in mine)
    if count < need * plan.fps - 2:
        fails.append(f"the {layer} layer has {count} frames, expected {need * plan.fps:.0f}")
    if not drawn and (mine or (layer == "front" and plan.captions)):
        fails.append(f"the {layer} layer is empty")
    out = dict(frames_scanned=count, frames_with_graphics=drawn, unsafe_zone_frames=len(bad_zone), face_overlap_frames=len(bad_face))
    for it, text, _, seen in lines:
        if not seen:
            continue
        full = 0.8 * max(n for n, _ in seen)  # ignore the frames where the line is still coming in or going out
        worst = max(x for n, x in seen if n > full)
        out.setdefault("hidden_by_person", {}).setdefault(it.id, {})[text] = round(worst, 3)
        if worst > rules["back_layer"]["max_line_hidden"]:
            fails.append(f"{it.id}: the person hides {worst:.0%} of the line \"{text}\", so it is hard to read")
    return out


def recheck_faces(final, plan, rules, fails, sheet):
    """Find the face again in the finished video (independent of faces.json) and draw the review sheet."""
    import mediapipe as mp
    times = [(it.id, (it.start + it.end) / 2, it.box if it.layer == "front" else None) for it in plan.items]
    zone = geom.zone(rules, "captions")
    spare = max(0, rules["qc"]["recheck_frames"] - len(times))
    step = max(1, -(-len(plan.captions) // spare)) if spare else len(plan.captions) + 1
    times += [("captions", (c.start + c.end) / 2, zone) for c in plan.captions[::step]]
    times += [(f"cut {s.transition}", s.start + 0.07, None) for s in plan.segments if s.transition]
    for scene in plan.scenes:
        times.append((scene.id, (scene.start_frame + scene.end_frame) / (2 * plan.fps), None))
        if scene.entry_frames > 1:
            times.append((f"{scene.id} entry", (scene.start_frame + scene.entry_frames / 2) / plan.fps, None))
        if scene.exit_frames > 1:
            times.append((f"{scene.id} exit", (scene.end_frame - scene.exit_frames / 2) / plan.fps, None))
    cap, tiles, faces_found = cv2.VideoCapture(str(final)), [], 0
    with mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=rules["face"]["min_confidence"]) as det:
        for name, t, box in sorted(times, key=lambda x: x[1]):
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * plan.fps))
            ok, frame = cap.read()
            if not ok or frame.mean() < 4:
                fails.append(f"{name} at {t:.1f} s: the frame is black or unreadable")
                continue
            view = frame.copy()
            if box:
                cv2.rectangle(view, tuple(map(int, box[:2])), tuple(map(int, box[2:])), (80, 255, 80), 3)
            for d in det.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).detections or []:
                r, faces_found = d.location_data.relative_bounding_box, faces_found + 1
                face = [r.xmin * plan.width, r.ymin * plan.height, (r.xmin + r.width) * plan.width, (r.ymin + r.height) * plan.height]
                cv2.rectangle(view, tuple(map(int, face[:2])), tuple(map(int, face[2:])), (0, 160, 255), 3)
                if box and geom.intersects(box, face):
                    fails.append(f"{name} at {t:.1f} s touches a face in the finished video")
            cv2.putText(view, f"{t:.1f}s {name}", (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (0, 0, 0), 12)
            cv2.putText(view, f"{t:.1f}s {name}", (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (255, 255, 255), 4)
            tiles.append(cv2.resize(view, (324, 576), interpolation=cv2.INTER_AREA))
    cap.release()
    if tiles:
        tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % 6)
        rows = [np.hstack(tiles[i:i + 6]) for i in range(0, len(tiles), 6)]
        cv2.imencode(".jpg", np.vstack(rows))[1].tofile(str(sheet))
    return dict(frames_rechecked=len(times), faces_found=faces_found)


def scan_scenes(graphics, plan, faces, rules, fails):
    """Verify scene alpha against its planned rectangle and wipe on every rendered frame."""
    q = rules["qc"]
    w = q["scan_width_px"]
    scale = w / plan.width
    h = round(plan.height * scale)
    limit = q["max_bad_pixels"]
    active = iter(plan.scenes)
    scene = next(active, None)
    frames = coverage = leaking = faces_hit = 0
    unsafe = np.zeros((h, w), bool)
    for name in ("top_unsafe", "bottom_unsafe"):
        a, b = rules["zones"][name]
        unsafe[round(a * h):round(b * h)] = True
    margin = round(rules["side_margin"] * w)
    unsafe[:, :margin] = unsafe[:, w - margin:] = True
    for s in plan.scenes:
        x, y, r, b = (round(v * scale) for v in s.content_box)
        if unsafe[y:b, x:r].any():
            fails.append(f"{s.id}: scene text is outside the safe area")
    for i, alpha in enumerate(media.frames(graphics, plan.fps, w, h, "gray", filters="alphaextract,")):
        frames = i + 1
        while scene and i >= scene.end_frame:
            scene = next(active, None)
        ink = alpha > q["alpha_threshold"]
        if scene is None or i < scene.start_frame:
            leaking += bool(ink.sum() > limit)
            continue
        left, top, right, bottom = (round(v * scale) for v in scene.box)
        width = right - left
        elapsed, remaining = i - scene.start_frame, scene.end_frame - i
        if elapsed < scene.entry_frames:
            right = left + round(width * elapsed / scene.entry_frames)
        if remaining < scene.exit_frames:
            left = right - round(width * remaining / scene.exit_frames)
        allowed = np.zeros((h, w), bool)
        allowed[max(0, top - 1):min(h, bottom + 1), max(0, left - 2):min(w, right + 2)] = True
        leaking += bool((ink & ~allowed).sum() > limit or (not scene.fullscreen and (ink & unsafe).sum() > limit))
        # Ignore a two-column antialiased wipe edge and the inset's rounded corners.
        pad = 2 if scene.fullscreen else 8
        if right - left > 2 * pad and bottom - top > 2 * pad:
            core = alpha[top + pad:bottom - pad, left + pad:right - pad]
            coverage += bool((core < 245).sum() > limit)
        if not scene.fullscreen and faces.frames:
            f = faces.frames[min(i, len(faces.frames) - 1)]
            seg = geom.segment_at(plan.segments, f.t)
            for box in f.boxes:
                a, b, c, d = geom.pad_face(geom.to_output(box, seg, f.t, faces.width, faces.height, rules), rules)
                x0, y0, x1, y1 = (max(0, round(v * scale)) for v in (a, b, c, d))
                if ink[y0:y1, x0:x1].sum() > limit:
                    faces_hit += 1
                    break
    if frames < plan.scenes[-1].end_frame:
        fails.append(f"scene layer ended at frame {frames}, before the last scene ended")
    if coverage:
        fails.append(f"scene layer is missing expected opaque pixels on {coverage} frames")
    if leaking:
        fails.append(f"scene layer has pixels outside the planned scene or wipe on {leaking} frames")
    if faces_hit:
        fails.append(f"UI mockup covers a padded face on {faces_hit} frames")
    return dict(frames_scanned=frames, coverage_error_frames=coverage, outside_scene_frames=leaking,
                face_overlap_frames=faces_hit)


def run(final, video, layers, plan, faces, layout, rules, sheet):
    fails, limit = [], rules["text"]["min_font_px"]
    checks = dict(stream=check_stream(final, video, plan, rules, fails), layer=scan_layer(layers["front"], plan, faces, rules, fails),
                  recheck=recheck_faces(final, plan, rules, fails, sheet))
    sizes = {i["id"]: i["min_px"] for i in layout["items"] if i["min_px"]}
    if "back" in layers:
        checks["back_layer"] = scan_layer(layers["back"], plan, faces, rules, fails, "back", layers["mask"], sizes)
    if plan.scenes:
        if "scene" in layers:
            checks["scene_layer"] = scan_scenes(layers["scene"], plan, faces, rules, fails)
        else:
            fails.append("scene layer is missing")
    if plan.captions:
        sizes["captions"] = layout["captions_min_px"]
    fails += [f"{name}: text is only {px:.0f} px, too small to read" for name, px in sizes.items() if px < limit]
    checks["smallest_text_px"] = min(sizes.values(), default=None)
    src = media.probe(video)
    warnings = list(plan.warnings)
    if src["width"] < 1080 or src["height"] < 1920:
        warnings.append(f"Input {src['width']}x{src['height']} below 1080x1920. Upscaling cannot restore hair detail.")
    return QCReport(passed=not fails, failures=fails, warnings=warnings, checks=checks)
