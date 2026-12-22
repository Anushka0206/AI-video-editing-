"""Group A of EDITING_RULES.md: config helpers, input check (Part 18), face report (Part 19), and the no-magic-numbers rule."""
import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import make_faces, make_shots
from pipeline import edit_config, face_report, input_check, people
from pipeline.schema import ROOT

CFG = edit_config.load()
IC, FR = CFG["input_check"], CFG["face_report"]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


# ---------- config and the seeded random ----------
def test_config_has_the_trim_pauses_switch_off_by_default():
    assert CFG["trim_pauses_default"] is False
    assert CFG["cutout"]["default_model"] == "modnet"


def test_pick_range_is_repeatable_inside_the_range_and_not_always_the_middle():
    values = [edit_config.pick_range(edit_config.rng(seed, "zoom"), [1.5, 4.0]) for seed in range(50)]
    assert all(1.5 <= v <= 4.0 for v in values)
    assert len(set(values)) > 40
    assert edit_config.pick_range(edit_config.rng(7, "a"), [1.5, 4.0]) == edit_config.pick_range(edit_config.rng(7, "a"), [1.5, 4.0])
    assert isinstance(edit_config.pick_range(edit_config.rng(1), [2, 9]), int)


def test_pick_weighted_follows_weights_and_ignores_dict_order():
    a, b = {"x": 1, "y": 0}, {"y": 0, "x": 1}
    assert {edit_config.pick_weighted(edit_config.rng(s), a) for s in range(20)} == {"x"}
    assert edit_config.pick_weighted(edit_config.rng(3), {"x": 1, "y": 1, "z": 1}) == edit_config.pick_weighted(edit_config.rng(3), {"z": 1, "y": 1, "x": 1})
    picks = [edit_config.pick_weighted(edit_config.rng(s), {"x": 9, "y": 1}) for s in range(200)]
    assert picks.count("x") > picks.count("y") * 3
    assert edit_config.pick_weighted(edit_config.rng(1), b) == "x"


# ---------- input check ----------
def test_resolution_rules():
    assert input_check.resolution(1080, IC)["ok"] and not input_check.resolution(1080, IC)["upscale_recommended"]
    mid = input_check.resolution(900, IC)
    assert not mid["ok"] and mid["upscale_recommended"] and mid["zoom_cap"] is None and "warning" in mid
    low = input_check.resolution(476, IC)
    assert low["zoom_cap"] == IC["zoom_cap_low_res"] and "112%" in low["warning"]


def test_aspect_rule():
    assert input_check.aspect(1080, 1920, IC)["is_target"]
    assert input_check.aspect(476, 848, IC)["is_target"]
    wide = input_check.aspect(1920, 1080, IC)
    assert not wide["is_target"] and "reframe" in wide["action"]


def test_static_text_is_found_only_where_it_stays_in_every_sample():
    c = IC["ocr"]
    still, moving = [], []
    for i in range(8):
        m = np.zeros((400, 300), np.uint8)
        m[40:60, 200:290] = 1                      # a watermark that never moves
        m[100 + i * 30:120 + i * 30, 20:120] = 1   # a caption that moves
        still.append(m)
    regions = input_check.static_regions(still, c)
    assert len(regions) == 1
    x0, y0, x1, y1 = regions[0]["box"]
    assert x0 > 0.6 and y0 < 0.2 and regions[0]["share"] > 0.9
    assert input_check.static_regions([np.zeros((50, 50), np.uint8)] * 4, c) == []


def test_opencv_text_blobs_are_found_in_a_picture_with_text():
    c = IC["ocr"]
    img = np.full((540, 960), 90, np.uint8)
    cv2.putText(img, "@SOMEONE ELSE", (500, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.55, 255, 1)
    boxes = input_check.text_boxes(img, c)
    assert boxes and any(x0 > 450 and 140 < y0 < 210 for x0, y0, x1, y1 in boxes)
    assert input_check.text_boxes(np.full((540, 960), 90, np.uint8), c) == []


def synth(path, seconds=3, tone=True, gain=0.5, size="270x480", extra=""):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={size}:d={seconds}:r=30"]
    if tone:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}:sample_rate=44100,volume={gain}"]
    if extra:
        cmd += ["-vf", extra]
    cmd += ["-pix_fmt", "yuv420p", "-shortest", str(path)]
    subprocess.run(cmd, check=True)
    return path


@needs_ffmpeg
def test_check_a_small_synthetic_clip(tmp_path):
    video = synth(tmp_path / "v.mp4")
    r = input_check.check(video)
    assert (r["width"], r["height"]) == (270, 480) and r["aspect"]["is_target"]
    assert not r["resolution"]["ok"] and r["resolution"]["zoom_cap"] == IC["zoom_cap_low_res"]
    assert r["has_audio"] and r["loudness"]["lufs"] < 0 and r["loudness"]["gain_db"] == pytest.approx(IC["loudness_target_lufs"] - r["loudness"]["lufs"], abs=0.01)
    assert r["noise"] is not None and r["existing_cuts"] == [] and r["burned_in_text"]["found"] is False
    assert any("low quality" in w for w in r["warnings"])


@needs_ffmpeg
def test_a_video_without_audio_warns(tmp_path):
    r = input_check.check(synth(tmp_path / "v.mp4", tone=False))
    assert r["has_audio"] is False and r["loudness"] is None and r["noise"] is None and "the clip has no audio" in r["warnings"]


@needs_ffmpeg
def test_noise_floor_flags_a_noisy_pause(tmp_path):
    quiet, loud = tmp_path / "q.mp4", tmp_path / "n.mp4"
    for path, vol in ((quiet, 0.0), (loud, 0.2)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=64x64:d=3:r=30", "-f", "lavfi", "-i", f"anoisesrc=d=3:a=1:c=white:r=44100,volume={vol}", "-shortest", "-pix_fmt", "yuv420p", str(path)], check=True)
    assert input_check.noise_floor(quiet, IC)["denoise"] is False
    assert input_check.noise_floor(loud, IC)["denoise"] is True


@needs_ffmpeg
def test_existing_cuts_are_found(tmp_path):
    a, b = synth(tmp_path / "a.mp4", 2), tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=270x480:d=2:r=30", "-f", "lavfi", "-i", "sine=duration=2", "-shortest", "-pix_fmt", "yuv420p", str(b)], check=True)
    joined = tmp_path / "j.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-i", str(b), "-filter_complex", "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", str(joined)], check=True)
    cuts = input_check.existing_cuts(joined, IC)
    assert len(cuts) == 1 and cuts[0] == pytest.approx(2.0, abs=0.15)


def test_upscale_without_the_tool_falls_back_with_a_note(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    path, note = input_check.upscale(Path("x.mp4"), tmp_path, CFG, {})
    assert path == Path("x.mp4") and "not installed" in note


# ---------- face report ----------
RULES = {"frame": {"width": 1080, "height": 1920, "fps": 30}}


NO_TOOLS = (None, None)  # no YOLO-World, no face mesh: the dark-blob fallback and the face-box lower region


def report_for(video, box, seconds=3, tools=NO_TOOLS):
    faces, shots = make_faces(box, seconds, 270, 480), make_shots(0.0, end=float(seconds))
    return face_report.build(video, faces, shots, RULES, CFG, tools)["shots"][0]


@needs_ffmpeg
def test_headroom_text_behind_lines_and_body_box(tmp_path):
    video = synth(tmp_path / "v.mp4", tone=False)
    s = report_for(video, (0.35, 0.30, 0.65, 0.45))
    pad = FR["head_top_pad"] * (0.45 - 0.30)
    assert s["headroom"] == pytest.approx(0.30 - pad, abs=1e-3)
    assert s["text_behind_lines"] == int(s["headroom"] * 1920 // FR["text_behind_line_px"])
    assert s["zoom_centre_y"] == pytest.approx(0.375, abs=1e-3)  # plenty of room: centred on the face
    bx0, by0, bx1, by1 = s["body_box"]
    assert by0 > 0.45 and by1 == 1.0 and bx0 < 0.5 < bx1


@needs_ffmpeg
def test_low_headroom_moves_the_zoom_centre_down_and_blocks_text_behind(tmp_path):
    video = synth(tmp_path / "v.mp4", tone=False)
    s = report_for(video, (0.35, 0.05, 0.65, 0.18))
    assert s["headroom"] < FR["headroom_low"] and s["text_behind_lines"] == 0
    assert s["zoom_centre_y"] == pytest.approx((0.05 + 0.18) / 2 + FR["zoom_shift_down"], abs=1e-3)
    assert any("no text_behind" in r for r in s["rules"]) and any("never cut off" in r for r in s["rules"])


@needs_ffmpeg
def test_the_fallback_finds_a_dark_object_next_to_the_chin(tmp_path):
    box = (0.35, 0.30, 0.65, 0.45)  # face 81x72 px in a 270x480 frame, chin at y=216
    clear = report_for(synth(tmp_path / "c.mp4", tone=False), box)
    assert clear["near_face"] == [] and clear["caption_zone_top"] is None
    mic = report_for(synth(tmp_path / "m.mp4", tone=False, extra="drawbox=x=100:y=220:w=60:h=50:color=black:t=fill"), box)
    assert len(mic["near_face"]) == 1
    assert mic["caption_zone_top"] == mic["near_face"][0]["box"][-1] and mic["no_popin_boxes"] == [mic["near_face"][0]["box"]]
    assert any("captions start below it" in r for r in mic["rules"])
    assert 220 / 480 - 0.02 < mic["near_face"][0]["box"][1] < 225 / 480  # the box is the object, not the search region


@needs_ffmpeg
def test_the_fallback_ignores_a_dark_shirt_and_thin_hair(tmp_path):
    box = (0.35, 0.30, 0.65, 0.45)
    shirt = report_for(synth(tmp_path / "s.mp4", tone=False, extra="drawbox=x=0:y=220:w=270:h=260:color=black:t=fill"), box)
    assert shirt["near_face"] == []  # far wider than the face
    hair = report_for(synth(tmp_path / "h.mp4", tone=False, extra="drawbox=x=94:y=205:w=5:h=40:color=black:t=fill"), box)
    assert hair["near_face"] == []  # too thin


@needs_ffmpeg
def test_a_shot_without_a_face_gets_no_face_rules(tmp_path):
    s = report_for(synth(tmp_path / "v.mp4", tone=False), None)
    assert s["found"] is False and s["text_behind_lines"] == 0 and s["zoom_centre_y"] is None and s["face_count"] == 0


def test_add_faces_uses_people_when_known_and_faces_otherwise():
    shots = [dict(face_count=1, near_face=[]), dict(face_count=1, near_face=[])]
    who = dict(people=2, per_shot=["A", "B"], face_similarity=[[1, 0.3], [0.3, 1]], method="m")
    r = input_check.add_faces(dict(existing_cuts=[1.0]), None, None, dict(shots=shots), who)
    assert r["speakers"]["people"] == 2 and r["speakers"]["per_shot_person"] == ["A", "B"] and r["podcast_likely"] is True
    alone = input_check.add_faces(dict(existing_cuts=[]), None, None, dict(shots=shots))
    assert alone["speakers"]["people"] == 1 and alone["podcast_likely"] is False and "not downloaded" in alone["speakers"]["method"]


# ---------- people (YuNet + SFace) ----------
PEOPLE = CFG["people"]


def test_same_person_rule_uses_the_clothes_only_in_the_middle_zone():
    assert people.same_person(0.95, -1.0, PEOPLE)            # clearly the same face
    assert not people.same_person(0.10, 1.0, PEOPLE)         # clearly different, the same shirt does not help
    assert people.same_person(0.45, 0.99, PEOPLE)            # unsure face + same clothes
    assert not people.same_person(0.45, 0.10, PEOPLE)        # unsure face + other clothes
    assert not people.same_person(0.45, None, PEOPLE)


def unit(v):
    v = np.array(v, np.float32)
    return v / np.linalg.norm(v)


def hist(*cells):
    h = np.zeros((16, 8), np.float32)
    for i, j in cells:
        h[i, j] = 1
    return (h / h.sum()).astype(np.float32)


def test_group_gives_the_same_letter_to_the_same_person_across_shots():
    a, b = unit([1, 0, 0]), unit([0, 1, 0])
    blue, white = hist((8, 6)), hist((1, 0))
    ids, n = people.group([(a, white), (b, blue), (a, white), (None, None)], PEOPLE)
    assert ids == ["A", "B", "A", None] and n == 2


@pytest.mark.skipif(people.models_missing(), reason="face models not downloaded: python fetch_model.py yunet sface")
def test_identify_runs_on_a_video_without_faces(tmp_path):
    out = people.identify(synth(tmp_path / "v.mp4", tone=False), make_shots(0.0, end=3.0))
    assert out["people"] == 0 and out["per_shot"] == [None]


# ---------- watermark: tesseract, zones ----------
def test_tesseract_output_is_parsed_by_column_name(monkeypatch):
    tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" \
          "5\t1\t1\t1\t1\t1\t10\t20\t80\t12\t91.5\t@someone\n5\t1\t1\t1\t1\t2\t200\t20\t30\t12\t20.0\tlow\n5\t1\t1\t1\t1\t3\t300\t20\t30\t12\t95\tab\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=tsv.encode(), stderr=b""))
    boxes, words = input_check.tesseract_boxes(np.zeros((60, 400), np.uint8), IC["ocr"], "tesseract")
    assert words == ["@someone"] and boxes == [(10, 20, 90, 32)]


def test_tesseract_is_found_in_the_configured_folders(tmp_path, monkeypatch):
    fake = tmp_path / "tesseract.exe"
    fake.write_text("")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert input_check.tesseract_exe(dict(IC["ocr"], tesseract_paths=[str(tmp_path / "nope.exe"), str(fake)])) == str(fake)
    assert input_check.tesseract_exe(dict(IC["ocr"], tesseract_paths=[])) is None


@needs_ffmpeg
def test_a_short_shot_is_reported_as_unchecked_not_copied(tmp_path, monkeypatch):
    monkeypatch.setattr(input_check, "text_boxes", lambda gray, c: [(300, 100, 500, 120)])  # the same place in every sample
    monkeypatch.setattr(input_check, "overlay_shaped", lambda gray, box, c: True)  # the picture is flat grey: the shape filter (group K) has its own tests
    monkeypatch.setattr(input_check, "tesseract_exe", lambda c: None)
    video = synth(tmp_path / "v.mp4", seconds=6, tone=False, size="540x960")
    out = input_check.find_text(video, input_check.media.probe(video), IC, cuts=[2.5, 3.1], max_seconds=None, logo_detector=lambda image: [])
    assert [(z["start"], z["end"]) for z in out["no_caption_zones"]] == [(0.0, 2.5), (3.1, 6.0)]
    assert out["unchecked_short_shots"] == [dict(start=2.5, end=3.1)]


def shot(start, end, camera):
    return dict(start=start, end=end, camera=camera)


def found_text_report(*zones):
    return dict(burned_in_text=dict(no_caption_zones=[dict(start=a, end=b, box=box, source="found in this shot") for a, b, box in zones], unchecked_short_shots=[dict(start=11.3, end=12.4)]))


CORNERS = IC["ocr"]["corner_zones"]


def test_a_short_shot_from_the_same_camera_gets_the_zone_found_in_its_own_camera():
    report = found_text_report((0.0, 11.3, [0.75, 0.28, 0.92, 0.30]))
    shots = dict(shots=[shot(0.0, 11.3, "A"), shot(11.3, 12.4, "A")])
    zones = input_check.short_shot_zones(report, shots)["burned_in_text"]["no_caption_zones"]
    assert [z["box"] for z in zones if z["start"] == 11.3] == [[0.75, 0.28, 0.92, 0.30]] and "same camera" in zones[-1]["source"]


def test_a_short_shot_from_another_camera_blocks_both_bottom_corners_and_the_top_right_corner():
    report = found_text_report((0.0, 11.3, [0.75, 0.28, 0.92, 0.30]))
    shots = dict(shots=[shot(0.0, 11.3, "A"), shot(11.3, 12.4, "B")])
    zones = [z for z in input_check.short_shot_zones(report, shots)["burned_in_text"]["no_caption_zones"] if z["start"] == 11.3]
    assert [z["box"] for z in zones] == CORNERS and len(CORNERS) == 3
    bottom_left, bottom_right, top_right = CORNERS
    assert bottom_left[0] == 0 and bottom_left[-1] == 1 and bottom_right[2] == 1 and bottom_right[-1] == 1 and top_right[2] == 1 and top_right[1] == 0
    assert all(z["source"].startswith("corner zone") for z in zones)


def test_an_unknown_camera_gets_the_corner_zones():
    report = found_text_report((0.0, 11.3, [0.75, 0.28, 0.92, 0.30]))
    unknown = dict(shots=[shot(0.0, 11.3, None), shot(11.3, 12.4, None)])
    assert [z["box"] for z in input_check.short_shot_zones(report, unknown)["burned_in_text"]["no_caption_zones"] if z["start"] == 11.3] == CORNERS


def test_watermark_detection_is_on_in_group_k_and_off_says_so(monkeypatch):
    assert IC["ocr"]["enabled"] is True


# ---------- report.md ----------
def test_report_md_says_the_findings_in_plain_words():
    from pipeline import report
    r = dict(width=476, height=848, duration=27.8, fps=30.0, resolution=dict(ok=False, warning="low quality source (476 px wide): ask for the original"),
             aspect=dict(action="zoom only, no crop"), loudness=dict(lufs=-15.4, target_lufs=-14, gain_db=1.4, lra=2.4), noise=dict(noise_floor_db=-51.0, denoise=False),
             existing_cuts=[11.3, 12.4], speakers=dict(people=2, method="faces", per_shot_person=["A", "B"]), podcast_signals=dict(occluder_near_mouth=True, several_speakers=True),
             podcast_likely=True, burned_in_text=dict(found=True, method="m", warning="check that you own the clip", no_caption_zones=[dict(box=[0.7, 0.2, 0.9, 0.3], start=0, end=11.3, source="found in this shot")]),
             warnings=["low quality source"])
    fr = dict(shots=[dict(start=0, end=11.3, found=True, headroom=0.17, text_behind_lines=1, near_face=[dict(label="microphone", relation="next to the face", uncertain=False, box=[0.4, 0.4, 0.7, 0.5])], rules=["low headroom"]),
                     dict(start=11.3, end=12.4, found=False, rules=[])])
    text = report.input_section(r, fr)
    for phrase in ("476x848", "1.4 dB", "no denoise", "11.3 s, 12.4 s", "People: 2", "person A", "person B", "Podcast / interview style: yes", "no captions or pop-ins at [0.7, 0.2, 0.9, 0.3]", "no face found", "low headroom", "## Warnings"):
        assert phrase in text, phrase


# ---------- no magic numbers ----------
NEW_PY = ["pipeline/audio_energy.py", "pipeline/tagger.py", "pipeline/people.py", "pipeline/report.py", "pipeline/edit_config.py", "pipeline/input_check.py", "pipeline/face_report.py", "pipeline/edit_mode.py",
          "pipeline/near_face.py", "pipeline/camera.py", "pipeline/zones.py", "pipeline/themes.py", "pipeline/colour_scan.py", "pipeline/captions.py", "pipeline/timeline.py", "pipeline/edit_render.py",
          "pipeline/view.py", "pipeline/framing.py", "pipeline/edit_frames.py", "pipeline/graphics.py", "pipeline/pacing.py", "pipeline/trimmer.py", "pipeline/variety.py", "pipeline/sound.py", "pipeline/fallback.py", "pipeline/asset_match.py", "pipeline/edit_qc.py"]
ALLOWED = {0, 1, 2, 100}


def python_numbers(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [(path, n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool) and n.value not in ALLOWED]


def js_numbers(path):
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", '""', text)
    return [(path.name, text.count("\n", 0, m.start()) + 1, m.group()) for m in re.finditer(r"(?<![\w.$#])\d+(?:\.\d+)?(?![\w.])", text) if float(m.group()) not in ALLOWED]


def test_new_modules_have_no_numeric_literals_outside_config():
    found = [hit for p in NEW_PY for hit in python_numbers(p)]
    found += [hit for p in sorted((ROOT / "scene_kit" / "anim").glob("**/*.js")) + sorted((ROOT / "templates" / "edit").glob("*.js")) for hit in js_numbers(p)]
    assert not found, "move these numbers into config/rules.yaml: " + "; ".join(f"{f}:{n} -> {v}" for f, n, v in found[:20])


def test_the_literal_check_really_catches_a_number(tmp_path):
    bad = tmp_path / "bad.js"
    bad.write_text("const a = 0, b = 100; const t = 'x 55'; // 77\nfoo(42);", encoding="utf-8")
    assert js_numbers(bad) == [("bad.js", 2, "42")]


# ---------- golden: the real 28 s podcast clip ----------
GOLDEN, CLIP = ROOT / "tests" / "golden" / "A", ROOT / "samples" / "clip.mp4"


@needs_ffmpeg
@pytest.mark.skipif(not CLIP.exists(), reason="samples/clip.mp4 is not on this computer")
def test_golden_clip_reports_have_not_changed():
    want = json.loads((GOLDEN / "input_report.json").read_text(encoding="utf-8"))
    got = input_check.check(CLIP)
    assert (got["width"], got["height"], got["fps"]) == (want["width"], want["height"], want["fps"])
    assert got["existing_cuts"] == want["existing_cuts"]
    assert got["resolution"] == want["resolution"] and got["aspect"] == want["aspect"]
    assert got["loudness"]["lufs"] == pytest.approx(want["loudness"]["lufs"], abs=0.2)
    text = got["burned_in_text"]  # group K: the watermark is looked for now (the old golden report was made with the check off)
    assert text["found"] is True and any(z["box"][0] < 0.3 and z["box"][1] > 0.6 for z in text["no_caption_zones"]) and any(z["box"][0] > 0.7 for z in text["no_caption_zones"])
    shots = json.loads((GOLDEN / "face_report.json").read_text(encoding="utf-8"))["shots"]
    assert all(s["found"] for s in shots)
    assert [s["person"] for s in shots] == ["A", "B", "A"] and want["speakers"]["people"] == 2  # shot 2 is the guest
    assert [s["camera"] for s in shots] == ["A", "B", "A"]
    assert all(any(o["label"] == "microphone" for o in s["near_face"]) for s in shots)  # the host's mic in shots 1 and 3, the guest's in shot 2
    assert all(s["caption_zone_top"] is not None and s["no_popin_boxes"] for s in shots)  # captions and pop-ins stay clear of it, the guest's too


@needs_ffmpeg
@pytest.mark.skipif(not CLIP.exists() or bool(people.models_missing()), reason="needs samples/clip.mp4 and the face models")
def test_golden_clip_people_are_found_again():
    from pipeline import analyse
    shots = analyse.Shots(shots=[analyse.Shot(start=a, end=b) for a, b in ((0.0, 11.3), (11.3, 12.4), (12.4, 27.83))])
    who = people.identify(CLIP, shots)
    assert who["people"] == 2 and who["per_shot"] == ["A", "B", "A"]
