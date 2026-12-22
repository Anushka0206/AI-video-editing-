"""Group E of EDITING_RULES.md: cutaway scenes from parts, pop-ins, motion presets per personality, transitions."""
import copy
import shutil
from types import SimpleNamespace

import pytest

from pipeline import captions, edit_config, edit_frames, edit_render, framing, graphics, timeline
from pipeline.schema import ROOT, read_json
from test_edit_group_a import synth
from test_edit_group_d import clip_inputs, FRAME, FPS, SRC

CFG = edit_config.load()
G, M = CFG["graphics"], CFG["motion"]
THEME = {r: c for r, c in zip(CFG["theme"]["roles"], ["#101820", "#f2f2f2", "#ffffff", "#111111", "#f2a900", "#3fa7d6", "#59cd90", "#ee6352", "#000000", "#0a0f14"])}
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


def talk(text, step=0.4, pause_after=None):
    words, t = [], 0.0
    for i, w in enumerate(text.split()):
        words.append(SimpleNamespace(text=w, start=round(t, 3), end=round(t + step * 0.8, 3)))
        t += step + (pause_after or {}).get(i, 0.0)
    return words


def sentence(a, b, kind="statement", visual="none", objects=(), roles=(), headline=None, idea=None):
    return dict(start_word=a, end_word=b, kind=kind, energy=3, emotion="neutral", visualizable=visual != "none", visual_idea=idea or ("something" if visual != "none" else None), visual_type=visual,
                headline_words=[], punch_candidates=[], words=[dict(i=i, role=r) for i, r in roles], objects=list(objects), headline=headline, punch=None, punch_scores=[])


def tags_of(sentences, key=None):
    first, last = sentences[0], sentences[-1]
    return dict(sentences=sentences, key_point=key or dict(start_word=last["start_word"], end_word=last["end_word"]), beats=[], topic="t")


FILLER = "so this is a long enough sentence to talk about"          # 10 words, no visual
PAUSES = {9: 0.2, 19: 0.2, 29: 0.2, 39: 0.2, 49: 0.2, 59: 0.2, 69: 0.2}


def scenes_for(text, sentences, key=None, busy=(), personality="snappy", seed=1, pauses=PAUSES):
    words = talk(text, pause_after=pauses)
    tags = tags_of(sentences, key)
    total = round((words[-1].end + 1) * FPS)
    ev, notes = graphics.plan_scenes(words, tags, THEME, CFG, seed, FPS, FRAME, total, list(busy), personality)
    return ev, notes, words, tags, total


# ---------- motion presets: Part 10 ----------
def test_every_element_has_a_preset_for_every_personality_and_the_preset_exists():
    people = set(M["table"]["popin"])
    for element, row in M["table"].items():
        assert set(row) == people, element
        assert all(name in M["presets"] for name in row.values()), element
    assert set(M["number_roll"]) == people


def test_entries_last_025_to_06_s_and_exits_are_faster():
    lo, hi = M["entry_s"]
    assert all(lo <= p["duration"] <= hi for p in M["presets"].values())
    assert lo <= M["exit"]["duration"] <= hi or M["exit_s"][0] <= M["exit"]["duration"] <= M["exit_s"][1]
    assert M["exit"]["duration"] < min(p["duration"] for p in M["presets"].values()) + 1e-9


def test_the_same_preset_is_never_used_three_times_in_a_row():
    r, used = edit_config.rng(1, "x"), []
    names = [graphics.preset("popin", "snappy", r, used, CFG)["name"] for _ in range(12)]
    assert all(len(set(names[i:i + M["no_repeat"]])) > 1 for i in range(len(names) - M["no_repeat"] + 1))


def test_the_personality_picks_the_preset():
    r = edit_config.rng(1, "y")
    assert graphics.preset("popin", "snappy", r, [], CFG)["name"] == M["table"]["popin"]["snappy"]
    assert graphics.preset("popin", "smooth", r, [], CFG)["name"] == M["table"]["popin"]["smooth"]


# ---------- cutaway scenes: Part 8 ----------
def test_a_quote_becomes_a_phone_scene_with_words_from_the_transcript():
    text = FILLER + " people write comments like yo I feel bad today ok " + FILLER
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 21, visual="quote"), sentence(22, 31)], key=dict(start_word=22, end_word=31))
    assert len(ev) == 1 and ev[0]["kind"] == "phone_quote" and ev[0]["container"] in G["parts"]["containers_by_kind"]["phone_quote"]
    spoken = {w.text for w in words}
    for it in ev[0]["items"]:
        assert it["text"] and all(t in spoken or t.strip(",.") in spoken for t in it["text"].split())


def test_scene_length_distance_and_share_follow_the_rules():
    sentences = [sentence(0, 9), sentence(10, 19, visual="list"), sentence(20, 29), sentence(30, 39, visual="comparison"), sentence(40, 49), sentence(50, 59, visual="process"), sentence(60, 69)]
    text = " ".join([FILLER] * 7)
    ev, notes, words, tags, total = scenes_for(text, sentences, key=dict(start_word=60, end_word=69))
    assert ev
    for e in ev:
        assert G["cutaway"]["length_s"][0] <= (e["end_frame"] - e["start_frame"]) / FPS <= G["cutaway"]["length_s"][1] + 1e-6
        assert e["start_frame"] / FPS >= G["cutaway"]["first_s"]
    for a, b in zip(ev, ev[1:]):
        assert (b["start_frame"] - a["end_frame"]) / FPS >= G["cutaway"]["face_between_s"]
    assert sum(e["end_frame"] - e["start_frame"] for e in ev) / total <= G["cutaway"]["max_share"] + 1e-9


def test_nothing_cuts_away_in_the_first_second_or_during_the_key_point_unless_it_is_a_number_fact():
    text = " ".join([FILLER] * 3)
    early = scenes_for(text, [sentence(0, 9, visual="list"), sentence(10, 19), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    assert not early[0] and any("first" in n for n in early[1])
    key = scenes_for(text, [sentence(0, 9), sentence(10, 19), sentence(20, 29, visual="comparison")], key=dict(start_word=20, end_word=29))
    assert not key[0] and any("key point" in n for n in key[1])
    num = scenes_for("so " + FILLER + " it costs 5000 dollars a month for sure ok " + FILLER, [sentence(0, 10), sentence(11, 21, kind="number_fact", visual="number"), sentence(22, 32)],
                     key=dict(start_word=11, end_word=21))
    assert num[0] and num[0][0]["kind"] == "number_roll"


def test_a_number_rolls_and_lands_on_the_spoken_number():
    text = FILLER + " it costs 5000 dollars a month for sure ok " + FILLER
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 20, kind="number_fact", visual="number"), sentence(21, 30)], key=dict(start_word=21, end_word=30))
    n = ev[0]["number"]
    word = next(i for i, w in enumerate(words) if w.text == "5000")
    assert n["value"] == 5000 and n["roll_to"] == round(words[word].start * FPS) and n["roll_from"] < n["roll_to"] and n["label"].startswith("dollars")
    assert ev[0]["container"] in G["parts"]["containers_by_kind"]["number_roll"]


def test_a_comparison_is_cut_at_its_marker():
    text = FILLER + " staying home is better than going out every night ok " + FILLER
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 21, kind="comparison", visual="comparison"), sentence(22, 31)], key=dict(start_word=22, end_word=31))
    halves = {i["side"]: i["text"] for i in ev[0]["items"]}
    assert "better" in halves["left"] and halves["right"].startswith("going")


def test_list_items_appear_on_their_word_two_frames_early_and_are_spaced():
    text = FILLER + " we need sleep, water, food and rest ok yes " + FILLER
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 21, visual="list", kind="list_item"), sentence(22, 31)], key=dict(start_word=22, end_word=31))
    items = ev[0]["items"]
    assert len(items) >= G["cutaway"]["min_items"]
    first_words = [round(w.start * FPS) - G["lead_frames"] for w in words]
    assert all(it["at_frame"] in first_words for it in items)
    assert all((b["at_frame"] - a["at_frame"]) / FPS >= G["cutaway"]["build_gap_s"] for a, b in zip(items, items[1:]))


def test_a_photo_without_a_stock_library_falls_back_to_a_text_scene_and_says_so():
    text = " ".join([FILLER] * 3)
    ev, notes, *_ = scenes_for(text, [sentence(0, 9), sentence(10, 19, visual="photo", headline="the old house"), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    assert ev and ev[0]["kind"] == "fullscreen_text" and ev[0]["title"] and any("no stock photos" in n for n in notes)


def test_a_scene_does_not_start_where_another_camera_effect_is():
    text = " ".join([FILLER] * 3)
    sents = [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29)]
    ev, notes, *_ = scenes_for(text, sents, key=dict(start_word=20, end_word=29), busy=[(0, 10 ** 6)])
    assert not ev and any("another camera effect" in n for n in notes)


def test_scenes_keep_to_their_band_and_use_theme_roles_only():
    text = " ".join([FILLER] * 3)
    ev, *_ = scenes_for(text, [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    x0, y0, x1, y1 = ev[0]["area"]
    assert y1 <= G["cutaway"]["area"]["bottom"] * FRAME[1] + 1 and y0 >= G["cutaway"]["area"]["top"] * FRAME[1] - 1 and 0 < x0 < x1 < FRAME[0]
    colours = {ev[0]["background"]["from_colour"], ev[0]["background"]["to_colour"]} | {b["colour"] for b in ev[0]["background"]["blobs"]}
    assert colours <= set(THEME.values())


def test_scenes_are_the_same_for_the_same_seed_and_vary_with_it():
    text = " ".join([FILLER] * 3)
    sents = [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29)]
    a, b = scenes_for(text, sents, key=dict(start_word=20, end_word=29))[0], scenes_for(text, sents, key=dict(start_word=20, end_word=29))[0]
    assert a == b
    seen = {(e["container"], tuple(e["decor"])) for s in range(1, 25) for e in scenes_for(text, sents, key=dict(start_word=20, end_word=29), seed=s)[0]}
    assert len(seen) > 3


def test_a_scene_starts_in_a_gap_between_words():
    text = " ".join([FILLER] * 3)
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    found = [g for g, _ in graphics.gaps(words, FPS, CFG)]
    assert ev[0]["start_frame"] in found and ev[0]["end_frame"] in found


# ---------- transitions: Part 11 ----------
def test_transitions_are_6_to_10_frames_and_never_repeat_a_non_hard_one():
    text = " ".join([FILLER] * 7)
    sentences = [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29), sentence(30, 39, visual="process"), sentence(40, 49), sentence(50, 59, visual="quote"), sentence(60, 69)]
    ev, notes, words, tags, total = scenes_for(text, sentences, key=dict(start_word=60, end_word=69), personality="smooth")
    rows = graphics.plan_transitions(ev, tags, words, [], "smooth", CFG, 1, FPS)
    assert rows
    for r in rows:
        assert r["kind"] == "hard_cut" or G["transition"]["frames"][0] <= r["frames"] <= G["transition"]["frames"][1]
    kinds = [r["kind"] for r in rows if r["role"] != "into_key_point"]
    assert all(a != b or a == "hard_cut" for a, b in zip(kinds, kinds[1:]))
    assert all(sc["transition_in"]["role"] == "face_to_scene" and sc["transition_out"]["role"] == "scene_to_face" for sc in ev)


def test_snappy_gets_a_flash_into_the_key_point_and_smooth_does_not():
    text = " ".join([FILLER] * 3)
    ev, notes, words, tags, total = scenes_for(text, [sentence(0, 9), sentence(10, 19), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    snappy = graphics.plan_transitions([], tags, words, [], "snappy", CFG, 1, FPS)
    smooth = graphics.plan_transitions([], tags, words, [], "smooth", CFG, 1, FPS)
    assert [r["kind"] for r in snappy] == ["flash_cut"] and snappy[0]["start_frame"] == round(words[20].start * FPS) - G["lead_frames"] and not smooth


def test_every_transition_the_tables_name_has_a_style():
    t = G["transition"]
    named = {k for row in (t["face_to_scene"], t["scene_to_face"]) for v in row.values() for k in v} | set(t["scene_to_scene"])
    assert named <= set(t["styles"])


# ---------- pop-ins: Part 9 ----------
def popin_setup(words_text, objects, roles=(), cap_events=(), windows=(), personality="snappy"):
    words = talk(words_text)
    tags = tags_of([sentence(0, len(words) - 1, objects=objects, roles=roles)])
    _, _, report, face, faces, total = clip_inputs()
    camera = framing.camera_matrix(dict(zoom=[], shake=[], face_track=[[0.5, 0.4]] * total, initial_scale=1.0), SRC, FRAME, FPS)
    ctx = dict(shots=face["shots"], zones=[], source=SRC, frame=FRAME)
    return graphics.plan_popins(words, tags, THEME, CFG, 1, FPS, FRAME, ctx, camera, list(cap_events), list(windows), [], personality, total) + (words, ctx)


def test_an_object_gets_a_matching_icon_that_is_clear_of_the_face():
    ev, notes, words, ctx = popin_setup("we all love money so much it is true " + "x " * 10, [dict(i=3, name="money", kind="thing")])
    assert len(ev) == 1 and ev[0]["kind"] == "icon" and ev[0]["icon"]["paths"] and ev[0]["icon"]["id"].startswith("tabler:")
    start = round(words[3].start * FPS) - G["lead_frames"]
    assert ev[0]["start_frame"] == start and G["popin"]["stay_s"][0] <= (ev[0]["end_frame"] - start) / FPS <= G["popin"]["stay_s"][1] + 1e-6
    box = ev[0]["box"]
    face = captions.to_frame(ctx["shots"][0]["face_box"], SRC, *FRAME)
    assert not (box[0] < face[2] and face[0] < box[2] and box[1] < face[3] and face[1] < box[3])
    assert ev[0]["placement"] in G["popin"]["placement"]


def test_a_name_gets_a_name_chip_with_its_label():
    ev, notes, words, ctx = popin_setup("my friend michael told me so " + "x " * 10, [], roles=[(2, "name")])
    assert ev and ev[0]["kind"] == "name_chip" and ev[0]["label"] == "michael"


def test_no_icon_is_better_than_a_wrong_one():
    ev, notes, *_ = popin_setup("a qwertyuiop is here today " + "x " * 10, [dict(i=1, name="qwertyuiop", kind="thing")])
    assert not ev and any("no icon in the library" in n for n in notes)


def test_pop_ins_are_3_seconds_apart_one_at_a_time_and_emoji_need_a_direction():
    ev, notes, words, ctx = popin_setup("money fire love time " + "x " * 10, [dict(i=0, name="money", kind="thing"), dict(i=1, name="fire", kind="thing")])
    assert len(ev) == 1 and any("less than" in n for n in notes)
    ev2, *_ = popin_setup("we feel so happy today " + "x " * 10, [dict(i=3, name="happy", kind="feeling")])
    assert not any(e["icon"] and e["icon"]["id"].startswith("emoji") for e in ev2)


def test_a_pop_in_ends_when_a_scene_starts_and_is_skipped_when_it_would_be_too_short():
    words = talk("we all love money so much " + "x " * 10)
    at = round(words[3].start * FPS)
    ev, notes, *_ = popin_setup("we all love money so much " + "x " * 10, [dict(i=3, name="money", kind="thing")], windows=[(at + round(1.2 * FPS), at + 300)])
    assert ev and ev[0]["end_frame"] <= at + round(1.2 * FPS)
    ev, notes, *_ = popin_setup("we all love money so much " + "x " * 10, [dict(i=3, name="money", kind="thing")], windows=[(at + FPS // 4, at + 300)])
    assert not ev and any("starts less than" in n for n in notes)


def test_a_pop_in_keeps_off_a_caption():
    cap = dict(start_frame=0, end_frame=10 ** 6, box=[0, 0, FRAME[0], FRAME[1]])
    ev, notes, *_ = popin_setup("we all love money so much " + "x " * 10, [dict(i=3, name="money", kind="thing")], cap_events=[cap])
    assert not ev and any("no free place" in n for n in notes)


# ---------- the clip ----------
def test_the_clip_gets_one_phone_scene_and_the_key_point_is_left_alone():
    words, tags, report, face, faces, total = clip_inputs()
    res = framing.plan_camera(words, tags, [], faces, face, report, CFG, 1, FPS, FRAME, total, lambda a, b: True)
    busy = [(e["start_frame"], e["end_frame"]) for e in res["cutout"] + res["blur"]]
    ev, notes = graphics.plan_scenes(words, tags, THEME, CFG, 1, FPS, FRAME, total, busy, res["personality"])
    assert [e["kind"] for e in ev] == ["phone_quote"] and any("key point" in n for n in notes)
    key = round(words[tags["key_point"]["start_word"]].start * FPS)
    assert all(e["end_frame"] <= key for e in ev)


# ---------- rendering ----------
def tiny(events, n=30):
    cfg = CFG
    tl = timeline.build(events, FPS, (270, 480), n / FPS, "x.mp4", 1, "t", THEME, cfg, source_size=(270, 480))
    tl["duration_frames"], tl["duration"] = n, n / FPS
    return tl


def test_the_scene_project_is_built_from_the_timeline_alone(tmp_path):
    ev, *_ = scenes_for(" ".join([FILLER] * 3), [sentence(0, 9), sentence(10, 19, visual="list", kind="list_item"), sentence(20, 29)], key=dict(start_word=20, end_word=29))
    graphics.plan_transitions(ev, tags_of([sentence(0, 9)]), talk(FILLER), [], "snappy", CFG, 1, FPS)
    tl = tiny(ev)
    project = edit_render.write_project(tl, tmp_path, CFG, "scene")
    html = (project / "index.html").read_text(encoding="utf-8")
    assert '"scene"' in html and "whip_pan" in html and "{{" not in html and "--accent" in html


@needs_ffmpeg
@pytest.mark.skipif(not (ROOT / "node_modules" / ".bin").exists(), reason="HyperFrames is not installed")
def test_a_scene_really_covers_the_picture_and_a_popin_really_draws(tmp_path):
    import cv2
    import numpy as np
    from pipeline import schema
    rules = schema.load_rules()
    video = synth(tmp_path / "v.mp4", seconds=2, tone=True, size="270x480")
    scene = dict(type="scene", id="s", layer="scene", kind="list_build", container="card", decor=["shadow"], start_frame=6, end_frame=54, area=[16, 60, 254, 280],
                 background=dict(from_colour="#101820", to_colour="#0a0f14", blobs=[]), px=24, number_px=60, title_px=40, source=dict(sentence=0), motion=dict(item=dict(name="fade", **M["presets"]["fade"])),
                 items=[dict(text="alpha beta", at_frame=8, side=None), dict(text="gamma delta", at_frame=16, side=None)], reason="t",
                 transition_in=dict(kind="hard_cut", frames=0), transition_out=dict(kind="hard_cut", frames=0))
    pop = dict(type="popin", id="p", layer="front", kind="name_chip", label="Michael", concept="m", icon=None, start_frame=0, end_frame=50, box=[20, 300, 200, 350], placement="top_corner", label_px=20, colour="#f2a900", text_colour="#111111",
               chip=G["popin"]["chip"], motion=dict(name="fade", **M["presets"]["fade"]), reason="t")
    tl = tiny([scene, pop], n=60)
    base, mask = edit_frames.render(video, tl, tmp_path, CFG, None, rules)
    layer_files = edit_render.layers(tl, tmp_path, rules, CFG)
    assert set(layer_files) == {"scene", "front"}
    out = edit_render.final(video, base, mask, layer_files, tl, tmp_path / "f.mp4", rules)
    plain = cv2.imread(str(edit_render.still(video, 1.0, tmp_path / "p.png")))
    got = cv2.imread(str(edit_render.still(out, 1.0, tmp_path / "g.png")))
    assert np.abs(got[60:280].astype(int) - plain[60:280].astype(int)).mean() > 20            # the scene hides the grey picture
    early = cv2.imread(str(edit_render.still(out, 0.1, tmp_path / "e.png")))
    assert np.abs(early[300:350].astype(int) - plain[300:350].astype(int)).mean() > 1         # the chip over the plain picture


# ---------- golden ----------
GOLD = ROOT / "tests" / "golden" / "E"


def test_the_golden_timeline_has_scenes_and_transitions_that_follow_the_rules():
    if not (GOLD / "timeline.json").exists():
        pytest.skip("no golden run yet")
    tl = read_json(GOLD / "timeline.json")
    scenes = [e for e in tl["events"] if e["type"] == "scene"]
    assert scenes and all(e["transition_in"]["kind"] in G["transition"]["styles"] for e in scenes)
    for e in scenes:
        assert G["cutaway"]["length_s"][0] <= (e["end_frame"] - e["start_frame"]) / tl["fps"] <= G["cutaway"]["length_s"][1] + 1e-6
    assert sum(e["end_frame"] - e["start_frame"] for e in scenes) / tl["duration_frames"] <= G["cutaway"]["max_share"]
