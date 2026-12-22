"""Group F of EDITING_RULES.md: pause trimming, pacing, hook and ending recipes, loudness rules, reaction shots."""
import copy
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from pipeline import edit_config, framing, media, pacing, trimmer, view
from pipeline.schema import ROOT, read_json
from test_edit_group_a import synth
from test_edit_group_d import FPS, FRAME, SRC, clip_inputs

CFG = edit_config.load()
P, T, F = CFG["pacing"], CFG["trim"], CFG["framing"]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


def W(start, end, text="w"):
    return SimpleNamespace(text=text, start=start, end=end, model_copy=lambda update, s=None: SimpleNamespace(text=text, start=update["start"], end=update["end"]))


def talk(spec):
    """spec = [(start, end)]"""
    return [W(a, b, str(i)) for i, (a, b) in enumerate(spec)]


TAGS = dict(key_point=dict(start_word=3), sentences=[dict(start_word=0), dict(start_word=5)])


# ---------- pause trimming: Part 24 ----------
def test_long_pauses_are_cut_to_a_pad_each_side_short_ones_stay():
    words = talk([(0, 0.4), (0.5, 0.9), (1.5, 1.9), (2.5, 2.9), (3.0, 3.4), (4.4, 4.8)])
    plan = trimmer.plan(words, TAGS, 6.0, CFG)
    kept = {round(a, 2): k for a, b, k in plan["kept"]}
    assert 0.4 not in kept and 2.9 not in kept                                  # a 0.1 s pause stays as it is
    assert kept[0.9] == 2 * T["pad_s"]
    new = [trimmer.new_time(w.start, plan["segments"]) for w in words]
    assert all(b - a > 0 for a, b in zip(new, new[1:]))
    assert plan["saved_s"] > 0 and plan["cuts"] == sorted(plan["cuts"])


def test_the_pause_before_the_key_point_and_the_final_line_are_kept_longer():
    words = talk([(0, 0.4), (1.5, 1.9), (3.0, 3.4), (4.5, 4.9), (6.0, 6.4), (7.5, 7.9)])
    tags = dict(key_point=dict(start_word=3), sentences=[dict(start_word=0), dict(start_word=5)])
    plan = trimmer.plan(words, tags, 9.0, CFG)
    by_start = {round(a, 1): k for a, b, k in plan["kept"]}
    assert by_start[3.4] == T["before_key_keep_s"] and by_start[6.4] == T["before_last_keep_s"] and by_start[0.4] == 2 * T["pad_s"]


def test_no_word_is_ever_cut_and_the_last_word_is_held():
    words = talk([(0, 0.4), (1.5, 1.9), (3.0, 3.4), (4.5, 4.9)])
    plan = trimmer.plan(words, TAGS | dict(sentences=[dict(start_word=0), dict(start_word=3)]), 5.0, CFG)
    for w in words:
        assert any(a <= w.start and w.end <= b for a, b in plan["segments"]), "a word was cut"
    assert plan["segments"][-1][1] == min(5.0, words[-1].end + T["end_hold_s"])
    assert plan["new_duration"] == pytest.approx(5.0 - plan["saved_s"])


def test_words_are_moved_to_their_new_times():
    words = talk([(0, 0.4), (1.5, 1.9), (3.0, 3.4), (4.5, 4.9)])
    plan = trimmer.plan(words, TAGS | dict(sentences=[dict(start_word=0), dict(start_word=3)]), 5.4, CFG)
    moved = trimmer.remap(words, plan)
    assert moved[1].start < words[1].start and moved[1].end - moved[1].start == pytest.approx(0.4)
    assert [round(m.end - m.start, 3) for m in moved] == [0.4] * 4


@needs_ffmpeg
def test_the_trimmed_video_has_the_planned_length(tmp_path):
    from pipeline import schema
    video = synth(tmp_path / "v.mp4", seconds=6, tone=True)
    words = talk([(0.2, 0.6), (2.0, 2.4), (4.0, 4.4)])
    plan = trimmer.plan(words, dict(key_point=dict(start_word=2), sentences=[dict(start_word=0), dict(start_word=2)]), 6.0, CFG)
    out = trimmer.apply(video, plan, tmp_path / "t.mp4", schema.load_rules())
    got = media.probe(out)
    assert got["duration"] == pytest.approx(plan["new_duration"], abs=0.15) and got["audio"]


# ---------- pacing: Part 13 ----------
def clip_plan(report_patch=None, shots_patch=None):
    words, tags, report, face, faces, total = clip_inputs()
    if report_patch:
        report.update(report_patch)
    for s, who in zip(face["shots"], shots_patch or []):
        s["person"] = who
    res = framing.plan_camera(words, tags, [], faces, face, report, CFG, 1, FPS, FRAME, total, lambda a, b: True)
    return res, words, tags, report, face, total


def test_the_gap_table_and_the_calm_speaker_factor():
    assert P["max_gap_s"][5] < P["max_gap_s"][4] < P["max_gap_s"][3] < P["max_gap_s"][2] < P["max_gap_s"][1]
    assert pacing.factor(dict(loudness=dict(lra=2.4)), CFG) == (P["low_lra_factor"], True)
    assert pacing.factor(dict(loudness=dict(lra=9)), CFG) == (1.0, False)
    assert pacing.factor({}, CFG) == (1.0, False)


def test_a_stretch_with_no_change_gets_a_zoom_change_then_a_slow_push():
    res, words, tags, report, face, total = clip_plan()
    plan = res["plan"]
    events = [e for e in res["zoom"] if e["kind"] in ("cut",)]               # almost nothing changes
    notes = []
    done = pacing.pace(events, plan, words, tags, dict(loudness=dict(lra=9)), CFG, 1, FPS, total, notes)
    assert done and any(d["fix"] in ("zoom_change", "slow_push") for d in done)
    marks = [0] + pacing.changes(events, plan.face_shots, [], FPS) + [total]
    for a, b in zip(marks, marks[1:]):
        k = pacing.sentence_at(tags, words, a, FPS)
        allowed = P["max_gap_s"][tags["sentences"][k]["energy"]] if k is not None else 0
        fixed_by_push = any(d["from"] == a and d["fix"] == "slow_push" for d in done)
        unfixed = any(d["from"] == a and d["fix"] == "none" for d in done)
        assert (b - a) / FPS <= allowed + 1e-9 or fixed_by_push or unfixed


def test_zoom_moves_stay_in_one_chain_after_fixes():
    res, words, tags, report, face, total = clip_plan()
    events = list(res["zoom"])
    pacing.pace(events, res["plan"], words, tags, dict(loudness=dict(lra=9)), CFG, 1, FPS, total, [])
    zooms = sorted([e for e in events if e["type"] == "zoom"], key=lambda z: z["start_frame"])
    cap = res["plan"].cap
    assert all(max(z["from_scale"], z["to_scale"]) <= cap + 1e-6 for z in zooms)
    ids = [z["id"] for z in zooms]
    assert len(set(ids)) == len(ids)


def test_the_moments_before_the_key_point_are_calmer():
    res, words, tags, report, face, total = clip_plan()
    key = round(words[tags["key_point"]["start_word"]].start * FPS)
    events = [dict(type="popin", id="p", start_frame=key - 5, end_frame=key + 40), dict(type="popin", id="q", start_frame=key - 200, end_frame=key - 150)]
    n, seconds = pacing.calm_before_key(events, words, tags, CFG, 1, FPS, [])
    assert n == 1 and [e["id"] for e in events] == ["q"] and P["calm_before_key_s"][0] <= seconds <= P["calm_before_key_s"][1] + 1e-9


# ---------- hook and ending: Part 14 ----------
def test_frame_zero_is_already_zoomed_to_medium():
    res, *_ = clip_plan()
    assert view.scale_at(res["zoom"], 0, res["initial_scale"]) == pytest.approx(res["plan"].level(P["hook"]["start_level"], 0))


def test_a_weak_hook_gets_a_punch_on_the_loudest_early_word():
    res, words, tags, report, face, total = clip_plan(report_patch=dict(resolution=dict(zoom_cap=None)))
    plan = res["plan"]
    events = [e for e in res["zoom"] if e["kind"] == "cut"]
    energy = [dict(rel_db=-10.0 + (5 if i == 2 else 0)) for i in range(len(words))]
    notes = []
    rows = pacing.hook(events, plan, words, tags, energy, CFG, FPS, notes)
    assert dict(rows)[f"one strong element within {P['hook']['strong_by_s']} s"].startswith("fixed")
    punch = [e for e in events if e["type"] == "zoom" and e["kind"] == "hook_punch"][0]
    assert punch["start_frame"] == round(words[2].start * FPS) - F["punch_lead_frames"] and punch["to_scale"] > punch["from_scale"]


def test_a_hook_that_already_has_a_strong_element_is_left_alone():
    res, words, tags, report, face, total = clip_plan()
    events = [dict(type="cutout", id="c", kind="text_behind", start_frame=0, end_frame=60, headline="x")]
    energy = [dict(rel_db=-10.0)] * len(words)
    rows = pacing.hook(events, res["plan"], words, tags, energy, CFG, FPS, [])
    assert not any(e.get("kind") == "hook_punch" for e in events if e["type"] == "zoom")
    assert dict(rows)[f"one strong element within {P['hook']['strong_by_s']} s"] == "pass"


def test_captions_in_the_ending_keep_only_the_cta_verb():
    words, tags, *_ = clip_inputs()
    tags = copy.deepcopy(tags)
    tags["beats"][-1]["type"] = "cta"
    beat = tags["beats"][-1]
    for s in tags["sentences"]:
        if s["start_word"] >= beat["start_word"]:
            s["words"] = [dict(i=s["start_word"], role="punch"), dict(i=s["start_word"] + 1, role="action"), dict(i=s["start_word"] + 2, role="keyword")]
    out = pacing.calm_tags(tags, CFG)
    for s in out["sentences"]:
        if s["start_word"] >= beat["start_word"]:
            assert [w["role"] for w in s["words"]] == ["action"] and s["punch"] is None
        else:
            assert s["words"] == next(t for t in tags["sentences"] if t["start_word"] == s["start_word"])["words"]
    assert tags["sentences"][-1]["words"]                                         # the original is untouched


def test_the_last_words_are_held():
    words = talk([(0, 1), (2, 3)])
    assert pacing.ending_check(words, TAGS, 3.2, CFG, True)["ok"] is False
    assert pacing.ending_check(words, TAGS, 3.2, CFG, False)["note"].endswith("keeps it")
    assert pacing.ending_check(words, TAGS, 3.0 + P["ending"]["hold_s"], CFG, True)["ok"]


# ---------- loudness: Part 21 ----------
def test_a_loud_last_phrase_turns_the_quiet_ending_into_a_punch():
    res, words, tags, report, face, total = clip_plan(report_patch=dict(resolution=dict(zoom_cap=None)))
    events = [e for e in res["zoom"] if e["kind"] == "cut"] + [dict(type="zoom", id="z", kind="ending", start_frame=total - 60, end_frame=total - 30, from_scale=1.0, to_scale=1.0, ease="power2.inOut", reason="t")]
    energy = [dict(rel_db=-20.0)] * len(words)
    last = tags["sentences"][-1]
    for i in range(last["start_word"], last["end_word"] + 1):
        energy[i] = dict(rel_db=-1.0)
    did = pacing.energy_rules(events, res["plan"], words, tags, energy, CFG, 1, FPS, total, [])
    assert "strong ending" in did and any(e["kind"] == "ending_punch" and e["to_scale"] > e["from_scale"] for e in events)
    assert not any(e["kind"] == "ending" for e in events)
    quiet = [dict(rel_db=-1.0)] * len(words)
    for i in range(last["start_word"], last["end_word"] + 1):
        quiet[i] = dict(rel_db=-30.0)
    res2 = clip_plan(report_patch=dict(resolution=dict(zoom_cap=None)))[0]
    ending = [dict(type="zoom", id="z", kind="ending", start_frame=total - 60, end_frame=total - 30, from_scale=1.0, to_scale=1.0, ease="power2.inOut", reason="t")]
    assert "strong ending" not in pacing.energy_rules(ending, res2["plan"], words, tags, quiet, CFG, 1, FPS, total, []) and ending[0]["kind"] == "ending"


def test_a_loud_phrase_the_key_point_is_much_quieter_than_gets_its_own_punch():
    res, words, tags, report, face, total = clip_plan(report_patch=dict(resolution=dict(zoom_cap=None)))
    events = [e for e in res["zoom"] if e["kind"] == "cut"]
    energy = [dict(rel_db=-10.0)] * len(words)
    key = tags["key_point"]
    for i in range(key["start_word"], key["end_word"] + 1):
        energy[i] = dict(rel_db=-20.0)
    mid = next(i for i, w in enumerate(words) if 0.6 * total <= w.start * FPS <= 0.7 * total)
    energy[mid] = dict(rel_db=-2.0)
    did = pacing.energy_rules(events, res["plan"], words, tags, energy, CFG, 1, FPS, total, [])
    assert "punch on the loud phrase" in did and any(e["kind"] == "loud_punch" for e in events)


# ---------- reaction shots and trimmed cuts: Parts 22, 24 ----------
def test_a_short_shot_of_the_other_person_is_a_reaction_and_gets_a_slow_zoom_to_108():
    res, words, tags, report, face, total = clip_plan(shots_patch=["A", "B", "A"])
    plan = res["plan"]
    assert plan.reactions == [(round(face["shots"][1]["start"] * FPS), round(face["shots"][1]["end"] * FPS))]
    r = [e for e in res["zoom"] if e["kind"] == "reaction"]
    assert len(r) == 1 and r[0]["to_scale"] == pytest.approx(min(F["reaction_zoom"], plan.cap)) and r[0]["start_frame"] > plan.reactions[0][0]
    assert r[0]["end_frame"] <= plan.reactions[0][1]


def test_no_reaction_without_the_same_person_on_both_sides():
    res, *_ = clip_plan(shots_patch=["A", "B", "C"])
    assert not res["plan"].reactions and not [e for e in res["zoom"] if e["kind"] == "reaction"]
    res, *_ = clip_plan(shots_patch=["A", "A", "A"])
    assert not res["plan"].reactions


def test_every_cut_of_the_pause_trimming_changes_the_framing():
    words, tags, report, face, faces, total = clip_inputs()
    cuts = [100, 250, 400]
    res = framing.plan_camera(words, tags, [], faces, face, report, CFG, 1, FPS, FRAME, total, lambda a, b: True, cuts)
    got = {e["start_frame"] for e in res["zoom"] if e["kind"] == "cut"}
    assert set(cuts) <= got
    assert not any(e["kind"] not in ("cut", "reaction") and e["start_frame"] < c < e["end_frame"] for e in res["zoom"] for c in cuts)
    levels = [round(e["to_scale"], 3) for e in sorted(res["zoom"], key=lambda e: e["start_frame"]) if e["kind"] == "cut" and e["start_frame"] in cuts]
    assert len(set(levels)) > 1                                                   # wide <-> medium


# ---------- golden ----------
GOLD = ROOT / "tests" / "golden" / "F"


def test_the_golden_run_passes_the_hook_checklist_and_keeps_its_rules():
    if not (GOLD / "timeline.json").exists():
        pytest.skip("no golden run yet")
    tl = read_json(GOLD / "timeline.json")
    first = view.scale_at([e for e in tl["events"] if e["type"] == "zoom"], 0, tl["initial_scale"])
    assert first == pytest.approx(F["levels"][P["hook"]["start_level"]])
    assert any(e["type"] in ("caption_group", "headline") and e["start_frame"] <= round(P["hook"]["caption_by_s"] * tl["fps"]) for e in tl["events"])
    assert "Pacing, hook, ending" in (GOLD / "report.md").read_text(encoding="utf-8")
