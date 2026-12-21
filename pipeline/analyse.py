"""Stage 2: MediaPipe -> faces.json (every frame), PySceneDetect -> shots.json, OpenCV -> one key frame per shot."""
from pathlib import Path

import cv2

from . import media
from .schema import FaceFrame, Faces, Shot, Shots


def detect_faces(video, rules, max_seconds=None):
    import mediapipe as mp
    cfg, fps = rules["face"], rules["frame"]["fps"]
    info = media.probe(video)
    duration = min(info["duration"], max_seconds or info["duration"])
    k = min(1.0, cfg["detect_long_side_px"] / max(info["width"], info["height"]))
    w, h = round(info["width"] * k / 2) * 2, round(info["height"] * k / 2) * 2
    found, last, last_t = [], [], -99.0
    with mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=cfg["min_confidence"]) as det:
        for i, rgb in enumerate(media.frames(video, fps, w, h, "rgb24", max_seconds)):
            t, boxes = i / fps, []
            for d in det.process(rgb).detections or []:
                b = d.location_data.relative_bounding_box
                box = (max(0, b.xmin), max(0, b.ymin), min(1, b.xmin + b.width), min(1, b.ymin + b.height))
                if box[2] > box[0] and box[3] > box[1]:
                    boxes.append(tuple(round(v, 4) for v in box))
            if boxes:
                last, last_t = boxes, t
            elif t - last_t <= cfg["fill_gap_s"]:
                boxes = last  # short detection dropout: the head is still there
            found.append(FaceFrame(t=round(t, 4), boxes=boxes))
    if not found:
        raise RuntimeError(f"{video}: no frames could be read")
    return Faces(width=info["width"], height=info["height"], fps=fps, duration=round(min(duration, len(found) / fps), 3), frames=found)


def save_key_frame(video, t, path):
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        return None
    f = 768 / max(frame.shape[:2])
    cv2.imencode(".jpg", cv2.resize(frame, None, fx=f, fy=f) if f < 1 else frame)[1].tofile(str(path))
    return str(path)


def detect_shots(video, rules, duration, key_dir=None):
    from scenedetect import ContentDetector, detect
    cfg = rules["shots"]
    cuts = detect(str(video), ContentDetector(threshold=cfg["threshold"], min_scene_len=cfg["min_scene_frames"]))
    starts = [0.0] + [round(a.seconds, 3) for a, _ in cuts[1:] if a.seconds < duration - 0.1]
    shots = [Shot(start=a, end=b) for a, b in zip(starts, starts[1:] + [duration])]
    if key_dir:
        Path(key_dir).mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(shots):
            s.key_frame = save_key_frame(video, (s.start + s.end) / 2, Path(key_dir) / f"shot_{i:02d}.jpg")
    return Shots(shots=shots)
