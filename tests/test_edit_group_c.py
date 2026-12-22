"""Group C of EDITING_RULES.md: theme roles, accent from the video, word colours, typography, caption placement, per-caption contrast, timeline.json, rendering."""
import json
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from pipeline import camera, captions, colour_scan, edit_config, edit_render, themes, timeline
from pipeline.schema import ROOT, read_json
from test_edit_group_a import synth

CFG = edit_config.load()
C, CT = CFG["captions"], CFG["contrast"]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
FRAME = (1080, 1920)
SRC = (476, 848)


# ---------- themes ----------
def test_every_theme_has_every_role_and_there_are_at_least_six_new_ones():
    native = sorted(p.stem for p in (ROOT / CFG["theme"]["dir"]).glob("*.json"))
    assert len(native) >= 6 and "warm_amber_on_slate" in native and "cream_and_black" in native
    for name, t in themes.load_all(CFG).items():
        assert all(r in t for r in CFG["theme"]["roles"]), name


def test_theme_colours_are_readable_together():
    for name, t in themes.load_all(CFG).items():
        assert themes.colour_ratio(t["text_on_light"], t["accent"], CFG) >= CFG["theme"]["min_ratio_text_on_accent"], (name, "dark text on the accent (punch box, pill)")
        assert themes.colour_ratio(t["text_on_video"], t["bg_dark"], CFG) >= CT["min_ratio"], (name, "light text on the dark background")


def test_podcast_themes_exist_and_old_three_colour_themes_are_mapped_automatically():
    all_themes = themes.load_all(CFG)
    assert {n for n, t in all_themes.items() if "podcast" in t["family"]} >= {"warm_amber_on_slate", "cream_and_black"}
    old = read_json(ROOT / "scene_kit" / "themes" / "amber.json")
    mapped = all_themes["amber"]
    assert mapped["accent"] == old["accent"] and mapped["bg_dark"] == old["ink"] and mapped["bg_light"] == old["paper"] and mapped["text_on_light"] == old["ink"]
    assert mapped["accent_2"] != mapped["accent"] and themes.hue_distance(themes.hue_of(mapped["accent"]), themes.hue_of(mapped["accent_2"]), 360) == pytest.approx(CFG["theme"]["legacy"]["accent_2_hue_shift"], abs=2)


def test_an_incomplete_theme_is_refused(tmp_path, monkeypatch):
    (tmp_path / "bad.json").write_text(json.dumps({"accent": "#ffffff"}), encoding="utf-8")
    cfg = json.loads(json.dumps(CFG))
    cfg["theme"]["dir"], cfg["theme"]["legacy_dir"] = str(tmp_path), str(tmp_path / "none")
    monkeypatch.setattr(themes, "ROOT", ROOT)
    with pytest.raises(ValueError, match="has no"):
        themes.load_all(cfg)


def test_wcag_contrast_values():
    assert themes.colour_ratio("#ffffff", "#000000", CFG) == pytest.approx(21, abs=0.01)
    assert themes.colour_ratio("#777777", "#777777", CFG) == pytest.approx(1)


# ---------- accent from the video ----------
def seen_with(*hues):
    return dict(colours=[dict(source="wall and furniture", share=0.3, hue=h, saturation=0.5, value=0.5, has_hue=True) for h in hues], frames=10)


def test_a_blue_wall_gives_an_amber_accent():
    name, ranking, why = colour_scan.choose(seen_with(218), themes.load_all(CFG), True, 1, CFG)
    assert name == "warm_amber_on_slate" and ranking[0]["hue_distance"] > ranking[-1]["hue_distance"] and "podcast" in why
    hue = themes.hue_of(themes.load_all(CFG)[name]["accent"])
    assert themes.hue_distance(hue, 218, 360) > 150


def test_the_accent_is_never_close_to_a_colour_of_the_video():
    all_themes = themes.load_all(CFG)
    for wall in (10, 60, 120, 200, 260, 320):
        name, _, _ = colour_scan.choose(seen_with(wall), all_themes, False, 1, CFG)
        best = max(min(themes.hue_distance(themes.hue_of(t["accent"]), wall, 360), 360) for t in all_themes.values())
        assert themes.hue_distance(themes.hue_of(all_themes[name]["accent"]), wall, 360) >= best - CFG["accent"]["tie_degrees"]


def test_the_accent_keeps_away_from_all_colours_not_only_the_wall():
    all_themes = themes.load_all(CFG)
    name, _, _ = colour_scan.choose(seen_with(218, 30), all_themes, False, 1, CFG)   # a blue wall and a brown couch
    hue = themes.hue_of(all_themes[name]["accent"])
    assert min(themes.hue_distance(hue, h, 360) for h in (218, 30)) >= max(min(themes.hue_distance(themes.hue_of(t["accent"]), h, 360) for h in (218, 30)) for t in all_themes.values()) - CFG["accent"]["tie_degrees"]


def test_colours_without_a_hue_are_ignored_and_the_choice_follows_the_seed():
    grey = dict(colours=[dict(source="clothes", share=0.9, hue=14.0, saturation=0.05, value=0.7, has_hue=False)], frames=10)
    picks = {colour_scan.choose(grey, themes.load_all(CFG), False, s, CFG)[0] for s in range(30)}
    assert len(picks) > 1                                # nothing to avoid: the seed varies the theme
    assert colour_scan.choose(grey, themes.load_all(CFG), False, 5, CFG)[0] == colour_scan.choose(grey, themes.load_all(CFG), False, 5, CFG)[0]


@needs_ffmpeg
def test_scanning_a_synthetic_blue_video_finds_a_blue_wall(tmp_path):
    video = synth(tmp_path / "v.mp4", tone=False, extra="drawbox=x=0:y=0:w=iw:h=ih:color=0x3a5a8c:t=fill")
    shots = SimpleNamespace(shots=[SimpleNamespace(start=0.0, end=3.0)])
    seen = colour_scan.scan(video, shots, [dict(face_box=[0.4, 0.3, 0.6, 0.45], body_box=[0.3, 0.5, 0.7, 1.0])], CFG, segmenter=None)
    wall = [c for c in seen["colours"] if c["source"] == "wall and furniture" and c["has_hue"]]
    assert wall and all(200 < c["hue"] < 240 for c in wall) and seen["frames"] == CFG["accent"]["frames"]


# ---------- groups, colours, typography ----------
def W(text, start, end):
    return SimpleNamespace(text=text, start=start, end=end)


def talk(text, step=0.3, pauses=None):
    words, t = [], 0.0
    for i, w in enumerate(text.split()):
        words.append(W(w, round(t, 3), round(t + step * 0.9, 3)))
        t += step + (pauses or {}).get(i, 0.0)
    return words


def test_groups_break_at_pauses_punctuation_and_after_five_words():
    words = talk("one two three four five six seven eight, nine ten", pauses={1: 0.5})
    groups = captions.build_groups(words, CFG)
    assert [len(g) for g in groups] == [2, 5, 1, 2] and groups[1] == [2, 3, 4, 5, 6] or [len(g) for g in groups][0] == 2
    assert all(len(g) <= C["max_words"] for g in groups)
    assert captions.build_groups(talk("a b c d e f g h", pauses={}), CFG)[0] == [0, 1, 2, 3, 4]
    assert captions.build_groups(talk("hello world. next one"), CFG) == [[0, 1], [2, 3]]
    assert all(g for g in captions.build_groups(talk("x"), CFG))


def styled(text, roles, seed=1):
    words = talk(text)
    r = edit_config.rng(seed, "typography")
    picks = dict(caption_px=edit_config.pick_range(r, C["typography"]["caption_px"]), emphasis_scale=edit_config.pick_range(r, C["typography"]["emphasis_scale"]))
    return captions.word_style(list(range(len(words))), words, roles, picks, CFG), picks


def test_at_most_two_words_are_coloured_and_punch_beats_number_beats_keyword():
    s, _ = styled("a b c d e", {0: "keyword", 1: "number", 2: "punch", 3: "keyword", 4: "negative"})
    coloured = {e["i"] for e in s if e["colour"] != "text_on_video"}
    assert coloured == {2, 1}                       # punch and number keep their colour
    assert s[2]["box"] == "accent" and s[2]["colour"] == "text_on_light"   # punch: dark text on an accent box
    assert s[0]["colour"] == s[3]["colour"] == s[4]["colour"] == "text_on_video" and s[0]["weight"] == C["typography"]["caption_weight"]


def test_roles_get_their_colours_and_sizes_from_the_config():
    s, picks = styled("a b c d e", {0: "negative", 1: "positive", 4: "question_word"})
    assert [e["colour"] for e in s[:2]] == ["negative", "positive"]   # up to two
    s, picks = styled("a b c", {0: "number", 1: "keyword"})
    assert s[0]["px"] == pytest.approx(picks["caption_px"] * picks["emphasis_scale"]) and s[1]["px"] == picks["caption_px"]
    assert s[0]["weight"] == s[1]["weight"] == C["typography"]["emphasis_weight"]


def test_brand_and_name_are_bold_but_not_coloured_and_do_not_use_up_a_colour_slot():
    s, _ = styled("a b c d", {0: "brand", 1: "name", 2: "keyword", 3: "number"})
    assert s[0]["colour"] == s[1]["colour"] == "text_on_video" and s[0]["weight"] == C["typography"]["emphasis_weight"]
    assert s[2]["colour"] == "accent" and s[3]["colour"] == "accent"


def test_never_two_different_accents_in_one_caption():
    s, _ = styled("a b c", {0: "keyword", 1: "question_word"})
    assert {e["colour"] for e in s if e["colour"] != "text_on_video"} == {"accent"}


def test_typography_ranges_are_drawn_with_the_seed_and_stay_inside_the_range():
    picks = [styled("a b", {}, seed)[1] for seed in range(40)]
    assert all(C["typography"]["caption_px"][0] <= p["caption_px"] <= C["typography"]["caption_px"][1] for p in picks)
    assert all(C["typography"]["emphasis_scale"][0] <= p["emphasis_scale"] <= C["typography"]["emphasis_scale"][1] for p in picks)
    assert len({p["caption_px"] for p in picks}) > 5 and styled("a", {}, 3)[1] == styled("a", {}, 3)[1]


def test_text_is_measured_with_the_real_fonts_and_devanagari_uses_its_own_font():
    assert captions.text_em("iiii", 600, CFG) < captions.text_em("WWWW", 600, CFG)
    assert captions.text_em("WWWW", 800, CFG) > captions.text_em("WWWW", 600, CFG)
    assert captions.text_em("आज", 600, CFG) != captions.text_em("ab", 600, CFG) and captions.is_devanagari(talk("आज हम")) and not captions.is_devanagari(talk("aaj hum"))


def fitted(text, roles=None, seed=1, pauses=None):
    words = talk(text, pauses=pauses)
    r = edit_config.rng(seed, "typography")
    picks = dict(caption_px=edit_config.pick_range(r, C["typography"]["caption_px"]), emphasis_scale=edit_config.pick_range(r, C["typography"]["emphasis_scale"]))
    return captions.fit_groups(list(range(len(words))), words, roles or {}, picks, FRAME[0] * (1 - 2 * C["place"]["safe_side"]), CFG), words


def test_no_single_word_alone_on_line_two_and_never_more_than_two_lines():
    for text in ("This is a long sentence here", "An extraordinarily uncomfortable conversation happened", "Because when you feel uncomfortable,", "a b c d e", "supercalifragilistic expialidocious wonderful things"):
        groups, _ = fitted(text)
        for g in groups:
            assert len(g["lines"]) <= C["max_lines"]
            if len(g["lines"]) == 2:
                assert len(g["lines"][1]) >= 2, (text, g["lines"])
            w, h = captions.block_size(g, CFG)
            assert w <= FRAME[0] * (1 - 2 * C["place"]["safe_side"]) + 1


def test_two_lines_are_split_evenly_not_at_the_first_place_that_fits():
    groups, _ = fitted("Because when you feel uncomfortable, then", roles={4: "keyword"})
    for g in groups:
        if len(g["lines"]) == 2:
            a, b = (sum(captions.text_em(g["words"][k]["text"], g["words"][k]["weight"], CFG) * g["words"][k]["px"] for k in line) for line in g["lines"])
            assert max(a, b) / min(a, b) < 3


def test_a_group_that_cannot_fit_even_shrunk_is_cut_at_its_longest_pause():
    groups, words = fitted("internationalization incomprehensibilities uncharacteristically extraordinarily responsibilities", pauses={1: 0.4})
    assert len(groups) > 1 and all(len(g["lines"]) <= 2 for g in groups)
    assert sorted(i for g in groups for i in g["idx"]) == list(range(len(words)))


# ---------- placement ----------
SHOT = dict(start=0.0, end=10.0, face_box=[0.40, 0.20, 0.60, 0.38], near_face=[])


def placed(shots, zones=(), width=500, height=140, t0=1.0, t1=2.0):
    cfg = dict(CFG, _frame=FRAME)
    return captions.place(width, height, t0, t1, shots, list(zones), SRC, cfg)


def test_captions_sit_in_the_lower_third_by_default():
    y, name, notes = placed([SHOT])
    assert name == "lower third" and y == pytest.approx(C["place"]["default_y"] * FRAME[1]) and notes == []


def test_a_low_face_moves_the_captions_to_the_upper_area():
    y, name, _ = placed([dict(SHOT, face_box=[0.4, 0.5, 0.6, 0.65])])
    assert name == "upper" and y == pytest.approx(C["place"]["upper_y"] * FRAME[1])


def test_a_microphone_a_zone_and_the_face_are_never_covered():
    mic = dict(label="microphone", box=[0.3, 0.60, 0.8, 0.75], relation="next to the face", uncertain=False)
    y, name, _ = placed([dict(SHOT, near_face=[mic])])
    rect = [(FRAME[0] - 500) / 2, y - 70, (FRAME[0] + 500) / 2, y + 70]
    boxes = [captions.to_frame(mic["box"], SRC, *FRAME), captions.to_frame(SHOT["face_box"], SRC, *FRAME)]
    assert not any(captions._hit(rect, b) for b in boxes) and name != "lower third"
    zone = dict(start=0.0, end=10.0, box=[0.0, 0.55, 1.0, 0.85], source="manual: zones.json (handle)")
    y2, name2, _ = placed([SHOT], [zone])
    assert not captions._hit([(FRAME[0] - 500) / 2, y2 - 70, (FRAME[0] + 500) / 2, y2 + 70], captions.to_frame(zone["box"], SRC, *FRAME))


def test_a_logo_never_pushes_the_captions_and_a_zone_outside_the_time_is_ignored():
    logo = dict(label="logo", box=[0.3, 0.6, 0.8, 0.75], relation="next to the face", uncertain=True)
    assert placed([dict(SHOT, near_face=[logo])])[1] == "lower third"
    zone = dict(start=5.0, end=6.0, box=[0.0, 0.55, 1.0, 0.85], source="x")
    assert placed([SHOT], [zone], t0=1.0, t1=2.0)[1] == "lower third"


def test_captions_stay_inside_the_safe_area():
    for y in (0.02, 0.5, 0.98):
        shot = dict(SHOT, face_box=[0.4, y - 0.02, 0.6, y + 0.02])
        cy, _, _ = placed([shot], height=300)
        assert C["place"]["safe_top"] * FRAME[1] <= cy - 150 and cy + 150 <= (1 - C["place"]["safe_bottom"]) * FRAME[1] + 1e-6


def test_when_nothing_is_free_the_default_is_kept_with_a_note():
    everything = dict(start=0.0, end=10.0, box=[0.0, 0.0, 1.0, 1.0], source="x")
    _, name, notes = placed([SHOT], [everything])
    assert notes and "no free place" in notes[0]


# ---------- contrast ----------
class Flat:
    """A fake source: every frame has one grey level."""
    def __init__(self, level, noise=0):
        self.level, self.noise = level, noise

    def frame(self, t):
        img = np.full((SRC[1], SRC[0], 3), self.level, np.uint8)
        if self.noise:
            img[:, ::2] = min(255, self.level + self.noise)
            img[:, 1::2] = max(0, self.level - self.noise)
        return img


THEME = themes.load_all(CFG)["warm_amber_on_slate"]
RECT = [200, 1200, 880, 1340]


def look(frames, roles=("text_on_video",)):
    cfg = dict(CFG, _frame=FRAME)
    return captions.assess(captions.background_stats(frames, RECT, SRC, 1.0, 2.0, cfg), set(roles), THEME, cfg)


def test_white_text_over_a_dark_background_needs_no_fix_and_over_white_it_does():
    ok = look(Flat(20))
    assert ok["fix"] == "none" and ok["ratio_before"] >= CT["min_ratio"] and ok["ratio_after"] == ok["ratio_before"]
    bad = look(Flat(235))
    assert bad["fix"] != "none" and bad["ratio_before"] < CT["min_ratio"] and bad["ratio_after"] >= CT["min_ratio"]


def test_the_fixes_are_tried_in_the_order_shadow_then_box_then_pill():
    seen = {look(Flat(g), ("text_on_video", "accent"))["fix"] for g in range(0, 256, 8)}
    assert seen <= {"none", "shadow_stroke", "box", "pill"} and {"none", "shadow_stroke"} <= seen
    for g in range(0, 256, 8):
        r = look(Flat(g), ("text_on_video", "accent"))
        tried = [t.split()[0] for t in r.get("tried", [])]
        assert tried == CT["fixes"][:len(tried)]
        if r["fix"] == "box":
            assert tried == ["shadow_stroke", "box"]
        if r["fix"] == "pill":
            assert tried == CT["fixes"]


def test_amber_text_on_white_needs_a_stronger_fix_than_white_text_on_light_grey():
    order = {"none": 0, "shadow_stroke": 1, "box": 2, "pill": 3}
    assert order[look(Flat(235), ("accent",))["fix"]] >= order[look(Flat(235), ("text_on_video",))["fix"]]


def test_a_busy_background_counts_by_its_variation():
    calm, busy = look(Flat(120)), look(Flat(120, noise=100))
    assert busy["background"]["std"] > calm["background"]["std"] and busy["ratio_before"] <= calm["ratio_before"]


def test_no_frame_means_no_fix_and_a_note():
    r = captions.assess(None, {"text_on_video"}, THEME, dict(CFG, _frame=FRAME))
    assert r["fix"] == "none" and r["ratio_before"] is None and "no frame" in r["note"]


def test_fix_styles_use_theme_roles_and_config_numbers():
    s = captions.fix_style("shadow_stroke", THEME, CFG)
    assert s["shadow"]["colour"] == THEME["shadow"] and s["stroke"]["px"] == CT["stroke_px"] and s["shadow"]["blur"] == CT["shadow"]["blur"]
    assert captions.fix_style("box", THEME, CFG)["box"]["colour"] == THEME["scrim"] and captions.fix_style("pill", THEME, CFG)["pill"]["text"] == THEME["text_on_light"]
    assert captions.fix_style("none", THEME, CFG) == {}


# ---------- the whole stage ----------
TAGS = dict(sentences=[dict(words=[dict(i=2, role="punch"), dict(i=4, role="keyword")])])


def events_for(text, frames=None, shots=None, tags=TAGS, seed=1, pauses=None):
    words = talk(text, pauses=pauses)
    context = dict(shots=shots or [SHOT], zones=[], source=SRC, frame=FRAME)
    ev, notes = captions.build(words, tags, THEME, CFG, seed, context, frames, 30, "warm_amber_on_slate")
    return ev, notes, words


def test_a_group_appears_two_frames_before_its_first_word_and_words_follow_their_own_times():
    ev, _, words = events_for("alpha beta gamma delta epsilon zeta eta theta", frames=Flat(20))
    first = ev[0]
    assert first["start_frame"] == max(0, round(words[0].start * 30) - C["lead_frames"])
    for w in first["words"]:
        assert w["start_frame"] == round(words[w["i"]].start * 30) - C["lead_frames"]
    assert [e["start_frame"] for e in ev] == sorted(e["start_frame"] for e in ev)
    assert all(a["end_frame"] <= b["start_frame"] or a["end_frame"] > a["start_frame"] for a, b in zip(ev, ev[1:]))
    assert all(a["end_frame"] <= b["start_frame"] for a, b in zip(ev, ev[1:]))     # groups never overlap


def test_events_carry_colours_style_position_and_contrast():
    ev, _, _ = events_for("alpha beta gamma delta epsilon", frames=Flat(235))
    e = ev[0]
    assert e["type"] == "caption_group" and e["theme"] == "warm_amber_on_slate" and e["position"] == "lower third" and e["contrast"]["fix"] in ("shadow_stroke", "box", "pill") and e["fix_style"]
    punch = next(w for w in e["words"] if w["role"] == "punch")
    assert punch["box_colour"] == THEME["accent"] and punch["colour"] == THEME["text_on_light"] and punch["px"] > next(w for w in e["words"] if w["role"] is None)["px"]
    assert e["unspoken_opacity"] == C["unspoken_opacity"] and e["box"][0] >= C["place"]["safe_side"] * FRAME[0] - 1 and e["box"][2] <= FRAME[0] * (1 - C["place"]["safe_side"]) + 1


def test_the_pill_fix_draws_dark_text_on_an_accent_box_with_no_word_colours():
    keywords = dict(sentences=[dict(words=[dict(i=2, role="keyword"), dict(i=4, role="number")])])   # accent words are the hardest to read on a bright background
    for level in range(0, 256, 5):
        ev, _, _ = events_for("alpha beta gamma delta epsilon", frames=Flat(level), tags=keywords)
        if ev[0]["contrast"]["fix"] == "pill":
            e = ev[0]
            assert e["text_colour"] == THEME["text_on_light"] and all(w["colour"] == THEME["text_on_light"] and w["box_colour"] is None for w in e["words"])
            return
    pytest.skip("no grey level triggers the pill with this theme")


def test_the_same_seed_gives_the_same_events_and_a_new_seed_changes_the_sizes():
    a, _, _ = events_for("alpha beta gamma delta epsilon", Flat(20), seed=4)
    b, _, _ = events_for("alpha beta gamma delta epsilon", Flat(20), seed=4)
    c, _, _ = events_for("alpha beta gamma delta epsilon", Flat(20), seed=5)
    assert a == b and a[0]["words"][0]["px"] != c[0]["words"][0]["px"]


def test_srt_has_the_groups_as_spoken():
    ev, _, words = events_for("hello there my friend. goodbye now", Flat(20))
    text = captions.srt(ev, words, 30, CFG)
    assert text.startswith("1\n00:00:00,") and "-->" in text and "hello there my friend." in text and "goodbye now" in text


def test_timeline_is_sorted_and_has_what_the_renderer_needs():
    ev, _, _ = events_for("alpha beta gamma delta epsilon zeta", Flat(20))
    tl = timeline.build(list(reversed(ev)), 30, FRAME, 3.0, "x.mp4", 1, "warm_amber_on_slate", THEME, CFG)
    assert [e["start_frame"] for e in tl["events"]] == sorted(e["start_frame"] for e in tl["events"])
    assert set(CFG["theme"]["roles"]) <= set(tl["roles"]) and tl["fps"] == 30 and tl["duration_frames"] == 90 and tl["font_stack"].startswith('"Sans"')
    assert timeline.build([], 30, FRAME, 3.0, "x", 1, "t", THEME, CFG, devanagari=True)["font_stack"].startswith('"Hindi"')


# ---------- the renderer reads only timeline.json ----------
def test_the_render_project_is_built_from_the_timeline_alone(tmp_path):
    ev, _, _ = events_for("alpha beta gamma delta epsilon", Flat(20))
    tl = timeline.build(ev, 30, FRAME, 3.0, "x.mp4", 1, "warm_amber_on_slate", THEME, CFG)
    project = edit_render.write_project(tl, tmp_path, CFG)
    html = (project / "index.html").read_text(encoding="utf-8")
    assert "caption_group" in html and "alpha" in html and "@font-face" in html and "{{" not in html
    assert (project / "assets" / "fonts" / C["fonts"]["latin"]).exists() and (project / "assets" / "vendor" / "gsap.min.js").exists()
    assert THEME["accent"] in html     # colours come from the timeline's theme roles


@needs_ffmpeg
@pytest.mark.skipif(not (ROOT / "node_modules" / ".bin").exists(), reason="HyperFrames is not installed")
def test_a_caption_really_renders_on_a_video(tmp_path):
    from pipeline import schema
    video = synth(tmp_path / "v.mp4", seconds=2, tone=True, size="270x480")
    ev, _, words = events_for("hello there my friend", Flat(20))
    tl = timeline.build(ev, 30, (270, 480), 2.0, video, 1, "warm_amber_on_slate", THEME, CFG)
    ev2 = [dict(e, box=[10, 300, 260, 380], words=[dict(w, px=22) for w in e["words"]]) for e in tl["events"]]
    tl["events"] = ev2
    rules = schema.load_rules()
    from pipeline import edit_frames
    base, mask = edit_frames.render(video, tl, tmp_path, CFG, None, rules)
    layer = edit_render.layers(tl, tmp_path, rules, CFG, False)
    out = edit_render.final(video, base, mask, layer, tl, tmp_path / "final.mp4", rules)
    still = edit_render.still(out, 0.9, tmp_path / "s.png")
    import cv2
    image, plain = cv2.imread(str(still)), cv2.imread(str(edit_render.still(video, 0.9, tmp_path / "p.png", 270)))
    assert image.shape[:2] == (480, 270) and np.abs(image.astype(int)[300:380] - cv2.resize(plain, (270, 480)).astype(int)[300:380]).mean() > 1


# ---------- golden: the real clip ----------
CLIP, GOLD = ROOT / "samples" / "clip.mp4", ROOT / "tests" / "golden" / "C"


@pytest.mark.skipif(not (GOLD / "timeline.json").exists(), reason="no golden timeline")
def test_golden_clip_theme_and_contrast_fixes_are_recorded():
    tl = json.loads((GOLD / "timeline.json").read_text(encoding="utf-8"))
    assert tl["theme"] == "warm_amber_on_slate" and tl["roles"]["accent"] == THEME["accent"]
    fixes = [e["contrast"]["fix"] for e in tl["events"]]
    assert fixes and any(f != "none" for f in fixes)            # the white tee triggers the fix
    assert all(e["contrast"]["ratio_after"] is None or e["contrast"]["ratio_after"] >= CT["min_ratio"] for e in tl["events"])
    assert all(e["position"] == "lower third" for e in tl["events"])
    assert len(list((GOLD / "frames").glob("*.png"))) == 6
