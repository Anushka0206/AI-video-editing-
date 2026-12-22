"""Round B2 (cleanup before group C): live-AI guard, objects at the face (YOLO-World, tested with a fake detector), same camera by background,
manual zones.json, number markers in config/rules.yaml, and the eval tool."""
import json
import re
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml

from conftest import make_faces, make_shots
from pipeline import camera, edit_config, edit_mode, face_report, near_face, zones
from pipeline.schema import ROOT
from test_edit_group_a import RULES, synth

CFG = edit_config.load()
NF, CAM = CFG["near_face"], CFG["camera"]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


# ---------- the live AI guard ----------
class Words(list):
    pass


AI = dict(provider="openrouter", model="some/model")


def test_a_live_call_needs_a_typed_yes_and_says_what_it_sends_and_costs(capsys):
    ok, note = edit_mode.live_ai_allowed(Words(range(7)), AI, CFG, ask=lambda q: "yes", interactive=True)
    said = capsys.readouterr().out
    assert ok and note is None and "7 transcript words" in said and "openrouter / some/model" in said and f"up to {CFG['dev']['max_calls_per_run']} calls" in said and "USD" in said


def test_anything_but_yes_is_a_no():
    ok, note = edit_mode.live_ai_allowed(Words(range(7)), AI, CFG, ask=lambda q: "y", interactive=True)
    assert not ok and "not confirmed" in note


def test_with_no_keyboard_the_call_is_refused_and_never_asked(capsys):
    def never(q):
        raise AssertionError("must not ask")
    ok, note = edit_mode.live_ai_allowed(Words(range(7)), AI, CFG, ask=never, interactive=False)
    assert not ok and "no keyboard" in note


def test_end_of_input_is_a_refusal():
    def eof(q):
        raise EOFError
    assert edit_mode.live_ai_allowed(Words(range(3)), AI, CFG, ask=eof, interactive=True)[0] is False


def test_the_guard_can_be_switched_off_in_the_config(capsys):
    cfg = dict(CFG, dev=dict(CFG["dev"], confirm_live_ai=False))
    assert edit_mode.live_ai_allowed(Words(range(3)), AI, cfg, ask=lambda q: "no", interactive=False) == (True, None)


# ---------- near the face ----------
FACE = [0.40, 0.20, 0.60, 0.40]           # 0.2 wide, 0.2 high; chin at y 0.40
LOWER = near_face.lower_face_from_box(FACE, NF)


def test_the_lower_face_is_the_bottom_part_of_the_face_box():
    assert LOWER[0] == FACE[0] and LOWER[2] == FACE[2] and LOWER[3] == FACE[3] and FACE[1] < LOWER[1] < FACE[3]


@pytest.mark.parametrize("box, want", [
    ([0.42, 0.32, 0.58, 0.46], near_face.COVER),       # in front of the mouth and chin
    ([0.45, 0.30, 0.55, 0.38], near_face.COVER),       # a small box fully inside the lower face
    ([0.45, 0.42, 0.80, 0.55], near_face.NEAR),        # under the chin, to the side: a mic on a boom
    ([0.62, 0.30, 0.70, 0.40], near_face.NEAR),        # a hand beside the face
    ([0.0, 0.8, 0.1, 0.9], None),                      # far away
    ([0.9, 0.0, 1.0, 0.1], None),
])
def test_a_box_is_covering_next_to_or_far_from_the_face(box, want):
    assert near_face.relation(box, LOWER, FACE, NF) == want


def test_the_object_must_be_seen_in_enough_frames_and_the_box_is_the_median():
    seen = [("microphone", 0.8, [0.40, 0.42, 0.70, 0.55], near_face.NEAR), ("microphone", 0.6, [0.42, 0.44, 0.72, 0.57], near_face.NEAR), ("microphone", 0.7, [0.44, 0.46, 0.74, 0.59], near_face.NEAR)]
    out = near_face.summarise(seen, 3, NF, CFG["precision"])
    assert len(out) == 1 and out[0]["box"] == [0.42, 0.44, 0.72, 0.57] and out[0]["frames_seen"] == "3/3" and out[0]["source"] == "YOLO-World"
    assert near_face.summarise(seen[:1], 3, NF, CFG["precision"]) == []          # 1 of 3 is not enough
    assert near_face.summarise(seen[:2], 3, NF, CFG["precision"])[0]["frames_seen"] == "2/3"


def test_a_logo_is_uncertain_and_comes_after_what_covers_the_mouth():
    seen = [("logo", 0.9, [0.62, 0.3, 0.7, 0.4], near_face.NEAR), ("hand", 0.5, [0.45, 0.30, 0.55, 0.38], near_face.COVER)]
    out = near_face.summarise(seen, 1, NF, CFG["precision"])
    assert [o["label"] for o in out] == ["hand", "logo"] and [o["uncertain"] for o in out] == [False, True]


def test_two_boxes_of_one_label_in_a_frame_count_once():
    img = np.zeros((100, 100, 3), np.uint8)
    det = lambda frame: [dict(label="microphone", conf=0.4, box=(0.45, 0.42, 0.8, 0.55)), dict(label="microphone", conf=0.9, box=(0.46, 0.43, 0.8, 0.56))]
    out = near_face.look([(0, img), (1, img)], det, None, lambda i: FACE, NF, CFG["precision"])
    assert out[0]["frames_seen"] == "2/2" and out[0]["conf"] == 0.9


@needs_ffmpeg
def test_face_report_uses_the_detector_and_captions_avoid_what_it_found(tmp_path):
    video = synth(tmp_path / "v.mp4", tone=False)
    mic = lambda frame: [dict(label="microphone", conf=0.8, box=(0.45, 0.42, 0.80, 0.55)), dict(label="logo", conf=0.5, box=(0.05, 0.9, 0.2, 0.98))]
    faces, shots = make_faces((0.35, 0.30, 0.65, 0.45), 3, 270, 480), make_shots(0.0, end=3.0)
    s = face_report.build(video, faces, shots, RULES, CFG, (mic, None))["shots"][0]
    assert [o["label"] for o in s["near_face"]] == ["microphone"] and s["caption_zone_top"] == s["near_face"][0]["box"][-1] and s["no_popin_boxes"] == [s["near_face"][0]["box"]]
    nothing = face_report.build(video, faces, shots, RULES, CFG, (lambda frame: [], None))["shots"][0]
    assert nothing["near_face"] == [] and nothing["caption_zone_top"] is None


@needs_ffmpeg
def test_a_logo_alone_never_blocks_anything(tmp_path):
    video = synth(tmp_path / "v.mp4", tone=False)
    faces, shots = make_faces((0.35, 0.30, 0.65, 0.45), 3, 270, 480), make_shots(0.0, end=3.0)
    logo = lambda frame: [dict(label="logo", conf=0.9, box=(0.66, 0.35, 0.8, 0.45))]
    s = face_report.build(video, faces, shots, RULES, CFG, (logo, None))["shots"][0]
    assert s["near_face"] and s["near_face"][0]["uncertain"] and s["caption_zone_top"] is None and s["no_popin_boxes"] == []
    assert any("not sure" in r for r in s["rules"])


def test_a_missing_model_or_package_gives_no_detector(monkeypatch):
    cfg = json.loads(json.dumps(CFG))
    cfg["near_face"]["model"]["path"] = "models/does_not_exist.pt"
    assert near_face.load_detector(cfg) is None


def test_a_half_downloaded_model_is_refused_not_used(tmp_path, monkeypatch):
    pytest.importorskip("ultralytics")
    cfg = json.loads(json.dumps(CFG))
    part = tmp_path / "x.pt"
    part.write_bytes(b"truncated")
    monkeypatch.setattr(near_face, "ROOT", tmp_path)
    cfg["near_face"]["model"]["path"] = "x.pt"
    with pytest.raises(ValueError, match="not downloaded completely"):
        near_face.load_detector(cfg)


# ---------- same camera by background ----------
def scene(colour, person_at=None, noise=0):
    img = np.zeros((90, 160, 3), np.uint8)
    img[:] = colour
    cv2.rectangle(img, (10, 10), (50, 40), (255, 255, 255), -1)   # something on the wall
    cv2.circle(img, (120, 70), 12, (30, 200, 30), -1)
    if person_at:
        cv2.rectangle(img, (person_at, 20), (person_at + 40, 90), (180, 120, 90), -1)
    return img


def bg_of(img, box=None):
    mask = camera.person_mask(img, box, None, CAM)
    return camera.background([img], [mask])


def test_ssim_is_one_for_equal_images_and_low_for_different_ones():
    a = cv2.cvtColor(scene((90, 60, 40)), cv2.COLOR_BGR2GRAY)
    assert camera.ssim_map(a, a, CAM).mean() == pytest.approx(1.0, abs=1e-6)
    noise = np.random.default_rng(0).integers(0, 255, a.shape).astype(np.uint8)
    assert camera.ssim_map(a, noise, CAM).mean() < 0.2


def test_the_same_wall_with_the_person_somewhere_else_is_the_same_camera():
    a = bg_of(scene((90, 60, 40), person_at=30), (30 / 160, 20 / 90, 70 / 160, 1.0))
    b = bg_of(scene((90, 60, 40), person_at=100), (100 / 160, 20 / 90, 140 / 160, 1.0))
    r = camera.compare(a, b, CAM)
    assert r["same"] and r["hist"] >= CAM["same_hist_corr"] and r["ssim"] >= CAM["same_ssim"]


def test_another_wall_is_another_camera():
    a = bg_of(scene((90, 60, 40), person_at=30), (30 / 160, 20 / 90, 70 / 160, 1.0))
    other = np.zeros((90, 160, 3), np.uint8)
    other[:] = (20, 160, 200)
    cv2.rectangle(other, (100, 5), (150, 60), (0, 0, 0), -1)
    b = bg_of(other, (0.1, 0.2, 0.3, 1.0))
    assert not camera.compare(a, b, CAM)["same"]


def test_group_gives_the_same_letter_to_shots_of_one_camera():
    a1 = bg_of(scene((90, 60, 40), person_at=30), (0.2, 0.2, 0.45, 1.0))
    a2 = bg_of(scene((90, 60, 40), person_at=100), (0.6, 0.2, 0.9, 1.0))
    other = np.zeros((90, 160, 3), np.uint8)
    other[:] = (20, 160, 200)
    cv2.rectangle(other, (100, 5), (150, 60), (0, 0, 0), -1)
    b = bg_of(other, (0.1, 0.2, 0.3, 1.0))
    assert camera.group([a1, b, a2, None], CAM) == ["A", "B", "A", None]


def test_with_almost_no_background_in_common_shots_are_not_compared():
    full = (np.zeros((90, 160, 3), np.uint8), np.zeros((90, 160), bool))
    full[1][:, :10] = True
    r = camera.compare(full, full, CAM)
    assert not r["same"] and r["hist"] is None and "too little" in r["note"]


def test_the_person_mask_falls_back_to_the_padded_boxes_without_a_model():
    m = camera.person_mask(np.zeros((90, 160, 3), np.uint8), (0.4, 0.2, 0.6, 0.4), (0.3, 0.4, 0.7, 1.0), CAM)
    assert m[int(0.3 * 90), int(0.5 * 160)] and m[int(0.95 * 90), int(0.5 * 160)] and not m[2, 2]


def test_a_given_mask_model_is_used_and_grown():
    alpha = np.zeros((90, 160), np.float32)
    alpha[30:60, 70:90] = 1
    m = camera.person_mask(np.zeros((90, 160, 3), np.uint8), None, None, CAM, segment=lambda rgb: alpha)
    assert m[45, 80] and m[45, 70 - CAM["mask_grow_px"] + 1] and not m[45, 20]


# ---------- manual override: zones.json ----------
def base_reports():
    report = dict(duration=20.0, warnings=["text that stays in one place was found in the picture: x"],
                  burned_in_text=dict(found=True, regions=[1], no_caption_zones=[dict(start=0, end=5, box=[0.7, 0.1, 0.9, 0.2], source="found in this shot")], unchecked_short_shots=[dict(start=5, end=6)], warning="w"))
    shot = lambda a, b: dict(start=a, end=b, near_face=[dict(label="microphone", conf=0.8, box=[0.4, 0.4, 0.7, 0.5], relation=near_face.NEAR, uncertain=False, source="YOLO-World", frames_seen="3/3")], rules=[], caption_zone_top=0.5, no_popin_boxes=[[0.4, 0.4, 0.7, 0.5]])
    return report, dict(shots=[shot(0, 10), shot(10, 20)])


def z(**kw):
    return zones.Zones.model_validate(kw)


def test_no_zones_file_changes_nothing():
    report, fr = base_reports()
    assert zones.apply(None, report, fr, CFG) == [] and report["manual_override"] == [] and report["burned_in_text"]["found"]


def test_watermark_none_drops_what_was_detected():
    report, fr = base_reports()
    notes = zones.apply(z(watermark="none"), report, fr, CFG)
    t = report["burned_in_text"]
    assert t["found"] is False and t["no_caption_zones"] == [] and "warning" not in t and report["warnings"] == [] and "nothing is treated as a watermark" in notes[0]


def test_objects_none_drops_what_was_detected_and_the_caption_zone_follows():
    report, fr = base_reports()
    zones.apply(z(objects="none"), report, fr, CFG)
    assert all(s["near_face"] == [] and s["caption_zone_top"] is None and s["no_popin_boxes"] == [] for s in fr["shots"])


def test_a_watermark_box_is_kept_clear_for_its_time_range_and_wins_over_the_detector():
    report, fr = base_reports()
    notes = zones.apply(z(watermark="here", keep_clear=[dict(box=[0.05, 0.9, 0.3, 0.98], start=2, end=8, label="handle", kind="watermark")]), report, fr, CFG)
    zone = report["burned_in_text"]["no_caption_zones"][-1]
    assert (zone["start"], zone["end"], zone["box"]) == (2, 8, [0.05, 0.9, 0.3, 0.98]) and zone["source"].startswith("manual") and "handle" in notes[0]


def test_an_object_box_is_added_to_the_shots_it_overlaps_only():
    report, fr = base_reports()
    zones.apply(z(keep_clear=[dict(box=[0.0, 0.5, 0.2, 0.7], start=12, end=15, label="phone", kind="object")]), report, fr, CFG)
    assert [len(s["near_face"]) for s in fr["shots"]] == [1, 2]
    assert fr["shots"][1]["near_face"][-1]["source"] == "manual: zones.json" and fr["shots"][1]["no_popin_boxes"][-1] == [0.0, 0.5, 0.2, 0.7] and fr["shots"][1]["caption_zone_top"] == 0.7


@pytest.mark.parametrize("bad, why", [
    (dict(keep_clear=[dict(box=[0.5, 0.5, 0.2, 0.9])]), "box"),
    (dict(keep_clear=[dict(box=[0.1, 0.1, 0.2])]), "box"),
    (dict(keep_clear=[dict(box=[0.1, 0.1, 1.2, 0.9])]), "box"),
    (dict(keep_clear=[dict(box=[0.1, 0.1, 0.2, 0.2], start=5, end=2)]), "start"),
    (dict(keep_clear=[dict(box=[0.1, 0.1, 0.2, 0.2], kind="logo")]), "kind"),
    (dict(watermark="maybe"), "watermark"),
    (dict(watermark="here"), "needs at least one"),
    (dict(watermark="none", keep_clear=[dict(box=[0.1, 0.1, 0.2, 0.2], kind="watermark")]), "contradicts"),
    (dict(speed=2), "speed"),
])
def test_a_bad_zones_file_is_refused_with_a_reason(bad, why, tmp_path):
    video = tmp_path / "v.mp4"
    (tmp_path / "v.zones.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="v.zones.json is not valid") as e:
        zones.load_for(video)
    assert why in str(e.value)


def test_the_zones_file_sits_next_to_the_video_and_a_missing_one_is_fine(tmp_path):
    assert zones.path_for(Path("samples/clip.mp4")) == Path("samples/clip.zones.json")
    assert zones.load_for(tmp_path / "none.mp4") is None


def test_the_example_file_is_valid_and_documented():
    example = ROOT / "samples" / "zones.example.json"
    assert zones.Zones.model_validate(json.loads(example.read_text(encoding="utf-8")))
    assert "zones.json" in (ROOT / "README.md").read_text(encoding="utf-8")


# ---------- markers in config/rules.yaml ----------
MARKERS = ("# from EDITING_RULES.md", "# from PROJECT_MASTER.md", "# default, untuned", "# tuned_on: clip.mp4 only")


def rule_lines():
    """Lines that hold a number, with the marker that applies (list items inherit the marker of the key line above)."""
    lines, marker, out = (ROOT / "config" / "rules.yaml").read_text(encoding="utf-8").splitlines(), None, []
    for n, line in enumerate(lines, 1):
        code = line.split("#")[0]
        if not code.strip() or line.strip().startswith("#"):
            continue
        found = next((m for m in MARKERS if m in line), None)
        if re.match(r"\s*-\s", line) and found is None:
            found = marker
        elif not re.match(r"\s*-\s", line):
            marker = found
        if re.search(r"(?<![\w.])-?\d+(?:\.\d+)?(?:e-?\d+)?(?![\w.])", re.sub(r"\"[^\"]*\"|'[^']*'", "", code)):
            out.append((n, line.strip(), found))
    return out


def test_every_number_in_rules_yaml_says_where_it_comes_from():
    missing = [f"line {n}: {text}" for n, text, marker in rule_lines() if marker is None]
    assert not missing, "add one of " + " | ".join(MARKERS) + " to: " + "; ".join(missing[:10])


def test_rules_yaml_still_parses_with_the_new_sections():
    c = yaml.safe_load((ROOT / "config" / "rules.yaml").read_text(encoding="utf-8"))
    assert c["input_check"]["ocr"]["enabled"] is False and c["dev"]["confirm_live_ai"] is True and c["tagger"]["headline_max_runs"] == 2
    assert c["near_face"]["prompts"] == ["microphone", "lapel microphone", "hand", "mobile phone", "logo"]


# ---------- tools/eval_inputs.py ----------
sys_path_added = None


def eval_tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_inputs", ROOT / "tools" / "eval_inputs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ROW = dict(file="a.mp4", size="1080x1920", cuts=2, lufs=-15.0, noise_db=-50.0, people=2, cameras=2, camera_groups=["A", "B", "A"], watermark="not checked (group K)",
           near_face=[["microphone", "hand"], ["microphone"], ["logo?"]], seconds=1.0)


def test_the_eval_judge_marks_pass_and_fail_per_label():
    tool = eval_tool()
    assert tool.judge(ROW, dict(people=2, cameras=2, cuts=2, near_face=["microphone"])) == dict(people="PASS", cameras="PASS", cuts="PASS", near_face="PASS")
    v = tool.judge(ROW, dict(people=3, near_face=["lapel microphone"], no_near_face=True))
    assert v["people"] == "FAIL (got 2)" and "missing" in v["near_face"] and v["no_near_face"].startswith("FAIL")
    assert tool.judge(ROW, {}) == {}   # no labels: nothing is judged
    assert tool.judge(dict(ROW, near_face=[[], []]), dict(no_near_face=True)) == dict(no_near_face="PASS")


def test_the_eval_table_has_one_line_per_clip_and_a_labels_column_only_with_labels():
    tool = eval_tool()
    plain = tool.table([ROW, dict(ROW, file="b.mp4")], [{}, {}])
    assert len(plain.splitlines()) == 3 and "labels" not in plain and "microphone,hand | microphone | logo?" in plain and "ABA" in plain
    assert "people: PASS" in tool.table([ROW], [dict(people="PASS")])


def test_an_empty_eval_folder_says_what_to_put_there(tmp_path, capsys):
    assert eval_tool().main(["--folder", str(tmp_path)]) == 1
    assert "put the eval clips there" in capsys.readouterr().out


@needs_ffmpeg
@pytest.mark.skipif(not (ROOT / "samples" / "clip.mp4").exists(), reason="samples/clip.mp4 is not on this computer")
def test_the_eval_tool_runs_on_a_folder_and_reads_labels(tmp_path, capsys):
    shutil.copy(ROOT / "samples" / "clip.mp4", tmp_path / "clip.mp4")
    (tmp_path / "labels.json").write_text(json.dumps({"clip.mp4": dict(people=2, cameras=2, cuts=2, near_face=["microphone"])}), encoding="utf-8")
    code = eval_tool().main(["--folder", str(tmp_path), "--json", str(tmp_path / "out.json")])
    out = capsys.readouterr().out
    assert code == 0 and "clip.mp4" in out and "people: PASS" in out and "cameras: PASS" in out and "ABA" in out
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["rows"][0]["people"] == 2
