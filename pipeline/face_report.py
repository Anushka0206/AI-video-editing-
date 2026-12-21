"""Part 19: per shot, where the head is and what the rules engine may do about it. Writes face_report.json.

Built from faces.json (MediaPipe, every frame) sampled every few frames, so no second detector run is needed.
All boxes are 0..1 of the source frame: (x0, y0, x1, y1).
"""
import math

import cv2
import numpy as np

from .edit_config import load


def _area(box):
    x0, y0, x1, y1 = box
    return (x1 - x0) * (y1 - y0)


def _primary(boxes):
    return max(boxes, key=_area)


def _clamp(v):
    return min(1.0, max(0.0, v))


def _dark_share(frame, face, c):
    """Share of dark pixels between the mouth and just under the chin: a microphone, a hand or a dark object covering the mouth."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = face
    fw, fh = x1 - x0, y1 - y0
    trim = (1 - c["width_share"]) / 2 * fw
    region = [x0 + trim, y0 + c["mouth_from"] * fh, x1 - trim, min(1.0, y0 + c["to"] * fh)]
    rx0, ry0, rx1, ry1 = region
    ax, ay, bx, by = round(rx0 * w), round(ry0 * h), round(rx1 * w), round(ry1 * h)
    if bx <= ax or by <= ay:
        return 0.0, region
    gray = cv2.cvtColor(frame[ay:by, ax:bx], cv2.COLOR_BGR2GRAY)
    return float((gray < c["dark_value"]).mean()), region


def _occluders(cap, faces, shot, median_box, c, p):
    """Frames are read from the video; a box is reported when most samples agree."""
    hits, region = 0, None
    times = np.linspace(shot.start, shot.end, c["samples_per_shot"] + 2)[1:-1]
    for t in times:
        index = min(len(faces.frames) - 1, round(t * faces.fps))
        boxes = faces.frames[index].boxes
        face = _primary(boxes) if boxes else median_box
        cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = cap.read()
        if not ok:
            continue
        share, region = _dark_share(frame, face, c)
        hits += share >= c["min_dark_share"]
    if region and hits / len(times) >= c["min_hit_share"]:
        return [dict(kind="dark object near the mouth (microphone, hand or clothing)", box=[round(_clamp(v), p) for v in region])]
    return []


def build(video, faces, shots, rules, cfg=None):
    """rules = config/rules.json (frame size); cfg = config/rules.yaml."""
    cfg = cfg or load()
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
                        body_box=None, occluders=[], text_behind_lines=0, zoom_centre_y=None, caption_zone_top=None, no_popin_boxes=[], rules=[])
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
            item["occluders"] = _occluders(cap, faces, shot, (x0, y0, x1, y1), c["occluder"], p)
            item["text_behind_lines"] = math.floor(top * out_h / c["text_behind_line_px"])
            if not item["text_behind_lines"]:
                item["rules"].append("no room above the head: no text_behind; use cutout_on_bg or a blurred background with the headline")
            centre_y = (y0 + y1) / 2
            if top < c["headroom_low"]:
                centre_y = _clamp(centre_y + c["zoom_shift_down"])
                item["rules"].append("low headroom: the zoom centre moves down so the head is never cut off at the top")
            item["zoom_centre_y"] = r(centre_y)
            if item["occluders"]:
                item["caption_zone_top"] = max(o["box"][-1] for o in item["occluders"])
                item["no_popin_boxes"] = [o["box"] for o in item["occluders"]]
                item["rules"].append("something covers the mouth: captions start below it and no pop-in goes over it")
            result.append(item)
    finally:
        cap.release()
    return dict(width=faces.width, height=faces.height, frame_height=out_h, sample_every_frames=c["sample_every_frames"], shots=result)
