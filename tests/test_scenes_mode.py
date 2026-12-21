"""Scene mode: the AI's answer is checked, repaired and compiled without a paid call or a render."""
import json
import re
from pathlib import Path

import pytest
from conftest import make_faces, make_shots, make_words

from pipeline import scene_library as lib, scene_director as sd, scene_theme as st, scene_video as sv, scene_visuals as vis, transcribe
from pipeline.schema import ROOT, Timing, read_json

KIT = sd.templates()
WORDS = Timing.model_validate(read_json(ROOT / "samples" / "timing.json")).words
CFG = dict(any="value")


def answer(scenes, zooms=(), visuals=()):
    return json.dumps(dict(scenes=scenes, zooms=list(zooms), visuals=list(visuals)))


GOOD = answer([
    dict(template="speaker_title", first=0, last=14, emphasis=[dict(first=8, last=10, style="serif")]),
    dict(template="fullscreen_text", first=15, last=25, emphasis=[dict(first=25, last=25, style="pill")]),
    dict(template="phone_comments", first=26, last=43, quote=dict(first=35, last=43), emphasis=[dict(first=28, last=28)]),
    dict(template="blur_text", first=44, last=58, emphasis=[dict(first=52, last=53)]),
    dict(template="fullscreen_text", first=59, last=70, emphasis=[dict(first=70, last=70, style="serif")]),
    dict(template="speaker_title", first=71, last=84, emphasis=[dict(first=84, last=84, style="serif")]),
    dict(template="speaker_title", first=85, last=100, emphasis=[dict(first=91, last=91)]),
    dict(template="fullscreen_text", first=101, last=112, emphasis=[dict(first=104, last=104, style="serif")])],
    [dict(word=8, move="punch"), dict(word=75, move="close_up"), dict(word=96, move="pull_back")],
    [dict(word=65, icon="eye"), dict(word=84, icon="refresh")])


def decide(*replies):
    replies, asked = list(replies), []

    def call(user, cfg, system=None):
        asked.append((user, system))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    return sd.decide(WORDS, make_shots(), CFG, call=call), asked


def plan(cut, rules, box=(.4, .2, .6, .4)):
    return sv.build(cut, WORDS, make_faces(box), make_shots(), rules, WORDS[-1].end + .1)


def covers(cut, n=len(WORDS)):
    return [i for s in cut.scenes for i in range(s.first, s.last + 1)] == list(range(n))


def test_good_answer_is_kept_with_one_call():
    cut, asked = decide(GOOD)
    assert len(asked) == 1 and cut.source == "ai" and not cut.warnings
    assert [s.template for s in cut.scenes] == [s["template"] for s in json.loads(GOOD)["scenes"]]
    assert "Return one JSON object" in asked[0][1] and "phone_comments" in asked[0][0]


def test_problems_are_sent_back_once():
    bad = json.loads(GOOD)
    bad["scenes"][1]["last"] = 20  # gap
    cut, asked = decide(json.dumps(bad), GOOD)
    assert len(asked) == 2 and "must start at word 21" in asked[1][0] and not cut.warnings
    cut, asked = decide(json.dumps(bad), json.dumps(bad))
    assert len(asked) == 2 and covers(cut) and cut.warnings


@pytest.mark.parametrize("reply", ["not json", "{}", "[]", '{"scenes": 5}', RuntimeError("no credit"), OSError("offline")])
def test_ai_failure_never_stops_the_video(reply, rules):
    cut, asked = decide(reply)
    assert cut.source == "rules" and covers(cut) and "AI not used" in cut.warnings[0]
    plan(cut, rules)


@pytest.mark.parametrize("scenes", [
    [dict(template="magic", first=0, last=500)],
    [dict(template="phone_comments", first=0, last=112, quote=dict(first=90, last=20))],
    [dict(template="fullscreen_text", first=a, last=a + 9) for a in range(0, 110, 10)],
    [dict(template="speaker_title", first=50, last=60), dict(template="blur_text", first=10, last=55), dict(template="fullscreen_text", first=62, last=62)],
    [dict(template="phone_comments", first=20, last=112, quote=dict(first=35, last=43))]])
def test_any_cut_is_repaired(scenes, rules):
    cut = sd.repair(sd.parse(answer(scenes))[0], WORDS, KIT)
    assert covers(cut) and not KIT[cut.scenes[0].template]["fullscreen"]
    assert all(sd.seconds(s, WORDS) <= KIT[s.template]["seconds"][1] + 1.1 for s in cut.scenes if not s.quote)
    full = [KIT[s.template]["fullscreen"] for s in cut.scenes]
    assert not any(all(full[i:i + 3]) for i in range(len(full) - 2))
    p = plan(cut, rules)
    shown = [w["i"] for s in p["scenes"] for g in s["groups"] for l in g["lines"] for w in l["words"]] + [w["i"] for s in p["scenes"] for w in s.get("card", [])]
    assert sorted(shown) == list(range(len(WORDS)))


def test_emphasis_loses_filler_edges_but_keeps_the_negation():
    s = sd.Scene(template="speaker_title", first=0, last=14)
    e = lambda a, b: sd.trim(sd.Emphasis(first=a, last=b), s, WORDS)
    assert (e(2, 4).first, e(2, 4).last) == (4, 4)  # you're a guy
    assert (e(8, 10).first, e(8, 10).last) == (8, 10)  # don't feel comfortable
    assert e(0, 1) is None and e(20, 22) is None


def test_question_gets_the_blur_when_none_was_chosen():
    raw = json.loads(GOOD)
    raw["scenes"][3]["template"] = "speaker_title"
    cut = sd.repair(sd.parse(json.dumps(raw))[0], WORDS, KIT)
    assert cut.scenes[3].template == "blur_text" and any("no blur moment" in w for w in cut.warnings)


def test_plan_is_continuous_and_text_fits(rules):
    p = plan(sd.repair(sd.parse(GOOD)[0], WORDS, KIT), rules)
    assert p["scenes"][0]["start"] == 0 and p["scenes"][-1]["end"] == pytest.approx(p["duration"], abs=.04)
    assert all(a["end"] == b["start"] for a, b in zip(p["scenes"], p["scenes"][1:]))
    for s in p["scenes"]:
        for g in s["groups"]:
            assert sv.tall(g["lines"]) <= s["band"][1] - s["band"][0] + 1 and g["out"] > g["in"]
            for l in g["lines"]:
                assert l["px"] >= rules["text"]["min_font_px"]
                assert sv.width(" ".join(w["text"] for w in l["words"]), l["style"], p["brand"]) * l["px"] <= sv.MAX_W + 2


def test_fonts_have_their_own_names():
    """'Serif' alone is a CSS keyword: the browser would show Times instead of the kit's font."""
    css = (sd.KIT / "base.html").read_text(encoding="utf-8") + "".join(p.read_text(encoding="utf-8") for p in sd.KIT.glob("templates/*/style.css"))
    names = {n.strip().lower() for n in re.findall(r"font-family:([^;}]+)", css)} | {n.lower() for n in re.findall(r"font:[^;}]* (\w+)[;}]", css)}
    assert names == {"kitsans", "kitserif"}


def test_camera_follows_the_chosen_words(rules):
    p = plan(sd.repair(sd.parse(GOOD)[0], WORDS, KIT), rules)
    zoom, blur = p["camera"]["zoom"], p["camera"]["blur"]
    assert all(a[0] <= b[0] for keys in p["camera"].values() for a, b in zip(keys, keys[1:]))
    at = lambda i, d: sv.value(zoom, WORDS[i].start + d)
    assert at(8, .3) > at(8, -.1) + .1 and at(96, .5) < at(96, -.1) - .1
    b = p["scenes"][3]
    assert sv.value(blur, b["start"] + .5) > 20 and sv.value(blur, p["scenes"][5]["start"] + .5) == 0


def test_text_stays_off_the_face(rules):
    for box in ((.4, .2, .6, .4), (.3, .35, .7, .6), (.3, .55, .7, .8)):
        p = plan(sd.repair(sd.parse(GOOD)[0], WORDS, KIT), rules, box)
        for s in (s for s in p["scenes"] if s["type"] == "speaker_title"):
            for t in [s["start"] + (s["end"] - s["start"]) * k / 20 for k in range(18)]:
                f, z = sv.face_at(p["faces"], t), sv.value(p["camera"]["zoom"], t)
                chin, top = f["y"] + (f["chin"] - f["y"]) * z, f["y"] - (f["y"] - f["top"]) * z
                assert s["band"][0] >= chin - 1 or s["band"][1] <= top + 1, (box, t, s["band"], chin, top)


def picture(hue=None):
    """What scene_theme.look returns for a picture of one hue, or a grey one."""
    hues = [0.0] * 36
    if hue is not None:
        hues[hue // 10] = .5
    return dict(hues=hues, brightness=.4)


def contrast(a, b):
    def light(c):
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("name", sorted(st.themes()))
def test_theme_text_is_readable(name):
    t = st.themes()[name]
    assert contrast(t["ink"], t["paper"]) >= 7 and contrast(t["ink"], t["accent"]) >= 4.5 and contrast(t["accent"], "#2a2a28") >= 4.5


def test_theme_stands_out_from_the_picture(monkeypatch, tmp_path):
    monkeypatch.setattr(st, "HISTORY", tmp_path / "themes.json")
    assert st.choose("sky", picture(20), "a.mp4") == ("sky", None)
    name, note = st.choose("sky", picture(205), "a.mp4")  # blue room
    assert name != "sky" and "too close" in note
    assert st.choose("neon", picture(), "a.mp4")[0] in st.themes()
    assert "sky" in st.for_ai(picture(205), "a.mp4")["too_close"]


def test_next_video_gets_another_theme(monkeypatch, tmp_path):
    monkeypatch.setattr(st, "HISTORY", tmp_path / "themes.json")
    first = st.choose(None, picture(), "a.mp4")[0]
    st.remember("a.mp4", first)
    assert st.choose(None, picture(), "b.mp4")[0] != first and st.choose(None, picture(), "a.mp4")[0] == first


def test_theme_travels_from_the_answer_to_the_plan(rules):
    cut, asked = decide(json.dumps({**json.loads(GOOD), "theme": "violet"}))
    assert cut.theme == "violet" and plan(cut, rules)["brand"]["accent"] == st.themes()["violet"]["accent"]
    old = sd.SceneCut.model_validate(dict(scenes=[dict(template="speaker_title", first=0, last=112)]))
    assert plan(old, rules)["theme"] == "acid"


def test_words_do_not_freeze_when_the_talk_ends_early(rules):
    cut = sd.repair(sd.parse(GOOD)[0], WORDS, KIT)
    p = sv.build(cut, WORDS, make_faces((.4, .2, .6, .4), seconds=40), make_shots(), rules, WORDS[-1].end + 9)
    assert p["scenes"][-1]["type"] == "outro" and p["scenes"][-1]["start"] < WORDS[-1].end + 1
    assert p["scenes"][-1]["end"] == pytest.approx(p["duration"], abs=.04) and p["scenes"][-2]["exit"] == "slide_up"


def test_timing_of_another_video_is_refused(monkeypatch):
    raw = read_json(ROOT / "samples" / "timing.json")
    monkeypatch.setattr(transcribe, "probe", lambda v: dict(duration=27.9))
    assert transcribe.mismatch(raw, Path("clip.mp4")) is None
    assert "clip.mp4" in transcribe.mismatch({**raw, "video": "clip.mp4"}, Path("my.mp4"))
    monkeypatch.setattr(transcribe, "probe", lambda v: dict(duration=37.3))
    assert "27.8 s" in transcribe.mismatch(raw, Path("my.mp4"))
    monkeypatch.setattr(transcribe, "probe", lambda v: dict(duration=12.0))
    words = dict(words=[w.model_dump() for w in WORDS])
    assert "last word" in transcribe.mismatch(words, Path("my.mp4"))


NUMBERS = make_words("This is my story about life. We have had 70 years of the same broken system. Everyone in China moved ahead much faster than us. "
                     "You can't change it all overnight my dear friend.", step=.45).words


def number_cut(visuals, templates=("speaker_title",) * 4):
    spans = [(0, 5), (6, 15), (16, 24), (25, 33)]
    scenes = [dict(template=t, first=a, last=b) for t, (a, b) in zip(templates, spans)]
    return sd.repair(sd.parse(answer(scenes, visuals=visuals))[0], NUMBERS, KIT)


def test_every_icon_is_usable():
    motions = set(re.findall(r"^ +(\w+): \(\) => tl", (sd.KIT / "base.html").read_text(encoding="utf-8"), re.M))
    for name, icon in vis.index().items():
        assert vis.paths(name) and icon["motion"] in motions and icon["use_for"], name


def test_spoken_number_becomes_a_scene_and_replaces_its_word(rules):
    cut = number_cut([dict(word=9, icon="number")])
    assert cut.scenes[1].template == "visual_scene"
    p = sv.build(cut, NUMBERS, make_faces((.4, .2, .6, .4)), make_shots(), rules, 17)
    v = p["scenes"][1]["visual"]
    assert v["digits"] == "70" and v["at"] == pytest.approx(NUMBERS[9].start - .08, abs=.01)
    assert 9 not in [w["i"] for g in p["scenes"][1]["groups"] for l in g["lines"] for w in l["words"]]


def test_wrong_visuals_are_dropped():
    cut = number_cut([dict(word=10, icon="number"), dict(word=20, icon="dragon"), dict(word=999, icon="world"), dict(word=18, icon="world"), dict(word=30, icon="world")])
    assert [(v.word, v.icon) for v in cut.visuals] == [(18, "world")] and len([w for w in cut.warnings if "skipped" in w]) >= 4


def test_visual_scene_always_has_a_picture():
    cut = number_cut([dict(word=18, icon="world")], ("speaker_title", "speaker_title", "speaker_title", "visual_scene"))
    assert cut.scenes[3].template == "visual_scene" and cut.visuals[-1].icon == "moon"  # from the word overnight
    plain = sd.repair(sd.parse(answer([dict(template="speaker_title", first=0, last=5), dict(template="visual_scene", first=6, last=8), dict(template="speaker_title", first=9, last=33)], visuals=[dict(word=18, icon="world")]))[0], NUMBERS, KIT)
    assert all(s.template != "visual_scene" or any(s.first <= v.word <= s.last for v in plain.visuals) for s in plain.scenes)


def test_old_cuts_stay_without_pictures():
    old = sd.SceneCut.model_validate(dict(scenes=[dict(template="speaker_title", first=0, last=33)]))
    assert sd.repair(old, NUMBERS, KIT).visuals is None


@pytest.mark.parametrize("box", [(.4, .2, .6, .4), (.25, .18, .7, .56), (.05, .2, .4, .45)])
def test_badge_never_touches_the_head(rules, box):
    cut = number_cut([dict(word=18, icon="world"), dict(word=30, icon="moon")])
    faces = make_faces(box)
    p = sv.build(cut, NUMBERS, faces, make_shots(), rules, 17)
    for s in (s for s in p["scenes"] if s["type"] == "speaker_title" and "visual" in s):
        v = s["visual"]
        assert v["size"] / 2 <= v["x"] <= 1080 - v["size"] / 2
        for x0, y0, x1, y1 in sv.head_boxes(faces, p["faces"], p["camera"], v["at"], v["out"]):
            x0, x1, y0, y1 = x0 + (x1 - x0) * .19, x1 - (x1 - x0) * .19, y0 + (y1 - y0) * .3, y1 - (y1 - y0) * .1  # the bare face
            assert not (v["x"] - v["size"] / 2 < x1 and v["x"] + v["size"] / 2 > x0 and v["y"] - v["size"] / 2 < y1 and v["y"] + v["size"] / 2 > y0)


@pytest.mark.parametrize("text,shown", [("70", "70"), ("20%,", "20%"), ("₹500", "₹500"), ("1,000", "1,000"), ("overnight", None), ("2nd", None), ("...", None)])
def test_number_reading(text, shown):
    assert vis.number(text) == shown


@pytest.mark.parametrize("concept,expected", [("court judge", "gavel"), ("government", "building-bank"), ("China", "world"), ("money", "emoji coin"), ("gym workout", "barbell"),
                                              ("broken heart", "emoji broken heart"), ("robot", "emoji robot"), ("salary", "cash"), ("technology", "cpu")])
def test_concept_finds_a_fitting_picture(concept, expected):
    assert lib.label(lib.search(concept)[0]) == expected


@pytest.mark.parametrize("concept", ["", "the", "qwzx blorp", "a of the"])
def test_no_picture_is_better_than_a_wrong_one(concept):
    assert lib.search(concept) is None


def test_a_used_or_recent_picture_is_not_repeated():
    first = lib.search("money")[0]
    assert lib.search("money", used={first})[0] != first and lib.search("money", recent={first})[0] != first


def test_concepts_become_saved_pictures_and_stay_the_same(rules):
    cut = number_cut([dict(word=18, concept="China"), dict(word=30, concept="qwzx")])
    v = next(v for v in cut.visuals if v.concept == "China")
    assert v.icon.startswith("tabler:") and v.score >= lib.MIN_SCORE and any("qwzx" in w for w in cut.warnings)
    again = sd.repair(sd.SceneCut.model_validate(cut.model_dump()), NUMBERS, KIT, recent={v.icon})
    assert [x.icon for x in again.visuals] == [x.icon for x in cut.visuals]


def test_library_pictures_reach_the_page(rules, tmp_path):
    cut = number_cut([dict(word=9, concept="robot"), dict(word=18, concept="court judge")])
    p = sv.build(cut, NUMBERS, make_faces((.4, .2, .6, .4)), make_shots(), rules, 17)
    shown = [s["visual"] for s in p["scenes"] if "visual" in s]
    assert any(v.get("emoji") for v in shown) and any(v.get("paths") for v in shown)
    html = (sv.write_project(p, tmp_path) / "index.html").read_text(encoding="utf-8")
    assert '"lottie": {' in html and "https://fonts" not in html
