"""Part 18: look at the source before anything else. Writes input_report.json; the rules engine reads it.

Resolution, aspect ratio, cuts already in the clip, burned-in text, loudness and noise come from the file alone.
Speakers and the podcast hint need the faces, so they are added by add_faces() once the analysis has run.
"""
import itertools
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from . import media, near_face
from .edit_config import load

P = load()["precision"]  # decimals kept in the report


def _stderr(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True).stderr.decode("utf-8", "replace")


def _fps(video):
    top, bottom = str(video.get("r_frame_rate", "0/1")).split("/")
    return float(top) / float(bottom) if float(bottom) else 0.0


# ---------- resolution and shape ----------
def resolution(width, cfg):
    low, ok = width < cfg["low_width"], width >= cfg["min_width"]
    out = dict(ok=ok, zoom_cap=cfg["zoom_cap_low_res"] if low else None, upscale_recommended=not ok)
    if not ok:
        out["warning"] = f"low quality source ({width} px wide): ask for the original" + (f"; zoom limited to {round(cfg['zoom_cap_low_res'] * 100)}%" if low else "")
    return out


def aspect(width, height, cfg):
    tw, th = cfg["target_aspect"]
    want = tw / th
    matches = abs(width / height - want) / want <= cfg["aspect_tolerance"]
    return dict(ratio=round(width / height, P), is_target=matches, action="zoom only, no crop" if matches else "reframe to 9:16")


# ---------- the clip's own cuts ----------
def existing_cuts(video, cfg, max_seconds=None):
    cmd = ["ffmpeg", "-nostats", "-i", str(video)] + (["-t", str(max_seconds)] if max_seconds else [])
    text = _stderr(cmd + ["-an", "-vf", f"select='gt(scene,{cfg['cut_scene_score']})',showinfo", "-f", "null", "-"])
    cuts = []
    for t in sorted(float(m) for m in re.findall(r"pts_time:([\d.]+)", text)):
        if not cuts or t - cuts[-1] >= cfg["cut_min_gap_s"]:
            cuts.append(t)
    return cuts


# ---------- audio ----------
def loudness(video, cfg, max_seconds=None):
    cmd = ["ffmpeg", "-nostats", "-i", str(video)] + (["-t", str(max_seconds)] if max_seconds else [])
    text = _stderr(cmd + ["-vn", "-af", "ebur128", "-f", "null", "-"])
    summary = text[text.rfind("Summary"):] if "Summary" in text else ""
    i, lra = re.search(r"I:\s+(-?[\d.]+) LUFS", summary), re.search(r"LRA:\s+([\d.]+) LU", summary)
    if not i:
        return None
    lufs = float(i.group(1))
    return dict(lufs=lufs, lra=float(lra.group(1)) if lra else None, target_lufs=cfg["loudness_target_lufs"], gain_db=round(cfg["loudness_target_lufs"] - lufs, 2))


def noise_floor(video, cfg, max_seconds=None):
    """Level of the quietest windows (the pauses), in dBFS."""
    a = cfg["audio"]
    cmd = ["ffmpeg", "-v", "error", "-i", str(video)] + (["-t", str(max_seconds)] if max_seconds else [])
    raw = media.run(cmd + ["-vn", "-ac", "1", "-ar", str(a["sample_rate"]), "-f", "f32le", "-"])
    x = np.frombuffer(raw, np.float32)
    size = round(a["sample_rate"] * a["window_s"])
    n = len(x) // size
    if not n:
        return None
    rms = np.sqrt(np.mean(x[:n * size].reshape(n, size) ** 2, axis=1))
    db = np.sort(a["db_per_decade"] * np.log10(rms + a["eps"]))
    floor = float(np.median(db[:max(1, int(n * a["quiet_share"]))]))
    return dict(noise_floor_db=round(floor, 1), denoise=floor > cfg["denoise_above_db"])


# ---------- burned-in text and watermarks ----------
def text_boxes(gray, c):
    """OpenCV fallback when tesseract is missing: blobs that look like a line of text. Boxes are (x0, y0, x1, y1) in pixels."""
    h, w = gray.shape
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c["grad_kernel"], c["grad_kernel"]))
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, kernel)
    _, bw = cv2.threshold(grad, 0, c["max_value"], cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    joined = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (c["join_w"], c["join_h"])))
    found = []
    for cnt in cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, bw_, bh = cv2.boundingRect(cnt)
        if not c["min_h_share"] * h <= bh <= c["max_h_share"] * h or bw_ / bh < c["min_aspect"]:
            continue
        if cv2.countNonZero(bw[y:y + bh, x:x + bw_]) / (bw_ * bh) < c["min_fill"] or grad[y:y + bh, x:x + bw_].mean() < c["min_gradient"]:
            continue
        found.append((x, y, x + bw_, y + bh))
    return found


def tesseract_boxes(gray, c, exe):
    """(boxes, words) read by tesseract."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "f.png"
        cv2.imencode(".png", gray)[1].tofile(str(path))
        out = subprocess.run([exe, str(path), "stdout", "--psm", "11", "tsv"], capture_output=True).stdout.decode("utf-8", "replace")
    boxes, words = [], []
    lines = out.splitlines()
    head = lines[0].split("\t") if lines else []
    for line in lines[1:]:
        row = dict(zip(head, line.split("\t")))
        text = row.get("text", "").strip()
        if len(text) < c["min_chars"] or float(row["conf"]) < c["min_conf"]:
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        boxes.append((x, y, x + w, y + h))
        words.append(text)
    return boxes, words


def static_regions(masks, c):
    """Where the mask is set in at least `static_share` of the samples: the same place every time = burned in. Boxes are 0..1."""
    h, w = masks[0].shape
    heat = np.mean(np.stack(masks).astype(np.float32), axis=0)
    n, _, stats, _ = cv2.connectedComponentsWithStats((heat >= c["static_share"]).astype(np.uint8))
    regions = []
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if area >= c["min_area_share"] * w * h:
            regions.append(dict(box=[round(v, P) for v in (x / w, y / h, (x + bw) / w, (y + bh) / h)], share=round(float(heat[y:y + bh, x:x + bw].mean()), P)))
    return regions


def tesseract_exe(c):
    found = shutil.which("tesseract")
    return found or next((str(Path(p)) for p in c["tesseract_paths"] if Path(p).exists()), None)


def overlay_shaped(gray, box, c):
    """Overlay-shape filter on the pixels: text or a logo has strong contrast and several strokes per row; flat wall, sky and compression noise have neither."""
    x0, y0, x1, y1 = box
    crop = gray[y0:y1, x0:x1]
    if crop.size == 0:
        return False
    low, high = np.percentile(crop, [c["contrast_low"], c["contrast_high"]])
    if high - low < c["min_contrast"]:
        return False
    _, bw = cv2.threshold(crop, 0, c["max_value"], cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    strokes = np.count_nonzero(np.diff(bw.astype(np.int16), axis=1), axis=1).mean() / 2
    return bool(strokes >= c["min_strokes"])


def _overlap(a, b):
    """(intersection area, area of a, area of b) of two boxes (x0, y0, x1, y1)."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    inter = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
    return inter, (ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)


def _iou(a, b):
    inter, area_a, area_b = _overlap(a, b)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def _inside(a, b):
    """Share of box a that lies inside box b."""
    inter, area, _ = _overlap(a, b)
    return inter / area if area else 0.0


def _union_box(boxes):
    x0, y0, x1, y1 = zip(*boxes)
    return [min(x0), min(y0), max(x1), max(y1)]


def patch_regions(medians, c):
    """Cross-shot patch matching. medians = one median picture (uint8 gray, same size) per shot.
    A pixel belongs to an overlay when it is an edge in at least `patch_min_shots` shots and its brightness is the same in them:
    the background changes from shot to shot, a watermark does not. Returns [dict(box 0..1, shots=[indexes of the shots that have it])]."""
    h, w = medians[0].shape
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c["grad_kernel"], c["grad_kernel"]))
    edge = np.stack([cv2.morphologyEx(m, cv2.MORPH_GRADIENT, k) >= c["patch_gradient"] for m in medians])
    soft = [cv2.blur(m, (c["patch_tol_kernel"], c["patch_tol_kernel"])).astype(np.int16) for m in medians]  # a little blur forgives compression noise
    agree = np.zeros((h, w), np.uint8)
    for j in range(len(medians)):  # the most shots that show the same bright / dark values as shot j, where shot j has an edge
        count = edge[j].astype(np.uint8)
        for i in range(len(medians)):
            if i != j:
                count += (edge[i] & (np.abs(soft[i] - soft[j]) <= c["patch_tol"])).astype(np.uint8)
        agree = np.maximum(agree, count * edge[j])
    cand = (agree >= c["patch_min_shots"]).astype(np.uint8)
    joined = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (c["patch_join_w"], c["patch_join_h"])))
    regions = []
    for cnt in cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if not c["min_h_share"] * h <= bh <= c["max_h_share"] * h or bw / bh < c["min_aspect"] or bw * bh < c["min_area_share"] * w * h:
            continue
        if cv2.countNonZero(cand[y:y + bh, x:x + bw]) / (bw * bh) < c["min_fill"]:
            continue
        on = cand[y:y + bh, x:x + bw] > 0
        has = [i for i in range(len(medians)) if edge[i, y:y + bh, x:x + bw][on].mean() >= c["patch_shot_share"] and overlay_shaped(medians[i], (x, y, x + bw, y + bh), c)]
        if len(has) >= c["patch_min_shots"]:
            regions.append(dict(box=(x / w, y / h, (x + bw) / w, (y + bh) / h), shots=has))
    return regions


def moving_overlays(images, times, fps, c, start, end):
    """Overlays that appear at one place for a while and then somewhere else (alternating-corner watermarks).
    The shot's median picture is the background; where a sample differs from it in a text-shaped blob that returns at the same place in
    at least min_dwell_s worth of samples, that is a candidate. Then every sample is asked "does an overlay look like this sits in the box?":
    the runs of "yes" are the times. Returns [dict(box 0..1, start, end)]."""
    m = c["moving"]
    need = max(2, int(np.ceil(m["min_dwell_s"] * fps)))
    if len(images) < need:
        return []
    h, w = images[0].shape
    background = np.median(np.stack(images), axis=0).astype(np.uint8)
    join = cv2.getStructuringElement(cv2.MORPH_RECT, (c["patch_join_w"], m["join_h"]))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c["grad_kernel"], c["grad_kernel"]))
    strokes_bg = cv2.morphologyEx(background, cv2.MORPH_GRADIENT, kernel) >= c["patch_gradient"]
    clusters = []  # [box, members]
    for i, img in enumerate(images):
        strokes = strokes_bg | (cv2.morphologyEx(img, cv2.MORPH_GRADIENT, kernel) >= c["patch_gradient"])  # text is all strokes; a moving person's body is mostly flat colour
        diff = ((cv2.absdiff(img, background) >= m["residual"]) & strokes).astype(np.uint8)
        for cnt in cv2.findContours(cv2.morphologyEx(diff, cv2.MORPH_CLOSE, join), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if not c["min_h_share"] * h <= bh <= c["max_h_share"] * h or bw / bh < c["min_aspect"] or bw * bh < c["min_area_share"] * w * h:
                continue
            if cv2.countNonZero(diff[y:y + bh, x:x + bw]) / (bw * bh) < c["min_fill"] or not (overlay_shaped(img, (x, y, x + bw, y + bh), c) or overlay_shaped(background, (x, y, x + bw, y + bh), c)):  # the overlay is in the sample, or in the background when it is the sample that lacks it
                continue
            box = (x / w, y / h, (x + bw) / w, (y + bh) / h)
            hit = next((k for k in clusters if _iou(k[0], box) >= c["iou_same"]), None)
            if hit:
                hit[1].add(i)
            else:
                clusters.append([box, {i}])
    found = []
    for box, members in clusters:
        if len(members) < need:
            continue
        bx0, by0, bx1, by1 = box
        x0, y0, x1, y1 = round(bx0 * w), round(by0 * h), round(bx1 * w), round(by1 * h)
        present = [overlay_shaped(img, (x0, y0, x1, y1), c) for img in images]
        if sum(present) / len(images) > m["max_presence"]:
            continue
        run = []
        for i, on in enumerate(present + [False]):
            if on:
                run.append(i)
            elif run:
                if len(run) >= need:
                    found.append(dict(box=box, start=max(start, times[run[0]] - m["pad_s"]), end=min(end, times[run[-1]] + 1 / fps + m["pad_s"])))
                run = []
    return found


def old_captions(rows, statics, c, duration, p):
    """rows = [(sample time, [text boxes 0..1])]. Text in the bottom third in many samples that is not one of the static regions = someone else's captions."""
    o = c["old_captions"]
    top = 1 - o["bottom_share"]
    hits = []
    for t, boxes in rows:
        low = [b for b in boxes if (b[1] + b[-1]) / 2 >= top and not any(_iou(b, s) >= o["static_overlap"] or _inside(b, s) >= o["static_overlap"] for s in statics)]
        if low:
            hits.append((t, low))
    share = len(hits) / len(rows) if rows else 0.0
    out = dict(found=share >= o["min_share"], share=round(share, p))
    if out["found"]:
        union = np.array([_union_box(low) for _, low in hits])
        out["box"] = [round(float(v), p) for v in np.median(union, axis=0)]
        out["action"] = "skip our captions" if share >= o["skip_share"] else "move our captions away from this area and keep them short"
        out["start"], out["end"] = 0.0, round(duration, p)
    return out


def logo_zones(video, info, cfg, edges, max_seconds=None, detector=None):
    """YOLO-World "logo" prompt: a box that shows at about the same place in most samples (a logo on a shirt moves, a watermark does not).
    detector(frame) -> [dict(label, conf, box 0..1)]; without ultralytics or the model file the check is skipped and says so."""
    c = cfg["ocr"]["logo"]
    if detector is None:
        try:
            detector = near_face.load_detector(None, c["prompts"], c["min_conf"])
        except Exception as e:  # a missing text encoder (CLIP) must not stop the run: the check is skipped and the report says so
            return [], f"YOLO-World logo check skipped ({type(e).__name__}: {e})"
    if detector is None:
        return [], "YOLO-World logo check skipped (ultralytics or the model file is missing)"
    span = min(info["duration"], max_seconds or info["duration"])
    times = sorted({t for a, b in zip(edges, edges[1:]) for t in np.linspace(a, min(b, span), c["samples_per_shot"] + 2)[1:-1] if t < span})
    seen = []
    for t in times:
        raw = media.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"])
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        seen.append([d["box"] for d in detector(image)] if image is not None else [])
    zones = []
    for i, boxes in enumerate(seen):
        for box in boxes:
            same = [j for j, other in enumerate(seen) if any(_iou(box, o) >= cfg["ocr"]["iou_same"] for o in other)]
            if len(same) / len(seen) >= c["static_share"] and not any(_iou(box, z["box"]) >= cfg["ocr"]["iou_same"] for z in zones):
                zones.append(dict(box=box, samples=len(same)))
    return zones, "YOLO-World logo prompt"


def find_text(video, info, cfg, cuts=(), max_seconds=None, logo_detector=None):
    """Burned-in text and watermarks. Four checks that do not depend on one another:
    1. per shot: text-like blobs (and tesseract words) that stay at the same place;
    2. across shots: the same edge patch at the same place in different shots (the background changes, a watermark does not);
    3. YOLO-World "logo" prompt, kept only where it stays put;
    4. someone else's captions: changing text in the bottom third."""
    c = cfg["ocr"]
    p = P
    w = c["width"]
    h = round(w * info["height"] / info["width"] / 2) * 2
    ph = round(c["patch_width"] * info["height"] / info["width"])
    duration = min(info["duration"], max_seconds or info["duration"])
    fps = min(c["sample_fps"], c["max_frames"] / duration) if duration else c["sample_fps"]  # samples are spread over the whole clip, not only its first seconds
    exe = tesseract_exe(c)
    times, masks, smalls, rows, words = [], [], [], [], []
    source = media.frames(video, fps, w, h, "gray", max_seconds)
    try:
        for i, gray in enumerate(itertools.islice(source, c["max_frames"])):
            boxes = [b for b in text_boxes(gray, c) if overlay_shaped(gray, b, c)]  # always: tesseract cannot read small stylised overlay text, the blob detector can find where it is
            if exe and not i % c["tesseract_every"]:
                more, said = tesseract_boxes(gray, c, exe)
                boxes, words = boxes + [b for b in more if overlay_shaped(gray, b, c)], words + said
            m = np.zeros(gray.shape, np.uint8)
            for x0, y0, x1, y1 in boxes:
                m[y0:y1, x0:x1] = 1
            masks.append(m)
            smalls.append(cv2.resize(gray, (c["patch_width"], ph), interpolation=cv2.INTER_AREA))
            rows.append((i / fps, [(x0 / w, y0 / h, x1 / w, y1 / h) for x0, y0, x1, y1 in boxes]))
            times.append(i / fps)
    finally:
        source.close()
    edges = [0.0, *cuts, duration]
    shots = list(zip(edges, edges[1:]))
    regions, zones, missed, statics = [], [], [], []
    for start, end in shots:  # 1. per shot
        part = [m for t, m in zip(times, masks) if start <= t < end]
        found = static_regions(part, c) if len(part) >= c["min_samples"] else []
        for r in found:
            regions.append(dict(r, start=round(start, p), end=round(end, p), source="text-like blobs, same place in this shot"))
            zones.append(dict(start=round(start, p), end=round(end, p), box=r["box"], source="found in this shot"))
            statics.append(r["box"])
        if not found and end - start < c["short_shot_s"]:
            missed.append(dict(start=round(start, p), end=round(end, p)))
    moved = []
    for start, end in shots:  # 1b. an overlay that jumps around inside the shot
        part = [(t, s) for t, s in zip(times, smalls) if start <= t < end]
        moved += moving_overlays([s for _, s in part], [t for t, _ in part], fps, c, start, end)
    moved = [r for r in moved if not any(_iou([float(v) for v in r["box"]], s) >= c["iou_same"] for s in statics)]
    for r in moved:  # the same watermark seen in several stretches: every stretch gets the widest box seen at that place
        same = [o["box"] for o in moved if _iou(o["box"], r["box"]) >= c["iou_same"]]
        box = [round(float(f(v)), p) for f, v in zip((min, min, max, max), zip(*same))]
        regions.append(dict(box=box, start=round(r["start"], p), end=round(r["end"], p), source="overlay that stays a while, then moves"))
        zones.append(dict(start=round(r["start"], p), end=round(r["end"], p), box=box, source="moving watermark (found while it sat here)"))
    medians = [np.median(np.stack(part), axis=0).astype(np.uint8) for start, end in shots
               if len(part := [s for t, s in zip(times, smalls) if start <= t < end]) >= c["patch_min_samples"]]
    usable = [(start, end) for start, end in shots if sum(start <= t < end for t in times) >= c["patch_min_samples"]]
    if len(medians) >= c["patch_min_shots"]:  # 2. across shots
        for r in patch_regions(medians, c):
            box = [round(float(v), p) for v in r["box"]]
            regions.append(dict(box=box, share=round(len(r["shots"]) / len(medians), p), source=f"same patch at the same place in {len(r['shots'])} of {len(medians)} shots"))
            statics.append(box)
            for i in r["shots"]:
                zones.append(dict(start=round(usable[i][0], p), end=round(usable[i][1], p), box=box, source=f"same patch in {len(r['shots'])} of {len(medians)} shots (watermark)"))
            missed = [g for g in missed if not any(usable[i][0] <= g["start"] and g["end"] <= usable[i][1] for i in r["shots"])]
    logos, logo_method = [], "YOLO-World logo check is off"
    if c["logo"]["enabled"]:  # 3. logo prompt
        logos, logo_method = logo_zones(video, info, cfg, edges, max_seconds, logo_detector)
        for z in logos:
            regions.append(dict(box=[round(float(v), p) for v in z["box"]], source=f"YOLO-World logo, same place in {z['samples']} samples"))
            statics.append(z["box"])
            zones.append(dict(start=0.0, end=round(duration, p), box=[round(float(v), p) for v in z["box"]], source="YOLO-World logo (stays in one place)"))
    caps = old_captions(rows, statics, c, duration, p)  # 4. old captions
    if caps["found"]:
        zones.append(dict(start=caps["start"], end=caps["end"], box=caps["box"], source="someone else's captions in the bottom third"))
    exe_note = "tesseract" if exe else "no tesseract"
    out = dict(method=f"OpenCV text-like blobs + cross-shot patch matching + {logo_method} + {exe_note}" + ("" if exe else " (tesseract not installed, so this can be wrong)"), samples=len(masks), regions=regions,
               no_caption_zones=zones, unchecked_short_shots=missed, old_captions=caps, found=bool(regions))
    if exe:
        out["words"] = sorted(set(words))[:c["max_frames"]]
    if regions:
        out["warning"] = "text that stays in one place was found in the picture: it may be a watermark or someone else's handle. Check that you own the clip, keep captions and your own handle off that area."
    if caps["found"]:
        out["old_captions_warning"] = "someone else's captions seem to be burned into the bottom third: " + caps["action"]
    return out


# ---------- the whole report ----------
def check(video, max_seconds=None, rules=None):
    video = Path(video)
    cfg = (rules or load())["input_check"]
    info = media.probe(video)
    duration = min(info["duration"], max_seconds or info["duration"])
    report = dict(source=str(video), width=info["width"], height=info["height"], duration=round(duration, P), fps=round(_fps(info["video"]), P), has_audio=info["audio"] is not None,
                  resolution=resolution(info["width"], cfg), aspect=aspect(info["width"], info["height"], cfg), warnings=[])
    report["existing_cuts"] = existing_cuts(video, cfg, max_seconds)
    if cfg["ocr"]["enabled"]:
        report["burned_in_text"] = find_text(video, info, cfg, report["existing_cuts"], max_seconds)
    else:  # switched off in rules.yaml: not looked for, and the report says so
        report["burned_in_text"] = dict(method="not checked: input_check.ocr.enabled is false", enabled=False, samples=0, regions=[], no_caption_zones=[], unchecked_short_shots=[], found=False)
    if info["audio"]:
        report["loudness"] = loudness(video, cfg, max_seconds)
        report["noise"] = noise_floor(video, cfg, max_seconds)
    else:
        report["loudness"] = report["noise"] = None
    for part in (report["resolution"], report["burned_in_text"]):
        report["warnings"] += [part[k] for k in ("warning", "old_captions_warning") if k in part]
    if not report["has_audio"]:
        report["warnings"].append("the clip has no audio")
    return report


def add_faces(report, faces, shots, face_report, people=None):
    """Speakers and the podcast / interview hint (Part 23), once faces and the face report exist.
    people = people.identify(...); without it (models not downloaded) the most faces seen in one shot is the count."""
    per_shot = [s["face_count"] for s in face_report["shots"]]
    seen = max(per_shot, default=0)
    count = people["people"] if people else seen
    method = people["method"] if people else "most faces seen in one shot (face models not downloaded: python fetch_model.py yunet sface; cannot tell people apart across shots)"
    labels = load()["near_face"]["podcast_labels"]
    mic = any(o["label"] in labels and o["relation"] and not o["uncertain"] for s in face_report["shots"] for o in s["near_face"])
    report["speakers"] = dict(people=count, faces_per_shot=per_shot, per_shot_person=people["per_shot"] if people else None, face_similarity=people["face_similarity"] if people else None, method=method)
    report["podcast_signals"] = dict(occluder_near_mouth=mic, several_speakers=count > 1, existing_cuts=len(report["existing_cuts"]), seated_person=None)
    report["podcast_likely"] = mic or count > 1
    return report


def _shot_at(shots, t):
    return next((s for s in shots if s["start"] <= t < s["end"]), None)


def short_shot_zones(report, face_report, rules=None):
    """No-caption zones for short shots where the text check had too few samples (needs people and face boxes, so it runs after add_faces).
    Same camera (pipeline/camera.py: same background) as a shot where text was found: use those positions. Another camera: block the corners where watermarks usually sit."""
    c = (rules or load())["input_check"]["ocr"]
    text, shots, p = report["burned_in_text"], face_report["shots"], load()["precision"]
    for gap in text.get("unchecked_short_shots", []):
        target = _shot_at(shots, (gap["start"] + gap["end"]) / 2)
        refs = [(z, _shot_at(shots, (z["start"] + z["end"]) / 2)) for z in text["no_caption_zones"] if z["source"] == "found in this shot"]
        same = [(z, s) for z, s in refs if target and s and target.get("camera") is not None and target.get("camera") == s.get("camera")]
        if same:
            for z, s in same:
                text["no_caption_zones"].append(dict(start=gap["start"], end=gap["end"], box=z["box"], source=f"same camera as {s['start']}-{s['end']} s, where it was found"))
        else:
            text["no_caption_zones"] += [dict(start=gap["start"], end=gap["end"], box=[round(v, p) for v in box], source="corner zone: a short shot from another camera, nothing could be checked") for box in c["corner_zones"]]
    return report


# ---------- optional upscaling ----------
def upscale(video, folder, cfg, info):
    """Returns (path, note). Only used with --upscale. Needs realesrgan-ncnn-vulkan on PATH; without it the clip is used as it is."""
    c = cfg["input_check"]["upscale"]
    exe = shutil.which(c["tool"])
    if not exe:
        return video, f"--upscale: {c['tool']} is not installed, the source was used as it is"
    folder = Path(folder)
    src, dst = folder / "upscale_in", folder / "upscale_out"
    for d in (src, dst):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    media.run(["ffmpeg", "-v", "error", "-i", video, "-vsync", "0", src / c["png_pattern"]])
    media.run([exe, "-i", src, "-o", dst, "-n", c["model"], "-s", c["scale"]])
    out = folder / f"{Path(video).stem}_upscaled.mp4"
    media.run(["ffmpeg", "-v", "error", "-y", "-framerate", info["video"]["r_frame_rate"], "-i", dst / c["png_pattern"], "-i", video, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy", out])
    shutil.rmtree(src), shutil.rmtree(dst)
    return out, "upscaled with " + c["tool"]
