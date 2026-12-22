"""Group D of EDITING_RULES.md: zoom, shake, person cutouts, background blur, headlines, camera feel, zoom-aware captions, the framed picture."""
import copy
import json
import shutil
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from pipeline import captions, edit_config, edit_frames, framing, view
from pipeline.schema import ROOT, read_json
from test_edit_group_a import synth

CFG = edit_config.load()
F = CFG["framing"]
FPS = 30
FRAME, SRC = (1080, 1920), (476, 848)
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
GOLD = ROOT / "tests" / "golden" / "B2"


def clip_inputs():
    from pipeline.schema import Timing
    words = Timing.model_validate(read_json(ROOT / "samples" / "clip.words.json")).words
    tags = read_json(GOLD / "tags.json")
    report, face = read_json(GOLD / "input_report.json"), copy.deepcopy(read_json(GOLD / "face_report.json"))
    total = round(report["duration"] * FPS)
    boxes = [[s["face_box"]] if s.get("face_box") else [] for s in face["shots"]]
    frames = []
    for i in range(total):
        k = next((n for n, s in enumerate(face["shots"]) if s["start"] <= i / FPS < s["end"]), len(boxes) - 1)
        frames.append(SimpleNamespace(boxes=boxes[k]))
    return words, tags, report, face, SimpleNamespace(frames=frames), total


def plan(seed=1, cfg=None, mask_ok=lambda a, b: True, report_patch=None):
    words, tags, report, face, faces, total = clip_inputs()
    if report_patch:
        report.update(report_patch)
    return framing.plan_camera(words, tags, [], faces, face, report, cfg or CFG, seed, FPS, FRAME, total, mask_ok), words, tags, report, face, total


# ---------- the camera maths ----------
def test_ease_curves():
    assert view.ease("none", 0.5) == 0.5
    assert view.ease("power2.out", 0.5) == 0.75 and view.ease("power3.out", 0.5) == 0.875 and view.ease("power2.in", 0.5) == 0.25
    assert view.ease("power2.inOut", 0.5) == 0.5
    assert view.ease("power3.out", 0) == 0 and view.ease("power3.out", 1) == 1 and view.ease("power2.out", 9) == 1
    with pytest.raises(ValueError):
        view.ease("bounce", 0.5)


def test_the_zoom_curve_moves_then_holds():
    zooms = [dict(start_frame=10, end_frame=20, from_scale=1.0, to_scale=1.2, ease="none")]
    assert view.scale_at(zooms, 0, 1.0) == 1.0 and view.scale_at(zooms, 10, 1.0) == 1.0
    assert view.scale_at(zooms, 15, 1.0) == pytest.approx(1.1) and view.scale_at(zooms, 99, 1.0) == pytest.approx(1.2)


def test_geometry_keeps_the_window_inside_the_picture_and_the_face_centred():
    M, (x, y) = view.geometry(F["levels"]["medium"], (0.5, 0.3), SRC, FRAME)
    assert x >= 0 and y >= 0
    s = captions.cover_map(SRC[0], SRC[1], *FRAME)[0]
    assert M[0][0] == pytest.approx(s * F["levels"]["medium"])
    M2, _ = view.geometry(F["levels"]["medium"], (0.0, 0.0), SRC, FRAME)       # a face at the very corner: no black border
    assert M2[0][2] <= 0 and M2[1][2] <= 0
    top = view.geometry(F["levels"]["medium"], (0.5, 0.3), SRC, FRAME, shake=(3, 2))[0]
    assert top[0][2] - M[0][2] == pytest.approx(3, abs=1e-3) and top[1][2] - M[1][2] == pytest.approx(2, abs=1e-3)


def test_the_face_track_is_smooth_and_restarts_at_a_cut():
    raw = [(0.2, 0.3)] * 20 + [(0.8, 0.3)] * 20
    out = view.smooth_track(raw, [0, 20], F["feel"]["track_window_frames"], F["feel"]["track_max_speed"])
    assert out[0] == pytest.approx([0.2, 0.3]) and out[20] == pytest.approx([0.8, 0.3])                   # a cut starts a new track: no glide across it
    jump = [(0.2, 0.3)] * 20 + [(0.6, 0.3)] * 20
    out = view.smooth_track(jump, [0], F["feel"]["track_window_frames"], F["feel"]["track_max_speed"])
    assert all(abs(b[0] - a[0]) <= F["feel"]["track_max_speed"] + 1e-9 for a, b in zip(out, out[1:]))


# ---------- the plan: the rules of Part 5 ----------
def spans(events):
    return [(e["start_frame"], e["end_frame"]) for e in events]


def test_zoom_moves_follow_the_rules():
    res, words, tags, report, face, total = plan()
    zooms = res["zoom"]
    assert zooms and all(e["reason"] for e in zooms)                               # every move says why
    cap = report["resolution"]["zoom_cap"]
    assert all(max(e["from_scale"], e["to_scale"]) <= cap + 1e-6 for e in zooms), "the low-resolution cap is not passed"
    cuts = [round(s["start"] * FPS) for s in face["shots"][1:]]
    for e in zooms:
        if e["kind"] != "cut":
            assert not any(e["start_frame"] < c < e["end_frame"] for c in cuts), f"{e['kind']} runs across a cut"
    moves = [e for e in zooms if e["kind"] not in ("cut", "punch_out", "feel_push")]
    for a, b in zip(moves, moves[1:]):
        assert b["start_frame"] - a["end_frame"] >= round(F["min_gap_s"] * FPS) or b["kind"] == "cut" or a["kind"] == "cut", (a["kind"], b["kind"])
    punches = [e for e in zooms if e["kind"] == "punch_in"]
    assert all(F["punch_in_frames"][0] <= e["end_frame"] - e["start_frame"] <= F["punch_in_frames"][1] for e in punches)
    outs = [e for e in zooms if e["kind"] == "punch_out"]
    assert all(F["punch_out_frames"][0] <= e["end_frame"] - e["start_frame"] <= F["punch_out_frames"][1] for e in outs)
    for p, o in zip(punches, outs):
        assert o["start_frame"] > p["end_frame"] and o["to_scale"] <= p["to_scale"]


def test_the_punch_starts_two_frames_before_its_word():
    res, words, tags, *_ = plan()
    starts = {round(words[s["punch"]].start * FPS) - F["punch_lead_frames"] for s in tags["sentences"] if s.get("punch") is not None}
    assert {e["start_frame"] for e in res["zoom"] if e["kind"] == "punch_in"} <= starts


def test_a_low_resolution_source_never_gets_a_close_zoom():
    res, *_ = plan(report_patch=dict(resolution=dict(zoom_cap=F["levels"]["medium"])))
    assert max(e["to_scale"] for e in res["zoom"]) <= F["levels"]["medium"] + 1e-6


def test_nothing_zooms_inside_a_cutout_or_blur_window():
    res, *_ = plan()
    busy = [(e["start_frame"], e["end_frame"]) for e in res["cutout"] + res["blur"] if not e.get("rising")]
    for z in res["zoom"]:
        if z["kind"] not in ("cut", "feel_push"):
            assert not any(a < z["start_frame"] < b for a, b in busy)


def test_the_plan_is_the_same_for_the_same_seed_and_changes_with_it():
    a, b = plan(1)[0], plan(1)[0]
    assert json.dumps([a["zoom"], a["cutout"]], default=str) == json.dumps([b["zoom"], b["cutout"]], default=str)
    assert {plan(s)[0]["personality"] for s in range(1, 25)} >= set(F["personality_weights"])


def test_micro_shake_only_for_snappy_and_only_on_the_key_point_punch():
    for seed in range(1, 12):
        res, words, tags, *_ = plan(seed)
        if res["personality"] in F["feel"]["shake_personalities"]:
            for s in res["shake"]:
                assert F["feel"]["shake_frames"] == len(s["offsets"]) and max(abs(v) for o in s["offsets"] for v in o) <= F["feel"]["shake_px"][1]
        else:
            assert not res["shake"]


def test_long_stretches_get_a_slow_push_and_it_is_small():
    res, *_ = plan()
    pushes = [e for e in res["zoom"] if e["kind"] == "feel_push"]
    assert pushes
    for e in pushes:
        assert (e["end_frame"] - e["start_frame"]) / FPS > F["feel"]["push_after_s"] - 1
        assert e["to_scale"] / e["from_scale"] - 1 <= F["feel"]["push_amount"][1] + 1e-6


# ---------- cutouts and blur: Parts 6, 7 ----------
def test_cutouts_keep_their_length_and_distance():
    res, *_ = plan()
    for e in res["cutout"]:
        assert F["cutout"]["length_s"][0] <= (e["end_frame"] - e["start_frame"]) / FPS <= F["cutout"]["length_s"][1] + 1e-6
    starts = sorted(e["start_frame"] / FPS for e in res["cutout"])
    assert all(b - a >= F["cutout"]["gap_s"][0] for a, b in zip(starts, starts[1:]))


def test_text_behind_the_person_needs_room_above_the_head_else_it_falls_back_with_a_note():
    res, *_ = plan()
    assert not any(e["kind"] == "text_behind" for e in res["cutout"])          # the clip's head is at 0.176 of the height
    assert any("too high" in n for n in res["notes"])
    assert any(b.get("fallback_headline") for b in res["blur"])
    high = copy.deepcopy(clip_inputs())
    words, tags, report, face, faces, total = high
    for s in face["shots"]:
        s["head_top_y"] = 0.5
    res2 = framing.plan_camera(words, tags, [], faces, face, report, CFG, 1, FPS, FRAME, total, lambda a, b: True)
    assert not any("too high" in n for n in res2["notes"])


def test_an_unsteady_mask_means_no_person_cutout():
    res, *_ = plan(mask_ok=lambda a, b: False)
    assert not res["cutout"] and not res["blur"]
    words, tags, report, face, faces, total = clip_inputs()
    for shot in face["shots"]:
        shot["head_top_y"] = 0.5                                                  # room behind the head, but the mask flickers
    res_high = framing.plan_camera(words, tags, [], faces, face, report, CFG, 1, FPS, FRAME, total, lambda a, b: False)
    assert not res_high["cutout"] and any("flickers" in n for n in res_high["notes"])
    res_none, *_ = plan(mask_ok=None)
    assert not res_none["cutout"] and not res_none["blur"] and any("no person-mask model" in n for n in res_none["notes"])


def test_blur_before_the_key_point_grows_and_hook_blur_is_in_range():
    res, *_ = plan()
    for b in res["blur"]:
        if b.get("rising"):
            assert b["px"] == F["blur"]["rising_px"]
        else:
            assert F["blur"]["px"][0] <= b["px"] <= F["blur"]["px"][1]
        assert (b["end_frame"] - b["start_frame"]) / FPS >= F["blur"]["min_s"] - 1e-6


def test_headlines_are_at_most_four_words_and_fit_the_frame():
    cfg = dict(CFG, _frame=FRAME)
    for text in ("take action immediately", "The pain of changing has to be stronger", "x", "Never stop learning new things today"):
        text = " ".join(text.split()[:F["cutout"]["headline_max_words"]])
        b = framing.headline_block(text, CFG["captions"]["typography"]["headline_px"][1], cfg)
        assert b["width"] <= FRAME[0] * (1 - 2 * CFG["captions"]["place"]["safe_side"]) + 1e-6
        assert sum(len(l) for l in b["lines"]) == len(text.split()) and len(b["lines"]) <= F["cutout"]["headline_lines"]


def test_layout_gives_every_cutout_and_headline_a_box_inside_the_frame():
    res, words, tags, report, face, total = plan()
    theme = {r: "#ffffff" for r in CFG["theme"]["roles"]}
    context = dict(shots=face["shots"], zones=report["burned_in_text"]["no_caption_zones"], source=SRC, frame=FRAME)
    heads = framing.layout_overlays(res, theme, "t", FRAME, context, CFG, 1)
    for e in res["cutout"] + heads:
        if e.get("headline_block"):
            x0, y0, x1, y1 = e["headline_block"]["box"]
            assert 0 <= x0 < x1 <= FRAME[0] and 0 <= y0 < y1 <= FRAME[1]
    for e in res["cutout"]:
        if e["kind"] == "cutout_on_bg":
            assert e["person"]["scale"] == F["cutout"]["on_bg_scale"] and e["background"]["blobs"]


# ---------- captions follow the camera ----------
def test_captions_keep_clear_of_the_face_where_the_zoom_puts_it():
    shots = [dict(start=0, end=3, face_box=[0.35, 0.35, 0.65, 0.55], near_face=[])]
    plain = captions.keep_clear(0, 3, shots, [], SRC, *FRAME, 0)
    M, _ = view.geometry(F["levels"]["medium"], (0.5, 0.45), SRC, FRAME)
    zoomed = captions.keep_clear(0, 3, shots, [], SRC, *FRAME, 0, cams=[M])
    assert plain[0][1] != zoomed[0][1]
    assert zoomed[0][1][3] - zoomed[0][1][1] > plain[0][1][3] - plain[0][1][1]      # the face is bigger on screen
    s = captions.cover_map(*SRC, *FRAME)[0]
    assert plain[0][1][0] == pytest.approx(0.35 * SRC[0] * s - captions.cover_map(*SRC, *FRAME)[1])


def test_no_captions_start_inside_a_headline_window_and_the_one_before_ends_at_it():
    words, tags, report, face, faces, total = clip_inputs()
    theme = {r: "#ffffff" for r in CFG["theme"]["roles"]}
    context = dict(shots=face["shots"], zones=[], source=SRC, frame=FRAME)
    base, _ = captions.build(words, tags, theme, CFG, 1, context, None, FPS)
    window = (base[3]["start_frame"] - 1, base[5]["start_frame"] + 1)
    events, notes = captions.build(words, tags, theme, CFG, 1, context, None, FPS, quiet=[window])
    assert not any(window[0] <= e["start_frame"] < window[1] for e in events) and len(events) < len(base)
    assert all(e["end_frame"] <= window[0] or e["start_frame"] >= window[1] for e in events)
    assert any("not shown" in n for n in notes)


# ---------- the framed picture ----------
class FakeMasks:
    """A person-shaped matte: a white box in the middle of the source."""
    def __init__(self, fps):
        self.fps, self.cfg = fps, CFG

    def smooth(self, i):
        m = np.zeros((SMALL[1], SMALL[0]), np.float32)
        m[SMALL[1] // 4: 3 * SMALL[1] // 4, SMALL[0] // 4: 3 * SMALL[0] // 4] = 1
        return m


SMALL = (120, 214)


def tiny_timeline(events, n=12):
    return dict(version=1, fps=FPS, width=SMALL[0] * 2, height=SMALL[1] * 2, duration_frames=n, duration=n / FPS, source_size=list(SMALL), initial_scale=1.0, face_track=[[0.5, 0.5]] * n, events=events)


@needs_ffmpeg
def test_the_framed_picture_is_zoomed_and_blurred_where_the_timeline_says(tmp_path):
    video = synth(tmp_path / "v.mp4", seconds=1, tone=False, size=f"{SMALL[0]}x{SMALL[1]}", extra="drawgrid=w=10:h=10:t=2:c=white")
    rules = read_json(ROOT / "config" / "rules.json")
    cfg = copy.deepcopy(CFG)
    plain = edit_frames.render(video, tiny_timeline([]), tmp_path, cfg, None, rules)
    assert plain[1] is None and plain[0].exists()
    first = cv2.VideoCapture(str(plain[0])).read()[1]
    zoomed_events = [dict(type="zoom", id="z", kind="cut", start_frame=0, end_frame=1, from_scale=1.2, to_scale=1.2, ease="none", reason="t")]
    out = tmp_path / "z"
    out.mkdir()
    zoomed = edit_frames.render(video, tiny_timeline(zoomed_events), out, cfg, None, rules)[0]
    zf = cv2.VideoCapture(str(zoomed)).read()[1]
    assert zf.shape == first.shape and np.abs(zf.astype(int) - first.astype(int)).mean() > 1     # a different picture
    blur = [dict(type="blur", id="b", px=20, start_frame=0, end_frame=12, reason="t")]
    out2 = tmp_path / "b"
    out2.mkdir()
    blurred, mask = edit_frames.render(video, tiny_timeline(blur), out2, cfg, FakeMasks(FPS), rules)
    bf = cv2.VideoCapture(str(blurred)).read()[1]
    h, w = bf.shape[:2]
    inside, edge = (slice(h // 2 - 20, h // 2 + 20), slice(w // 2 - 20, w // 2 + 20)), (slice(0, 40), slice(0, 40))
    sharp = lambda img, sl: cv2.Laplacian(cv2.cvtColor(img[sl], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    assert sharp(bf, inside) > sharp(bf, edge) and mask is None             # the person stays sharp, the background is blurred


@needs_ffmpeg
def test_a_cutout_writes_a_person_mask_video(tmp_path):
    video = synth(tmp_path / "v.mp4", seconds=1, tone=False, size=f"{SMALL[0]}x{SMALL[1]}")
    rules = read_json(ROOT / "config" / "rules.json")
    cut = [dict(type="cutout", id="c", kind="cutout_on_bg", use="key_point", start_frame=2, end_frame=10, headline=None, sentence=0, layer="back",
                person=dict(scale=F["cutout"]["on_bg_scale"], anchor=[0.5, 0.6], enter_frames=F["cutout"]["enter_frames"], exit_frames=F["cutout"]["exit_frames"]), background=None)]
    base, mask = edit_frames.render(video, tiny_timeline(cut), tmp_path, CFG, FakeMasks(FPS), rules)
    cap = cv2.VideoCapture(str(mask))
    frames = [cap.read()[1] for _ in range(12)]
    levels = [float(f.mean()) for f in frames]
    assert levels[0] == pytest.approx(0, abs=1) and levels[5] > 5 and levels[11] == pytest.approx(0, abs=1)   # empty outside the window, a person inside


# ---------- the golden run ----------
GOLDEN = ROOT / "tests" / "golden" / "D"


def test_the_golden_timeline_follows_the_rules_it_was_made_with():
    if not (GOLDEN / "timeline.json").exists():
        pytest.skip("no golden run yet")
    tl = read_json(GOLDEN / "timeline.json")
    kinds = {e["type"] for e in tl["events"]}
    assert {"zoom", "caption_group", "blur", "headline"} <= kinds
    assert all(e["reason"] for e in tl["events"] if e["type"] in ("zoom", "blur", "shake"))
    cap = F["levels"]["medium"]
    assert max(e["to_scale"] for e in tl["events"] if e["type"] == "zoom") <= cap + 1e-6
    quiet = [(e["start_frame"], e["end_frame"]) for e in tl["events"] if e["type"] in ("headline", "cutout") and e.get("headline_block")]
    assert not [e for e in tl["events"] if e["type"] == "caption_group" and any(a <= e["start_frame"] < b for a, b in quiet)]
    assert len(tl["face_track"]) == tl["duration_frames"]
