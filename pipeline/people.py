"""Who is in each shot: YuNet finds the face, SFace turns it into an embedding, and the colour of the clothes is a second signal.

Same person = the faces are alike (cosine >= same_face_cos), or they are fairly alike (>= maybe_face_cos) and the clothes match.
The models are small ONNX files in models/ (python fetch_model.py yunet sface). Thresholds are in config/rules.yaml.
"""
import string
from pathlib import Path

import cv2
import numpy as np

from .edit_config import load
from .schema import ROOT


def models_missing(cfg=None):
    c = (cfg or load())["people"]["models"]
    return [name for name, m in c.items() if not (ROOT / m["path"]).exists()]


def _area(row):
    _, _, w, h, *_ = row
    return w * h


def _clothes(frame, face, c):
    h, w = frame.shape[:2]
    x, y, fw, fh, *_ = face
    top, bottom = round(min(h, y + fh * c["torso_top"])), round(min(h, y + fh * c["torso_bottom"]))
    left, right = round(max(0, x - c["torso_side"] * fw)), round(min(w, x + fw + c["torso_side"] * fw))
    if bottom <= top or right <= left:
        return None
    hsv = cv2.cvtColor(frame[top:bottom, left:right], cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, c["hist_bins"], c["hist_ranges"])
    cv2.normalize(hist, hist, 1, 0, cv2.NORM_L1)
    return hist


def same_person(face_cos, clothes_corr, c):
    if face_cos >= c["same_face_cos"]:
        return True
    return face_cos >= c["maybe_face_cos"] and clothes_corr is not None and clothes_corr >= c["same_clothes_corr"]


def group(shots, c):
    """shots: list of (embedding or None, clothes histogram or None) -> a letter per shot (None when no face was read)."""
    people, ids = [], []
    for emb, cloth in shots:
        if emb is None:
            ids.append(None)
            continue
        for i, (e, k) in enumerate(people):
            corr = cv2.compareHist(k, cloth, cv2.HISTCMP_CORREL) if k is not None and cloth is not None else None
            if same_person(float(e @ emb), corr, c):
                ids.append(string.ascii_uppercase[i])
                break
        else:
            people.append((emb, cloth))
            ids.append(string.ascii_uppercase[len(people) - 1])
    return ids, len(people)


def identify(video, shots, cfg=None):
    """{people: n, per_shot: [letter or None], method, ...} or None when the face models are not downloaded."""
    cfg = cfg or load()
    c = cfg["people"]
    if models_missing(cfg):
        return None
    cap = cv2.VideoCapture(str(video))
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    detector = cv2.FaceDetectorYN.create(str(ROOT / c["models"]["yunet"]["path"]), "", (width, height), c["detect_score"], c["detect_nms"], c["detect_top_k"])
    recogniser = cv2.FaceRecognizerSF.create(str(ROOT / c["models"]["sface"]["path"]), "")
    per_shot = []
    try:
        for shot in shots.shots:
            feats, cloths = [], []
            for t in np.linspace(shot.start, shot.end, c["samples_per_shot"] + 2)[1:-1]:
                cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * cap.get(cv2.CAP_PROP_FPS)))
                ok, frame = cap.read()
                if not ok:
                    continue
                found = detector.detect(frame)[1]
                if found is None:
                    continue
                face = max(found, key=_area)
                feats.append(recogniser.feature(recogniser.alignCrop(frame, face)).flatten())
                cloth = _clothes(frame, face, c)
                if cloth is not None:
                    cloths.append(cloth)
            if not feats:
                per_shot.append((None, None))
                continue
            mean = np.mean(feats, axis=0)
            per_shot.append((mean / np.linalg.norm(mean), np.mean(cloths, axis=0).astype(np.float32) if cloths else None))
    finally:
        cap.release()
    ids, count = group(per_shot, c)
    p = cfg["precision"]
    similarity = [[round(float(a[0] @ b[0]), p) if a[0] is not None and b[0] is not None else None for b in per_shot] for a in per_shot]
    return dict(people=count, per_shot=ids, face_similarity=similarity, method="YuNet + SFace face embeddings, clothes colour as a second signal")
