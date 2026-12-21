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

from . import media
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


def find_text(video, info, cfg, cuts=(), max_seconds=None):
    """Burned-in text, looked for inside each stretch between the clip's own cuts (a watermark may sit somewhere else in the next camera)."""
    c = cfg["ocr"]
    w = c["width"]
    h = round(w * info["height"] / info["width"] / 2) * 2
    exe = tesseract_exe(c)
    times, masks, words = [], [], []
    source = media.frames(video, c["sample_fps"], w, h, "gray", max_seconds)
    try:
        for i, gray in enumerate(itertools.islice(source, c["max_frames"])):
            boxes = text_boxes(gray, c)  # always: tesseract cannot read small stylised overlay text, the blob detector can find where it is
            if exe and not i % c["tesseract_every"]:
                more, said = tesseract_boxes(gray, c, exe)
                boxes, words = boxes + more, words + said
            m = np.zeros(gray.shape, np.uint8)
            for x0, y0, x1, y1 in boxes:
                m[y0:y1, x0:x1] = 1
            masks.append(m)
            times.append(i / c["sample_fps"])
    finally:
        source.close()
    edges = [0.0, *cuts, info["duration"]]
    regions, zones, missed = [], [], []
    for start, end in zip(edges, edges[1:]):
        part = [m for t, m in zip(times, masks) if start <= t < end]
        found = static_regions(part, c) if len(part) >= c["min_samples"] else []
        for r in found:
            regions.append(dict(r, start=round(start, P), end=round(end, P)))
            zones.append(dict(start=round(start, P), end=round(end, P), box=r["box"], source="found in this shot"))
        if not found and end - start < c["short_shot_s"]:
            missed.append(dict(start=round(start, P), end=round(end, P)))
    out = dict(method="OpenCV text-like blobs + tesseract" if exe else "OpenCV text-like blobs (tesseract not installed, so this can be wrong)", samples=len(masks), regions=regions, no_caption_zones=zones, unchecked_short_shots=missed, found=bool(regions))
    if exe:
        out["words"] = sorted(set(words))[:c["max_frames"]]
    if regions:
        out["warning"] = "text that stays in one place was found in the picture: it may be a watermark or someone else's handle. Check that you own the clip, keep captions and your own handle off that area."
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
    report["burned_in_text"] = find_text(video, info, cfg, report["existing_cuts"], max_seconds)
    if info["audio"]:
        report["loudness"] = loudness(video, cfg, max_seconds)
        report["noise"] = noise_floor(video, cfg, max_seconds)
    else:
        report["loudness"] = report["noise"] = None
    for part in (report["resolution"], report["burned_in_text"]):
        if "warning" in part:
            report["warnings"].append(part["warning"])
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
    mic = any(s["occluders"] for s in face_report["shots"])
    report["speakers"] = dict(people=count, faces_per_shot=per_shot, per_shot_person=people["per_shot"] if people else None, face_similarity=people["face_similarity"] if people else None, method=method)
    report["podcast_signals"] = dict(occluder_near_mouth=mic, several_speakers=count > 1, existing_cuts=len(report["existing_cuts"]), seated_person=None)
    report["podcast_likely"] = mic or count > 1
    return report


def _shot_at(shots, t):
    return next((s for s in shots if s["start"] <= t < s["end"]), None)


def same_camera(a, b, c):
    """Two shots from one camera: the same person, about the same place and size in the picture."""
    if not (a["found"] and b["found"]) or a.get("person") is None or a.get("person") != b.get("person"):
        return False
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a["face_box"], b["face_box"]
    shift = max(abs((ax0 + ax1) / 2 - (bx0 + bx1) / 2), abs((ay0 + ay1) / 2 - (by0 + by1) / 2))
    size = (ax1 - ax0) / (bx1 - bx0)
    return shift <= c["face_shift"] and 1 / c["size_ratio"] <= size <= c["size_ratio"]


def short_shot_zones(report, face_report, rules=None):
    """No-caption zones for short shots where the text check had too few samples (needs people and face boxes, so it runs after add_faces).
    Same camera as a shot where text was found: use those positions. Another camera: block the corners where watermarks usually sit."""
    c = (rules or load())["input_check"]["ocr"]
    text, shots, p = report["burned_in_text"], face_report["shots"], load()["precision"]
    for gap in text.get("unchecked_short_shots", []):
        target = _shot_at(shots, (gap["start"] + gap["end"]) / 2)
        refs = [(z, _shot_at(shots, (z["start"] + z["end"]) / 2)) for z in text["no_caption_zones"] if z["source"] == "found in this shot"]
        same = [(z, s) for z, s in refs if target and s and same_camera(target, s, c["same_camera"])]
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
