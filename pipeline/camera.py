"""Which shots come from the same camera: the same BACKGROUND once the person is masked out.

(The old rule compared face position and size, which says "different camera" for a person who just moved.)
Per shot a few frames are taken; the person is masked out (MODNet, or without a model the face and body boxes grown a little);
the pixels that are background in all frames form the shot's background. Two shots are the same camera when, on the pixels that are
background in both, the HSV colour histograms correlate AND the structural similarity (SSIM, own implementation) is high.
Thresholds are in config/rules.yaml (camera).
"""
import string

import cv2
import numpy as np

from .edit_config import load
from .schema import ROOT, read_json


def ssim_map(a, b, c):
    """Structural similarity per pixel of two grey images (Wang et al. 2004), Gaussian window."""
    s = c["ssim"]
    x, y = a.astype(np.float64), b.astype(np.float64)
    k = (s["window"], s["window"])
    blur = lambda im: cv2.GaussianBlur(im, k, s["sigma"])
    mx, my = blur(x), blur(y)
    vx, vy, cxy = blur(x * x) - mx * mx, blur(y * y) - my * my, blur(x * y) - mx * my
    c1, c2 = (s["k1"] * s["data_range"]) ** 2, (s["k2"] * s["data_range"]) ** 2
    return ((2 * mx * my + c1) * (2 * cxy + c2)) / ((mx * mx + my * my + c1) * (vx + vy + c2))


def person_mask(image, face, body, c, segment=None):
    """True where the person is (work size). face, body: boxes as 0..1, or None."""
    h, w = image.shape[:2]
    if segment is not None:
        alpha = segment(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        mask = alpha > c["mask_threshold"]
        grow = c["mask_grow_px"]
        return cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1))).astype(bool)
    mask = np.zeros((h, w), bool)
    for box in (face, body):
        if box is None:
            continue
        x0, y0, x1, y1 = box
        pw, ph = c["box_pad"] * (x1 - x0), c["box_pad"] * (y1 - y0)
        mask[max(0, round((y0 - ph) * h)):round((y1 + ph) * h), max(0, round((x0 - pw) * w)):round((x1 + pw) * w)] = True
    return mask


def background(images, masks):
    """(median image, pixels that are background in every frame)."""
    free = ~np.any(np.stack(masks), axis=0)
    return np.median(np.stack(images), axis=0).astype(np.uint8), free


def compare(a, b, c):
    """dict(common, hist, ssim, same) for two backgrounds (image, free mask)."""
    (ia, fa), (ib, fb) = a, b
    common = fa & fb
    share = float(common.mean())
    if share < c["min_common_share"]:
        return dict(common=share, hist=None, ssim=None, same=False, note="too little background in common to compare")
    m = common.astype(np.uint8)
    hists = []
    for im in (ia, ib):
        hist = cv2.calcHist([cv2.cvtColor(im, cv2.COLOR_BGR2HSV)], [0, 1], m, c["hist_bins"], c["hist_ranges"])
        cv2.normalize(hist, hist, 1, 0, cv2.NORM_L1)
        hists.append(hist)
    corr = float(cv2.compareHist(hists[0], hists[1], cv2.HISTCMP_CORREL))
    similarity = float(ssim_map(cv2.cvtColor(ia, cv2.COLOR_BGR2GRAY), cv2.cvtColor(ib, cv2.COLOR_BGR2GRAY), c)[common].mean())
    return dict(common=share, hist=corr, ssim=similarity, same=corr >= c["same_hist_corr"] and similarity >= c["same_ssim"])


def group(backgrounds, c):
    """One id per shot (letters from A); shots with no background (no frames) get None."""
    reps, ids = [], []
    for bg in backgrounds:
        if bg is None:
            ids.append(None)
            continue
        for i, rep in enumerate(reps):
            if compare(rep, bg, c)["same"]:
                ids.append(string.ascii_uppercase[i])
                break
        else:
            reps.append(bg)
            ids.append(string.ascii_uppercase[len(reps) - 1])
    return ids


def load_segmenter(c):
    """The person-mask model from config/segment.json (MODNet by default), or None when it is not downloaded."""
    from . import segment
    seg = read_json(ROOT / "config/segment.json")
    name = c["mask_model"]
    if name != "mediapipe" and not (ROOT / seg[name]["path"]).exists():
        return None
    try:
        return segment.load(name, seg)[0]
    except Exception:  # an install problem must not stop the input check: the boxes are used instead
        return None


def identify(video, shots, face_shots, cfg=None, segmenter="auto"):
    """{per_shot: [id], method, comparisons} for every shot. face_shots = face_report["shots"] (face_box, body_box)."""
    cfg = cfg or load()
    c, p = cfg["camera"], cfg["precision"]
    segment = load_segmenter(c) if segmenter == "auto" else segmenter
    cap = cv2.VideoCapture(str(video))
    backgrounds = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        for shot, info in zip(shots.shots, face_shots):
            images, masks = [], []
            for t in np.linspace(shot.start, shot.end, c["samples_per_shot"] + 2)[1:-1]:
                cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
                ok, frame = cap.read()
                if not ok:
                    continue
                h, w = frame.shape[:2]
                small = cv2.resize(frame, (c["work_width"], round(c["work_width"] * h / w)))
                images.append(small)
                masks.append(person_mask(small, info.get("face_box"), info.get("body_box"), c, segment))
            backgrounds.append(background(images, masks) if images else None)
    finally:
        cap.release()
    ids = group(backgrounds, c)
    table = [[None if a is None or b is None else {k: (round(v, p) if isinstance(v, float) else v) for k, v in compare(a, b, c).items() if k != "note"} for b in backgrounds] for a in backgrounds]
    return dict(per_shot=ids, cameras=len({i for i in ids if i}), comparisons=table,
                method="background colour histogram + SSIM with the person masked out (" + ("person mask model: " + c["mask_model"] if segment else "face and body boxes, no mask model") + ")")
