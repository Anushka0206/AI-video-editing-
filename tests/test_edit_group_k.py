"""Group K: watermark and burned-in text (PROJECT_MASTER.md section 4, item 8). The detectors are tested on synthetic videos, not on one clip."""
import shutil

import cv2
import numpy as np
import pytest

from pipeline import edit_config, input_check

CFG = edit_config.load()
IC = CFG["input_check"]
OCR = IC["ocr"]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
W, H, FPS = 540, 960, 10
SHOT_S = 5  # one "camera" per 5 seconds


def text(img, words, org, scale=0.9, thick=2):
    cv2.putText(img, words, org, cv2.FONT_HERSHEY_DUPLEX, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, words, org, cv2.FONT_HERSHEY_DUPLEX, scale, (255, 255, 255), thick, cv2.LINE_AA)


def background(shot, t):
    """A different scene in every shot: coloured blocks, a texture, and a "person" blob that moves."""
    rng = np.random.default_rng(shot)
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = rng.integers(40, 200, 3)
    for _ in range(12):
        x, y = int(rng.integers(0, W - 120)), int(rng.integers(0, H - 120))
        img[y:y + int(rng.integers(40, 300)), x:x + int(rng.integers(40, 200))] = rng.integers(0, 255, 3)
    img = cv2.add(img, rng.integers(0, 25, (H, W, 3)).astype(np.uint8))
    cx = int(W / 2 + 80 * np.sin(t * 2))
    cv2.ellipse(img, (cx, H // 2), (110, 220), 0, 0, 360, (90, 120, 170), -1)
    return img


def make(path, seconds, overlay):
    """overlay(img, t, shot) draws whatever is burned in."""
    raw = path.with_suffix(".raw.mp4")
    out = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for i in range(seconds * FPS):
        t = i / FPS
        img = background(int(t // SHOT_S), t)
        overlay(img, t, int(t // SHOT_S))
        out.write(img)
    out.release()
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "18", str(path)], check=True)
    return path


def run(video, cuts):
    info = input_check.media.probe(video)
    return input_check.find_text(video, info, IC, cuts, logo_detector=lambda image: [])


def covers(zones, box, t=None):
    """Is `box` (x0, y0, x1, y1) inside one of the zones (at time t)?"""
    return any(z["box"][0] <= box[0] + 0.02 and z["box"][1] <= box[1] + 0.02 and z["box"][2] >= box[2] - 0.02 and z["box"][3] >= box[3] - 0.02
               and (t is None or z["start"] <= t <= z["end"]) for z in zones)


# ---------- synthetic videos ----------
@needs_ffmpeg
def test_a_static_watermark_over_changing_shots_is_found(tmp_path):
    video = make(tmp_path / "wm.mp4", 15, lambda img, t, shot: text(img, "@MYBRAND", (40, 900)))
    r = run(video, [5.0, 10.0])
    assert r["found"] and covers(r["no_caption_zones"], (0.08, 0.92, 0.36, 0.94)), r["regions"]
    assert any("same patch" in z["source"] for z in r["no_caption_zones"]) or any("found in this shot" in z["source"] for z in r["no_caption_zones"])
    assert not r["old_captions"]["found"], "a watermark stays; it is not an old caption"


@needs_ffmpeg
def test_a_watermark_that_jumps_between_corners_is_found_where_and_when_it_sits(tmp_path):
    def jumping(img, t, shot):
        if int(t // 2) % 2:
            text(img, "@MYBRAND", (300, 80))
        else:
            text(img, "@MYBRAND", (40, 900))
    video = make(tmp_path / "jump.mp4", 10, jumping)
    zones = run(video, [])["no_caption_zones"]
    assert covers(zones, (0.08, 0.92, 0.36, 0.94), t=1.0) and covers(zones, (0.57, 0.065, 0.84, 0.085), t=3.0), zones


@needs_ffmpeg
def test_old_captions_in_the_bottom_third_are_reported(tmp_path):
    lines = ["THE FIRST LINE", "NOW SOMETHING ELSE", "AND ANOTHER ONE", "LAST WORDS HERE"]
    video = make(tmp_path / "caps.mp4", 10, lambda img, t, shot: text(img, lines[int(t // 0.7) % len(lines)], (60, 800), 1.3, 3))
    caps = run(video, [5.0])["old_captions"]
    assert caps["found"] and caps["box"][1] >= 1 - OCR["old_captions"]["bottom_share"] - 0.05 and "captions" in caps["action"]
    assert caps["share"] >= OCR["old_captions"]["min_share"]


@needs_ffmpeg
def test_a_clean_video_with_a_moving_person_finds_nothing(tmp_path):
    video = make(tmp_path / "clean.mp4", 10, lambda img, t, shot: None)
    r = run(video, [5.0])
    assert not r["found"] and r["no_caption_zones"] == [] and not r["old_captions"]["found"], r["regions"]


@needs_ffmpeg
def test_a_watermark_inside_one_shot_only_is_still_found(tmp_path):
    video = make(tmp_path / "one.mp4", 6, lambda img, t, shot: text(img, "@MYBRAND", (320, 100)))
    assert covers(run(video, [])["no_caption_zones"], (0.6, 0.085, 0.87, 0.105))


@needs_ffmpeg
def test_input_check_feeds_burned_in_text_when_on_and_says_so_when_off(tmp_path):
    video = make(tmp_path / "wm.mp4", 6, lambda img, t, shot: text(img, "@MYBRAND", (40, 900)))
    on = input_check.check(video, rules=dict(CFG, input_check=dict(IC, ocr=dict(OCR, logo=dict(OCR["logo"], enabled=False)))))
    assert on["burned_in_text"]["found"] and on["burned_in_text"]["no_caption_zones"] and any("one place" in w for w in on["warnings"])
    off = input_check.check(video, rules=dict(CFG, input_check=dict(IC, ocr=dict(OCR, enabled=False))))
    assert off["burned_in_text"]["found"] is False and "enabled is false" in off["burned_in_text"]["method"]


# ---------- the pieces ----------
def test_overlay_shape_filter_rejects_flat_noisy_and_smooth_edges_but_keeps_text():
    flat = np.full((60, 300), 77, np.uint8)
    noise = (flat + np.random.default_rng(0).integers(0, 3, flat.shape)).astype(np.uint8)
    edge = np.zeros((60, 300), np.uint8)
    edge[:, 150:] = 255  # one smooth edge: contrast but only one stroke per row
    words = np.full((60, 300), 40, np.uint8)
    cv2.putText(words, "WATERMARK", (5, 40), cv2.FONT_HERSHEY_DUPLEX, 1.2, 255, 2)
    box = (0, 0, 300, 60)
    assert [input_check.overlay_shaped(g, box, OCR) for g in (flat, noise, edge, words)] == [False, False, False, True]


def test_patch_matching_needs_the_same_pixels_in_different_shots():
    rng = np.random.default_rng(1)
    shots = [rng.integers(60, 120, (600, 400)).astype(np.uint8) for _ in range(3)]
    for g in shots:
        g[:] = cv2.GaussianBlur(g, (0, 0), 6)  # a different smooth scene in every shot
        cv2.putText(g, "@MYBRAND", (20, 570), cv2.FONT_HERSHEY_DUPLEX, 0.8, 255, 2)
    found = input_check.patch_regions(shots, OCR)
    assert len(found) == 1 and found[0]["shots"] == [0, 1, 2] and found[0]["box"][0] < 0.1 and found[0]["box"][1] > 0.9
    cv2.putText(shots[1], "NOT THE SAME", (200, 40), cv2.FONT_HERSHEY_DUPLEX, 0.8, 255, 2)  # text in one shot only
    assert [r["box"][1] > 0.9 for r in input_check.patch_regions(shots, OCR)] == [True]


def test_old_captions_ignore_static_regions_and_need_enough_samples():
    o = OCR["old_captions"]
    bottom, top = (0.1, 0.8, 0.6, 0.85), (0.1, 0.1, 0.6, 0.15)
    rows = [(i / 3, [bottom]) for i in range(10)]
    assert input_check.old_captions(rows, [], OCR, 10, 4)["found"]
    assert not input_check.old_captions(rows, [bottom], OCR, 10, 4)["found"]  # the same box all the time is a watermark
    assert not input_check.old_captions([(i / 3, [top]) for i in range(10)], [], OCR, 10, 4)["found"]  # not in the bottom third
    few = [(i / 3, [bottom] if i < 2 else []) for i in range(10)]
    assert not input_check.old_captions(few, [], OCR, 10, 4)["found"]
    many = input_check.old_captions([(i / 3, [bottom]) for i in range(10)], [], OCR, 10, 4)
    assert many["share"] >= o["skip_share"] and many["action"] == "skip our captions"


@needs_ffmpeg
def test_logo_prompt_keeps_a_box_that_stays_and_drops_one_that_moves(tmp_path):
    video = make(tmp_path / "v.mp4", 10, lambda img, t, shot: None)
    info = input_check.media.probe(video)
    calls = []

    def detector(image):
        calls.append(1)
        return [dict(label="logo", conf=0.9, box=(0.1, 0.8, 0.3, 0.85)),
                dict(label="logo", conf=0.9, box=(0.15 * len(calls) - 0.15, 0.1, 0.15 * len(calls) - 0.05, 0.2))]
    zones, method = input_check.logo_zones(video, info, IC, [0.0, 5.0, 10.0], detector=detector)
    assert [z["box"] for z in zones] == [(0.1, 0.8, 0.3, 0.85)] and "logo" in method
    none, note = input_check.logo_zones(video, info, IC, [0.0, 10.0], detector=lambda image: [])
    assert none == [] and "logo" in note


def test_without_the_model_the_logo_check_says_it_was_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(input_check.near_face, "load_detector", lambda *a, **k: None)
    zones, note = input_check.logo_zones("x.mp4", dict(duration=5), IC, [0.0, 5.0])
    assert zones == [] and "skipped" in note
