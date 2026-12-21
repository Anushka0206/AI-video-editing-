"""Part 19: per shot, where the head is and what the rules engine may do about it. Writes face_report.json.

Built from faces.json (MediaPipe, every frame) sampled every few frames, so no second detector run is needed.
All boxes are 0..1 of the source frame: (x0, y0, x1, y1).
"""
import math

import cv2
import numpy as np

from . import near_face
from .edit_config import load


def _area(box):
    x0, y0, x1, y1 = box
    return (x1 - x0) * (y1 - y0)


def _primary(boxes):
    return max(boxes, key=_area)


def _clamp(v):
    return min(1.0, max(0.0, v))


def _dark_object(frame, face, c):
    """The biggest dark, compact blob next to the chin (a microphone, a hand), as a 0..1 box, or None.
    Hair strands are too thin, a dark shirt or wall is wider than an object can be."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = face
    fw, fh = x1 - x0, y1 - y0
    left, right = max(0.0, x0 - c["band_side"] * fw), min(1.0, x1 + c["band_side"] * fw)
    top, bottom = max(0.0, y1 - c["band_up"] * fh), min(1.0, y1 + c["band_down"] * fh)
    ax, ay, bx, by = round(left * w), round(top * h), round(right * w), round(bottom * h)
    if bx <= ax or by <= ay:
        return None
    gray = cv2.cvtColor(frame[ay:by, ax:bx], cv2.COLOR_BGR2GRAY)
    count, _, stats, _ = cv2.connectedComponentsWithStats((gray < c["dark_value"]).astype(np.uint8))
    best = None
    for i in range(1, count):
        px, py, pw, ph, area = (int(v) for v in stats[i])
        if area < c["min_area_share"] * fw * w * fh * h or pw > c["max_width_faces"] * fw * w or py > c["reach_share"] * (by - ay):
            continue
        if ax + px + pw <= x0 * w or ax + px >= x1 * w:  # not under or over the face
            continue
        if best is None or area > best[0]:
            best = (area, [(ax + px) / w, (ay + py) / h, (ax + px + pw) / w, (ay + py + ph) / h])
    return best[-1] if best else None


def _frames_of(cap, faces, shot, count):
    """The frames looked at in one shot: [(frame index, image)]."""
    out = []
    for t in np.linspace(shot.start, shot.end, count + 2)[1:-1]:
        index = min(len(faces.frames) - 1, round(t * faces.fps))
        cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, image = cap.read()
        if ok:
            out.append((index, image))
    return out


def _near_face(cap, faces, shot, median_box, cfg, tools, p):
    """Objects at the face for one shot. tools = (detector, mesh); without a detector the dark-blob rule is used (a fallback, it only knows dark objects)."""
    detector, mesh = tools
    nf, c = cfg["near_face"], cfg["face_report"]["occluder"]
    face_at = lambda index: _primary(faces.frames[index].boxes) if faces.frames[index].boxes else median_box
    if detector:
        return near_face.look(_frames_of(cap, faces, shot, nf["samples_per_shot"]), detector, mesh, face_at, nf, p)
    found = []
    frames = _frames_of(cap, faces, shot, c["samples_per_shot"])
    for index, image in frames:
        box = _dark_object(image, face_at(index), c)
        if box:
            found.append(box)
    if found and len(found) / max(len(frames), 1) >= c["min_hit_share"]:
        return [dict(label="dark object", conf=None, box=[round(_clamp(float(v)), p) for v in np.median(np.array(found), axis=0)], relation=near_face.NEAR, uncertain=False,
                     source="dark-blob fallback (ultralytics or the YOLO-World model is missing)", frames_seen=f"{len(found)}/{len(frames)}")]
    return []


def set_zones(item):
    """caption_zone_top, no_popin_boxes and the rules text follow from what is at the face; called again when a manual override changes it."""
    blocking = [o for o in item["near_face"] if not o["uncertain"]]
    item["caption_zone_top"] = max((o["box"][-1] for o in blocking), default=None)
    item["no_popin_boxes"] = [o["box"] for o in blocking]
    item["rules"] = [r for r in item["rules"] if not r.startswith(("an object sits at the face", "something that may be a logo"))]
    if blocking:
        item["rules"].append("an object sits at the face (" + ", ".join(sorted({o["label"] for o in blocking})) + "): captions start below it and no pop-in goes over it")
    if any(o["uncertain"] for o in item["near_face"]):
        item["rules"].append("something that may be a logo was seen near the face: reported only, it blocks nothing (not sure)")


def build(video, faces, shots, rules, cfg=None, tools="auto"):
    """rules = config/rules.json (frame size); cfg = config/rules.yaml.
    tools = (detector, mesh) for near_face (tests pass fakes); "auto" loads YOLO-World and MediaPipe Face Mesh when they are installed."""
    cfg = cfg or load()
    tools = (near_face.load_detector(cfg), near_face.load_mesh(cfg)) if tools == "auto" else tools
    c, p = cfg["face_report"], cfg["precision"]
    out_h = rules["frame"]["height"]
    r = lambda v: round(float(v), p)
    cap = cv2.VideoCapture(str(video))
    result = []
    try:
        for shot in shots.shots:
            frames = [f for f in faces.frames if shot.start <= f.t < shot.end][::c["sample_every_frames"]]
            counts = [len(f.boxes) for f in frames]
            item = dict(start=r(shot.start), end=r(shot.end), face_count=int(np.median(counts)) if counts else 0, found=False, face_box=None, head_top_y=None, headroom=None,
                        body_box=None, near_face=[], text_behind_lines=0, zoom_centre_y=None, caption_zone_top=None, no_popin_boxes=[], rules=[])
            seen = [_primary(f.boxes) for f in frames if f.boxes]
            if not seen:
                item["rules"].append("no face found: no text behind the person, no zoom centre")
                result.append(item)
                continue
            x0, y0, x1, y1 = (float(v) for v in np.median(np.array(seen), axis=0))
            fw, fh = x1 - x0, y1 - y0
            top = _clamp(y0 - c["head_top_pad"] * fh)
            centre_x = (x0 + x1) / 2
            item.update(found=True, face_box=[r(x0), r(y0), r(x1), r(y1)], head_top_y=r(top), headroom=r(top),
                        body_box=[r(_clamp(centre_x - c["body_half_width"] * fw)), r(_clamp(y1 + c["body_top_gap"] * fh)), r(_clamp(centre_x + c["body_half_width"] * fw)), r(1.0)])
            item["near_face"] = _near_face(cap, faces, shot, (x0, y0, x1, y1), cfg, tools, p)
            item["text_behind_lines"] = math.floor(top * out_h / c["text_behind_line_px"])
            if not item["text_behind_lines"]:
                item["rules"].append("no room above the head: no text_behind; use cutout_on_bg or a blurred background with the headline")
            centre_y = (y0 + y1) / 2
            if top < c["headroom_low"]:
                centre_y = _clamp(centre_y + c["zoom_shift_down"])
                item["rules"].append("low headroom: the zoom centre moves down so the head is never cut off at the top")
            item["zoom_centre_y"] = r(centre_y)
            set_zones(item)
            result.append(item)
    finally:
        cap.release()
    return dict(width=faces.width, height=faces.height, frame_height=out_h, sample_every_frames=c["sample_every_frames"], shots=result)
