"""EDITING_RULES.md Parts 15 and 26: pipeline/edit_qc.py on small synthetic timelines, each one breaking exactly one rule."""
import copy

from pipeline import edit_config, edit_qc, report
from pipeline.schema import ROOT

CFG = edit_config.load()
W, H, FPS = 1080, 1920, 30
ROLES = {r: c for r, c in zip(CFG["theme"]["roles"], ["#101820", "#f2f2f2", "#ffffff", "#111111", "#f2a900", "#3fa7d6", "#59cd90", "#ee6352", "#000000", "#0a0f14"])}
FACES = dict(shots=[dict(start=0.0, end=60.0, face_box=[0.35, 0.2, 0.65, 0.35], head_top_y=0.18, near_face=[])])   # the face is at y 346-672 px
INPUT = dict(existing_cuts=[], burned_in_text=dict(no_caption_zones=[]))
GOOD_BOX = [300, 1260, 780, 1340]   # lower third, inside the safe zones, below the face
MOTION = CFG["motion"]


def word(i, a, b, role="text_on_video"):
    return dict(i=i, text=f"w{i}", colour_role=role, box_role=None, start_frame=a, end_frame=b)


def caption(n, a, b, box=None, ratio=7.0, fix="none"):
    return dict(type="caption_group", id=f"caption_{n}", start_frame=a, end_frame=b, box=list(box or GOOD_BOX), centre_y=(GOOD_BOX[1] + GOOD_BOX[3]) / 2, position="lower third", lines=[[n]],
                words=[word(n, a, a + 6)], contrast=dict(background=dict(mean_luminance=0.2, std=0.05), ratio_before=ratio, ratio_after=ratio, fix=fix), fix_style={})


def popin(n, a, b, box, motion="scale_pop"):
    return dict(type="popin", id=f"popin_{n}", start_frame=a, end_frame=b, box=list(box), motion=dict(name=motion, **MOTION["presets"][motion]))


def transition(n, kind, role, start, frames):
    return dict(type="transition", id=f"transition_{n}", kind=kind, role=role, start_frame=start, end_frame=start + frames, frames=frames)


def scene(n, a, b, kind="list_build", preset="slide_up_blur", tin=None, tout=None):
    return dict(type="scene", id=f"scene_{n}", kind=kind, start_frame=a, end_frame=b, motion=dict(item=dict(name=preset, **MOTION["presets"][preset])), transition_in=tin, transition_out=tout)


def timeline(*events, seconds=60, words=()):
    return dict(fps=FPS, width=W, height=H, duration_frames=seconds * FPS, source_size=[W, H], initial_scale=1.0, face_track=[], roles=dict(ROLES), events=sorted(events, key=lambda e: e["start_frame"]))


def qc(tl, faces=FACES, inp=INPUT):
    return edit_qc.run(tl, faces, inp, CFG)


def of(result, check, status=None):
    return [r for r in result["results"] if r["check"] == check and (status is None or r["status"] == status)]


def ids(tl):
    return {e["id"] for e in tl["events"]}


def test_a_clean_timeline_passes_every_check():
    tl = timeline(caption(0, 30, 60), caption(1, 70, 100), popin(0, 120, 180, [800, 250, 1000, 450]), scene(0, 300, 420))
    r = qc(tl)
    assert r["ok"] and r["fixed"] == 0
    assert {x["check"] for x in r["results"]} >= {"overlap", "safe_zones", "element_over_face", "contrast", "scene_share", "caption_off_screen", "transitions"}
    assert all(x["status"] == "pass" for x in r["results"])


def test_a_popin_over_a_caption_is_dropped():
    tl = timeline(caption(0, 30, 90), popin(0, 40, 100, [400, 1250, 600, 1350]))
    r = qc(tl)
    assert of(r, "overlap", "auto-fixed") and "popin_0" not in ids(tl) and "caption_0" in ids(tl)


def test_two_captions_on_screen_together_are_trimmed_but_not_when_a_word_would_be_cut():
    a, b = caption(0, 30, 90), caption(1, 60, 120)
    tl = timeline(a, b)
    assert of(qc(tl), "overlap", "auto-fixed") and a["end_frame"] == 60
    late = caption(0, 30, 90)
    late["words"] = [word(0, 70, 85)]                       # the first group's last word starts after the second group does
    r = qc(timeline(late, caption(1, 60, 120)))
    assert of(r, "overlap", "warn") and late["end_frame"] == 90


def test_a_caption_that_meets_a_headline_moves_to_a_free_place():
    head = dict(type="headline", id="headline_0", start_frame=30, end_frame=90, headline_block=dict(box=[100, 1200, 980, 1400], centre_y=1300))
    cap = caption(0, 30, 90)
    r = qc(timeline(cap, head))
    assert of(r, "overlap", "auto-fixed") and not edit_qc.hit(cap["box"], head["headline_block"]["box"])
    assert cap["centre_y"] == (cap["box"][1] + cap["box"][3]) / 2
    assert edit_qc.hit([0, 0, 1, 1], [0, 0, 1, 1]) and not edit_qc.hit([0, 0, 1, 1], [1, 0, 2, 1])


def test_two_headlines_that_overlap_only_warn():
    one = dict(type="headline", id="headline_0", start_frame=30, end_frame=90, headline_block=dict(box=[100, 1200, 980, 1400], centre_y=1300))
    two = dict(type="headline", id="headline_1", start_frame=60, end_frame=120, headline_block=dict(box=[100, 1300, 980, 1500], centre_y=1400))
    assert of(qc(timeline(one, two)), "overlap", "warn")


def test_contrast_below_the_minimum_is_fixed_with_a_stronger_fix_or_warned():
    bad = caption(0, 30, 90, ratio=2.0)
    r = qc(timeline(bad))
    assert of(r, "contrast", "auto-fixed") and bad["contrast"]["ratio_after"] >= CFG["contrast"]["min_ratio"] and bad["fix_style"]
    white = caption(0, 30, 90, ratio=2.0)
    white["contrast"]["background"] = dict(mean_luminance=0.95, std=0.05)   # a bright wall behind white text: only the dark box helps
    white["contrast"]["ratio_before"] = white["contrast"]["ratio_after"] = 1.1
    r = qc(timeline(white))
    assert of(r, "contrast", "auto-fixed") and white["contrast"]["fix"] == "box" and "box" in white["fix_style"]
    unchecked = caption(0, 30, 90)
    unchecked["contrast"].update(ratio_before=None, ratio_after=None)
    assert of(qc(timeline(unchecked)), "contrast", "warn")


def test_a_caption_outside_the_safe_zone_is_moved_inside_and_a_popin_is_dropped():
    low = caption(0, 30, 90, box=[300, 1700, 780, 1780])           # the bottom 18% is not safe
    pop = popin(0, 120, 180, [800, 40, 1000, 240])                  # the top 12% is not safe
    tl = timeline(low, pop)
    r = qc(tl)
    safe = edit_qc.Context(tl, FACES, INPUT, CFG, False).safe()
    assert len(of(r, "safe_zones", "auto-fixed")) == 2 and not edit_qc.outside(low["box"], safe, 0.01) and "popin_0" not in ids(tl)


def test_a_caption_wider_than_the_safe_zone_only_warns():
    wide = caption(0, 30, 90, box=[20, 1260, 1060, 1340])
    assert of(qc(timeline(wide)), "safe_zones", "warn")


def test_a_caption_off_the_frame_is_moved_back():
    off = caption(0, 30, 90, box=[900, 1260, 1380, 1340])
    r = qc(timeline(off))
    assert of(r, "caption_off_screen", "auto-fixed") and off["box"][2] <= W


def test_a_popin_over_the_face_is_dropped_and_a_caption_over_the_face_moves():
    tl = timeline(popin(0, 30, 90, [400, 400, 600, 600]), caption(0, 120, 180, box=[300, 400, 780, 480]))
    r = qc(tl)
    fixed = of(r, "element_over_face", "auto-fixed")
    assert len(fixed) == 2 and "popin_0" not in ids(tl)
    cap = next(e for e in tl["events"] if e["id"] == "caption_0")
    assert cap["box"][1] > 672 or cap["box"][3] < 346                # it is clear of the face (346-672 px)


def test_a_text_behind_headline_may_cover_the_face_a_plain_one_only_warns():
    behind = dict(type="cutout", kind="text_behind", id="cutout_0", start_frame=30, end_frame=90, headline_block=dict(box=[100, 400, 980, 600], centre_y=500))
    front = dict(type="headline", id="headline_0", start_frame=120, end_frame=180, headline_block=dict(box=[100, 400, 980, 600], centre_y=500))
    r = qc(timeline(behind, front))
    warned = of(r, "element_over_face", "warn")
    assert len(warned) == 1 and warned[0]["ids"] == ["headline_0"]


def test_an_object_at_the_face_and_a_watermark_zone_are_kept_clear():
    faces = dict(shots=[dict(FACES["shots"][0], near_face=[dict(label="microphone", box=[0.1, 0.65, 0.5, 0.75], uncertain=False)])])
    tl = timeline(popin(0, 30, 90, [200, 1260, 400, 1400]))
    assert of(qc(tl, faces), "element_over_face", "auto-fixed")
    inp = dict(existing_cuts=[], burned_in_text=dict(no_caption_zones=[dict(start=0, end=60, box=[0.25, 0.6, 0.75, 0.75], source="found in this shot")]))
    stuck = caption(0, 30, 90)
    r = qc(timeline(stuck), inp=inp)
    assert of(r, "watermark_zone", "auto-fixed") and not edit_qc.hit(stuck["box"], [270, 1152, 810, 1440])


def test_a_second_popin_on_screen_or_too_soon_is_dropped_and_many_starts_in_one_window_warn():
    tl = timeline(popin(0, 30, 90, [800, 250, 1000, 450]), popin(1, 60, 120, [100, 250, 300, 450]), popin(2, 100, 160, [800, 250, 1000, 450]), popin(3, 400, 460, [800, 250, 1000, 450]))
    r = qc(tl)
    assert len(of(r, "too_many_elements", "auto-fixed")) == 2 and ids(tl) == {"popin_0", "popin_3"}
    crowd = timeline(*[caption(n, 30, 60 + n, box=[300, 1260 + n * 90, 780, 1330 + n * 90]) for n in range(CFG["motion"]["max_same_window"] + 1)])
    assert of(qc(crowd), "too_many_elements", "warn")


def test_cutaways_over_the_share_are_dropped_from_the_end_with_their_transitions():
    tin, tout = transition(0, "whip_pan", "face_to_scene", 300, 8), transition(1, "blur_dissolve", "scene_to_face", 1000, 8)
    tl = timeline(scene(0, 60, 240, kind="list_build"), scene(1, 300, 1008, kind="phone_quote", tin=tin, tout=tout), tin, tout, seconds=60)   # 6 s + 23.6 s of 60 s
    r = qc(tl)
    assert of(r, "scene_share", "auto-fixed") and ids(tl) == {"scene_0"}
    share = sum(e["end_frame"] - e["start_frame"] for e in tl["events"] if e["type"] == "scene") / tl["duration_frames"]
    assert share <= CFG["graphics"]["cutaway"]["max_share"]


def test_face_time_first_second_length_and_gap_between_cutaways():
    early = scene(0, 10, 100)                                  # starts inside the first second
    short = scene(1, 200, 230, kind="phone_quote")            # 1 s long
    close = scene(2, 240, 400, kind="card_stack")             # 0.33 s after the last one
    r = qc(timeline(early, short, close))
    reasons = " | ".join(x["reason"] for x in of(r, "min_face_time", "warn"))
    assert "first" in reasons and "long (allowed" in reasons and "of face between" in reasons
    assert not of(qc(timeline(scene(0, 300, 420))), "min_face_time", "warn")


def test_a_preset_three_times_in_a_row_is_swapped_and_neighbouring_templates_warn():
    tl = timeline(*[popin(n, 100 + n * 300, 160 + n * 300, [800, 250, 1000, 450]) for n in range(3)])
    r = qc(tl)
    names = [e["motion"]["name"] for e in tl["events"]]
    assert of(r, "duplicate_presets", "auto-fixed") and len(set(names)) > 1 and names[:2] == ["scale_pop"] * 2
    twins = timeline(scene(0, 300, 420, kind="list_build", preset="fade"), scene(1, 600, 720, kind="list_build", preset="fade_rise"))
    assert of(qc(twins), "duplicate_presets", "warn")


def test_transition_length_two_in_a_row_and_a_cut_inside_a_word():
    long = transition(0, "whip_pan", "face_to_scene", 300, 20)
    same = transition(1, "whip_pan", "face_to_scene", 600, 8)
    sc = scene(0, 300, 320, tin=long)
    r = qc(timeline(long, same, sc))
    reasons = [x["reason"] for x in of(r, "transitions", "auto-fixed")]
    lo, hi = CFG["graphics"]["transition"]["frames"]
    assert long["frames"] == hi and long["end_frame"] == 300 + hi and sc["transition_in"]["frames"] == hi      # the copy inside the scene follows
    assert same["kind"] == "hard_cut" and same["end_frame"] == same["start_frame"] and len(reasons) == 2
    inside = transition(0, "whip_pan", "face_to_scene", 303, 8)
    talk = caption(0, 290, 330)
    talk["words"] = [word(0, 295, 312)]
    r = qc(timeline(inside, talk))
    assert of(r, "transitions", "warn") and "inside the word" in of(r, "transitions", "warn")[0]["reason"]


def test_a_scene_to_face_transition_keeps_its_cut_when_shortened():
    out = transition(0, "blur_dissolve", "scene_to_face", 400, 3)
    qc(timeline(out))
    lo = CFG["graphics"]["transition"]["frames"][0]
    assert out["end_frame"] == 403 and out["frames"] == lo and out["start_frame"] == 403 - lo


def test_a_zoom_across_a_cut_that_was_in_the_clip_warns():
    zoom = dict(type="zoom", id="zoom_0", kind="punch", start_frame=300, end_frame=330, from_scale=1.0, to_scale=1.2, ease="none")
    hold = dict(zoom, id="zoom_1", start_frame=400, end_frame=430, to_scale=1.0)
    inp = dict(INPUT, existing_cuts=[10.5, 14.0])                # frame 315 is inside the first move; the second move does not move
    r = qc(timeline(zoom, hold), inp=inp)
    assert [x["ids"] for x in of(r, "existing_cuts", "warn")] == [["zoom_0"]]


def test_a_caption_with_no_free_place_is_a_warning_not_a_silent_pass():
    cap = caption(0, 30, 90, box=[300, 1260, 780, 1340])
    blocker = dict(type="headline", id="headline_0", start_frame=30, end_frame=90, headline_block=dict(box=[0, 100, 1080, 1800], centre_y=950))   # nothing is free
    r = qc(timeline(cap, blocker))
    assert of(r, "overlap", "warn")


def test_the_report_section_lists_warnings_fixes_and_passes():
    tl = timeline(caption(0, 30, 90), popin(0, 40, 100, [400, 1250, 600, 1350]), popin(1, 500, 560, [800, 40, 1000, 240]))
    r = qc(tl)
    text = report.qc_section(r)
    assert text.startswith("## Quality checks") and "**Fixed automatically**" in text and "**Passed**" in text and "popin_0" in text


def test_edit_mode_calls_qc_before_it_saves_and_renders_and_report_gets_the_section():
    src = (ROOT / "pipeline" / "edit_mode.py").read_text(encoding="utf-8")
    assert src.index("edit_qc.run") < src.index('timeline_mod.save(out / "timeline.json"') < src.index("edit_frames.render") and "report_md.qc_section(qc)" in src
    assert src.index("report_md.qc_section(qc)") > src.index("report_md.graphics_section")


def test_scene_mode_qc_is_untouched():
    import subprocess
    out = subprocess.run(["git", "diff", "--stat", "--", "pipeline/qc.py"], capture_output=True, text=True, cwd=ROOT).stdout
    assert out.strip() == ""


def test_the_same_timeline_gives_the_same_answer_twice():
    tl = timeline(caption(0, 30, 90), popin(0, 40, 100, [400, 1250, 600, 1350]), scene(0, 300, 420))
    a, b = qc(copy.deepcopy(tl)), qc(copy.deepcopy(tl))
    assert a == b
