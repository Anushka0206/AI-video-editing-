"""Objects at the face (Part 19, microphones and hands): found with YOLO-World, an open-vocabulary detector, and sorted with face-mesh landmarks.

For every shot a few frames are looked at. A box is
  - "covering the mouth or chin": it covers enough of the lower-face region (lips down to the chin, from MediaPipe Face Mesh), or most of it lies inside that region;
  - "next to the face": it lies within a few face heights / widths of the face, so captions and pop-ins should keep away from it;
  - anything else is ignored.
An object counts for a shot when at least min_hit_share of the frames show it; the box is the median of those frames.
Labels listed in near_face.logo_labels are reported as uncertain and never block anything near the face (the watermark check in input_check.py uses them in its own way: only where they stay put).

Without ultralytics (or without the model file) load_detector() returns None and face_report falls back to its dark-blob rule.
Tests pass a fake detector, so nothing here needs the model: detector(frame) -> [dict(label, conf, box=(x0, y0, x1, y1) as 0..1)].
"""
import hashlib

import cv2
import numpy as np

from .edit_config import load
from .schema import ROOT

COVER, NEAR = "covering the mouth or chin", "next to the face"


def _area(box):
    x0, y0, x1, y1 = box
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _inter(a, b):
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a, b
    return _area((max(ax0, bx0), max(ay0, by0), min(ax1, bx1), min(ay1, by1)))


def lower_face_from_box(face, c):
    """No face mesh: the bottom part of the face box."""
    x0, y0, x1, y1 = face
    return [x0, y1 - c["fallback_lower_share"] * (y1 - y0), x1, y1]


def relation(box, lower, face, c):
    """COVER, NEAR or None for one detected box (all 0..1 of the frame)."""
    a = _area(box)
    if not a:
        return None
    inter = _inter(box, lower)
    if inter / (_area(lower) or 1) >= c["covers_region_share"] or inter / a >= c["covers_box_share"]:
        return COVER
    fx0, fy0, fx1, fy1 = face
    reach_x, reach_y = c["next_to_faces"] * (fx1 - fx0), c["next_to_faces"] * (fy1 - fy0)
    near = (fx0 - reach_x, fy0, fx1 + reach_x, fy1 + reach_y)  # beside, and down to a face height under the chin
    if _inter(box, near) > 0:
        return NEAR
    return None


def summarise(sightings, frames, c, p):
    """sightings: [(label, conf, box, relation)] over all sampled frames -> one entry per (label, relation) seen often enough."""
    groups = {}
    for label, conf, box, rel in sightings:
        groups.setdefault((label, rel), []).append((conf, box))
    out = []
    for (label, rel), rows in groups.items():
        if len(rows) / max(frames, 1) < c["min_hit_share"]:
            continue
        box = np.median(np.array([b for _, b in rows]), axis=0)
        out.append(dict(label=label, conf=round(float(np.mean([cf for cf, _ in rows])), p), box=[round(min(1.0, max(0.0, float(v))), p) for v in box], relation=rel,
                        uncertain=label in c["logo_labels"], source="YOLO-World", frames_seen=f"{len(rows)}/{frames}"))
    return sorted(out, key=lambda o: (o["relation"] != COVER, -o["conf"]))


def look(frames, detector, mesh, faces_at, c, p):
    """frames: list of (index, image). faces_at(index) -> the main face box. mesh(image, face) -> lower-face region or None."""
    sightings = []
    for index, image in frames:
        face = faces_at(index)
        lower = (mesh(image, face) if mesh else None) or lower_face_from_box(face, c)
        best = {}  # one sighting per label and relation in a frame: the most confident box
        for d in detector(image):
            rel = relation(d["box"], lower, face, c)
            if rel and (d["label"], rel) not in best or rel and d["conf"] > best[(d["label"], rel)][1]:
                best[(d["label"], rel)] = (d["label"], d["conf"], d["box"], rel)
        sightings += list(best.values())
    return summarise(sightings, len(frames), c, p)


# ---------- the real tools ----------
def _model_ok(c):
    path = ROOT / c["model"]["path"]
    if not path.exists():
        return None
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != c["model"]["sha256"]:
            raise ValueError(f"unexpected checksum for {path}: it was not downloaded completely, run python fetch_model.py yoloworld")
    return path


def load_detector(cfg=None, prompts=None, min_conf=None):
    """A function frame -> detections, or None when ultralytics or the model file is missing. prompts / min_conf override the face-side defaults (the watermark check asks for logos)."""
    c = (cfg or load())["near_face"]
    try:
        from ultralytics import YOLOWorld
    except ImportError:
        return None
    path = _model_ok(c)
    if path is None:
        return None
    try:
        model = YOLOWorld(str(path))
        model.set_classes(list(prompts or c["prompts"]))
    except (ImportError, ModuleNotFoundError):  # the text encoder (CLIP) is not installed: same as no detector, the callers fall back
        return None

    def detect(frame):
        h, w = frame.shape[:2]
        result = model.predict(frame, conf=min_conf or c["min_conf"], verbose=False)[0]
        return [dict(label=result.names[int(k)], conf=float(s), box=(x0 / w, y0 / h, x1 / w, y1 / h))
                for (x0, y0, x1, y1), s, k in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist())]
    return detect


def load_mesh(cfg=None):
    """A function (image, face box) -> lower-face region (lips down to the chin) from MediaPipe Face Mesh landmarks, or None without mediapipe."""
    c = (cfg or load())["near_face"]
    try:
        import mediapipe as mp
    except ImportError:
        return None
    if not hasattr(mp, "solutions"):  # newer mediapipe releases no longer ship the old solutions API: same as no mediapipe, the callers fall back
        return None
    sol = mp.solutions.face_mesh
    lips = sorted({i for pair in sol.FACEMESH_LIPS for i in pair})
    oval = sorted({i for pair in sol.FACEMESH_FACE_OVAL for i in pair})
    net = sol.FaceMesh(static_image_mode=True, max_num_faces=c["mesh_max_faces"], min_detection_confidence=c["mesh_min_confidence"])

    def region(image, face):
        fx0, fy0, fx1, fy1 = face
        found = net.process(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)).multi_face_landmarks or []
        best, best_d = None, None
        for lm in found:
            pts = np.array([(p.x, p.y) for p in lm.landmark])
            d = abs(pts[:, 0].mean() - (fx0 + fx1) / 2) + abs(pts[:, 1].mean() - (fy0 + fy1) / 2)
            if best_d is None or d < best_d:
                best, best_d = pts, d
        if best is None:
            return None
        mouth = best[lips]
        return [float(mouth[:, 0].min()), float(mouth[:, 1].min()), float(mouth[:, 0].max()), float(best[oval][:, 1].max())]
    return region
