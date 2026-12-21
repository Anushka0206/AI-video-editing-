import itertools
import json

import pytest
from conftest import make_faces, make_shots, make_words

from pipeline import ai_director, fill_templates, geom, make_plan, rulebook, schema

SCRIPT = ("Kya aap ready hain? | 70% log fail hote hain. | paisa bachao abhi. | Pehla, roz likho. | Doosra, roz padho. | "
          "forty lakh rupees kamaye. | goal set karo. | gaadi lena hai.")


def build(rules, keywords, text=SCRIPT, style="finance", seed=1, faces=None, shots=None, choices=None):
    profile, shots, faces, timing = schema.load_style(style), shots or make_shots(), faces or make_faces(), make_words(text)
    cands = rulebook.find_candidates(timing, shots, rules, keywords, 30.0)
    return make_plan.build(timing, faces, shots, cands, choices, rules, profile, seed)


@pytest.mark.parametrize("style", schema.list_styles())
@pytest.mark.parametrize("box", [(.35, .15, .65, .35), (.3, .5, .7, .75), (.3, .3, .7, .55), None])
def test_every_plan_obeys_the_rule_book(rules, keywords, style, box):
    d = rules["density"]
    for seed in range(12):
        faces = make_faces(box)
        plan = build(rules, keywords, style=style, seed=seed, faces=faces)
        items = plan.items
        for it in items:
            assert it.start >= d["no_graphics_first_s"] and it.end <= plan.duration - d["no_graphics_last_s"] + 1e-6
            assert it.end - it.start >= d["min_on_screen_s"] - 1e-6
            x0, y0, x1, y1 = geom.zone(rules, it.position)
            assert x0 <= it.box[0] and y0 <= it.box[1] and it.box[2] <= x1 and it.box[3] <= y1
            for head in geom.faces_between(faces, plan.segments, it.start, it.end, rules):
                if it.layer=="front": assert not geom.intersects(it.box, head)
            if box is None:
                assert it.position == "graphics"
            if it.position == "upper":
                assert box[1] > .4
            size = fill_templates.layout_item(it, plan.style, rules)["min_px"]
            assert size is None or size >= rules["text"]["min_font_px"]
        for a, b in zip(items, items[1:]):
            assert b.start - a.end >= d["min_gap_s"] - 1e-6
            assert a.data.get("idea") is None or a.data["idea"] != b.data.get("idea")
        for a in items:
            assert sum(a.start <= b.start < a.start + d["window_s"] for b in items) <= d["max_in_window"]
        if style == "premium":
            assert not any(i.kind == "icon_pop" for i in items)


def test_higher_priority_wins_and_the_loser_is_logged(rules, keywords):
    plan = build(rules, keywords, "| | paisa 70% log.")
    assert "stat_card" in [i.kind for i in plan.items] and any("icon_pop" in x.what for x in plan.dropped)


def test_same_seed_same_plan_and_other_seeds_differ(rules, keywords):
    assert build(rules, keywords, seed=5) == build(rules, keywords, seed=5)
    looks = {tuple(make_plan.combo(build(rules, keywords, seed=s).style)) for s in range(20)}
    assert len(looks) >= 8


def test_no_free_place_means_no_graphic(rules, keywords):
    plan = build(rules, keywords, faces=make_faces((.05, .1, .95, .9)))
    assert plan.items == [] and any("keeps the face free" in x.reason for x in plan.dropped)
    assert any("captions" in w for w in plan.warnings)


def test_transition_marks_the_cut(rules, keywords):
    plan = build(rules, keywords, "hello there my friend", shots=make_shots(0.0, 12.0))
    assert [s.start for s in plan.segments if s.transition] == [12.0]


def test_landscape_camera_follows_the_face(rules, keywords):
    faces = make_faces((.75, .2, .85, .4), w=1920, h=1080)
    plan = build(rules, keywords, faces=faces)
    for head in geom.faces_between(faces, plan.segments, 0, 30, rules):
        assert 0 <= head[0] and head[2] <= 1080


def test_captions_group_three_or_four_words(rules):
    groups = make_plan.group_captions(make_words("one two three four five six seven. eight nine ten eleven twelve"), rules, 30)
    assert [len(g.words) for g in groups] == [4, 3, 2, 3] or all(2 <= len(g.words) <= 4 for g in groups)
    assert all(a.end <= b.start + 1e-6 for a, b in itertools.pairwise(groups))


def test_older_timing_format_is_accepted():
    t = schema.Timing.model_validate(dict(captions=[dict(start=0, end=1, text="a b", words=[dict(text="a", start=0, end=.4), dict(text="b", start=.4, end=1)])]))
    assert [w.text for w in t.words] == ["a", "b"] and t.words[0].confidence is None


def test_spoken_text_cannot_break_the_page(rules, keywords, tmp_path):
    plan = build(rules, keywords, "hello </script><b>x</b> | 70% log")
    fill_templates.fill(plan, tmp_path / "p", rules)
    html = (tmp_path / "p" / "index.html").read_text(encoding="utf-8")
    assert html.count("</script>") == 3 and "{{" not in html


# ---------- AI ----------
@pytest.fixture
def ai(rules, keywords):
    timing, shots, profile = make_words(SCRIPT), make_shots(0.0, 15.0), schema.load_style("finance")
    cands = rulebook.find_candidates(timing, shots, rules, keywords, 30.0)
    cfg = schema.load_ai()
    return lambda answer: ai_director.decide(cands, shots, profile, rules, cfg, call=lambda *a: answer if isinstance(answer, str) else json.dumps(answer))


def test_ai_valid_answer(ai):
    c = ai(dict(hook_line=1, candidates=[dict(id="stat_card_1", keep=False, reason="sad moment")], shot_moods=[dict(shot=0, mood="serious")]))
    assert (c.source, c.hook_line, c.candidates[0].keep, c.shot_moods) == ("ai", 1, False, {0: "serious"}) and not c.warnings


def test_ai_cannot_invent_anything(ai):
    c = ai(dict(hook_line=99, hook_text="BUY NOW", candidates=[dict(id="stat_card_1", template="evil", position="captions", number="99%"), dict(id="new_card"),
                                                              dict(id="icon_pop_1", keep=False), "x", dict(id=["a"])], shot_moods=[dict(shot=9, mood="fun"), 3]))
    assert c.hook_line is None and all(x.keep for x in c.candidates) and len(c.warnings) >= 7
    assert "BUY" not in c.model_dump_json(exclude={"warnings"}) and "99%" not in c.model_dump_json()


@pytest.mark.parametrize("answer", ["", "not json", "[1,2]", "{", '{"candidates": 5, "shot_moods": {}}'])
def test_broken_ai_answer_never_stops_the_video(ai, answer):
    assert ai(answer).candidates == []


def test_missing_key_falls_back(ai, rules, keywords, monkeypatch):
    shots, cfg = make_shots(), schema.load_ai()
    monkeypatch.delenv(cfg["api_key_env"], raising=False)
    cands = rulebook.find_candidates(make_words(SCRIPT), shots, rules, keywords, 30.0)
    c = ai_director.decide(cands, shots, schema.load_style("finance"), rules, cfg)
    assert c.source == "rulebook" and cfg["api_key_env"] in c.warnings[0]


@pytest.mark.parametrize("provider, url, off", [
    ("openrouter", "https://openrouter.ai/api/v1/chat/completions", {"reasoning": {"effort": "none"}}),
    ("deepseek", "https://api.deepseek.com/chat/completions", {"thinking": {"type": "disabled"}})])
def test_request_format(monkeypatch, provider, url, off):
    """Check the exact request against a fake server answer; no network."""
    import io
    seen, raw = {}, schema.read_json(schema.ROOT / "config" / "ai.json")

    def fake(req, timeout):
        seen.update(url=req.full_url, auth=req.headers["Authorization"], body=json.loads(req.data))
        return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content='{"hook_line": 0}'))])).encode())
    monkeypatch.setattr(schema, "read_json", lambda p: {**raw, "provider": provider, "providers": dict(raw["providers"])})
    cfg = schema.load_ai()
    monkeypatch.setenv(cfg["api_key_env"], "test-key")
    monkeypatch.setattr(ai_director.urllib.request, "urlopen", fake)
    assert ai_director.call_api("{}", cfg) == '{"hook_line": 0}'
    assert seen["url"] == url and seen["auth"] == "Bearer test-key" and off.items() <= seen["body"].items()
    assert seen["body"]["response_format"] == {"type": "json_object"} and "json" in seen["body"]["messages"][0]["content"]


def test_env_file(tmp_path, monkeypatch):
    for name in ("VE_A", "VE_B", "VE_C"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    monkeypatch.setenv("VE_B", "from windows")
    (tmp_path / ".env").write_text('# note\nVE_A = "abc=1"\nVE_B=file\nVE_C=\n', encoding="utf-8-sig")
    schema.load_env(tmp_path / ".env")
    import os
    assert os.environ["VE_A"] == "abc=1" and os.environ["VE_B"] == "from windows" and "VE_C" not in os.environ
    monkeypatch.delenv("VE_A")


@pytest.fixture
def editorial_case(rules, keywords):
    def make(timing, shots=None, faces=None):
        shots, faces = shots or make_shots(), faces or make_faces()
        profile = schema.load_style("finance")
        cands = rulebook.find_candidates(timing, shots, rules, keywords, faces.duration)
        return shots, faces, profile, cands
    return make


def test_sample_editorial_plan_builds_scene_and_caption_layers(rules, editorial_case, tmp_path):
    timing = schema.Timing.model_validate(schema.read_json(schema.ROOT / "samples" / "timing.json"))
    shots, faces, profile, cands = editorial_case(timing, make_shots(0, 11.3, 12.4, end=27.833),
                                                  make_faces(seconds=28))
    faces.duration = shots.shots[-1].end
    request = json.loads(ai_director.build_request(cands, shots, profile, rules))
    assert request["transcript"][24] == dict(id=24, text="action", start=5.58, end=5.94)
    choices = ai_director.decide(cands, shots, profile, rules, schema.load_ai(),
                                 mock=schema.ROOT / "tests" / "data" / "ai_answer.json")
    assert not choices.warnings
    plan, editorial = make_plan.build_editorial(timing, faces, shots, cands, choices, rules, profile, 101)
    by_id = {d.event.id: d for d in editorial.decisions}
    assert editorial.version == 2 and by_id["action"].status == "applied"
    peak = round(5.58 * plan.fps) / plan.fps
    assert by_id["action"].peak == pytest.approx(peak)
    start, amount = next(p for p in plan.segments[0].punches if abs(p[0] - by_id["action"].start) < 1e-6)
    assert start + rules["camera"]["punch_s"] / 2 == pytest.approx(peak)
    assert amount == rules["camera"]["punch"][0]
    assert not any(seg.transition for seg in plan.segments)
    assert by_id["comment"].text == "I don't feel good in my body"
    assert by_id["mirror"].presentation == "fullscreen"
    assert [by_id[k].status for k in ("comment", "mirror", "mirror-entry", "mirror-exit")] == ["applied"] * 4
    assert by_id["opening"].text == "don't feel comfortable"
    assert {it.kind for it in plan.items} == {"hook_title", "keyword_text"}
    assert any(c.start >= by_id["mirror"].start and c.end <= by_id["mirror"].end for c in plan.captions)
    restored = schema.Plan.model_validate_json(plan.model_dump_json())
    assert restored.version == 2 and restored.model_dump() == plan.model_dump()
    inset, full = restored.scenes
    assert not inset.fullscreen and full.fullscreen
    assert full.entry_frames == full.exit_frames == 9
    assert all(not geom.intersects(c.box, s.content_box if s.fullscreen else s.box)
               for s in restored.scenes for c in restored.captions
               if c.start < s.end_frame / restored.fps and s.start_frame / restored.fps < c.end)
    projects, layout = fill_templates.fill_layers(restored, tmp_path, rules)
    scene_html = projects["scene"].joinpath("index.html").read_text(encoding="utf8")
    assert 'id="scene-mirror"' in scene_html and 'id="scene-comment"' in scene_html
    assert "scene:comment" in {item["id"] for item in layout["items"]}


def test_bad_events_and_mock_live_parity(rules, editorial_case, tmp_path):
    timing = make_words("One good opening line. Then we look in the mirror slowly and breathe.")
    shots, faces, profile, cands = editorial_case(timing, make_shots(0, 12))
    answer = json.dumps(dict(hook_line=None, events=[
        dict(id="valid", kind="camera", word=4, intensity="gentle"),
        dict(id="duplicate", kind="camera", word=4, intensity="strong"),
        dict(id="inject", kind="scene", template="comment_mockup", window=dict(first=5, last=10),
             quote=dict(first=5, last=6), url="https://example.org"),
        dict(id="bool-word", kind="camera", word=True, intensity="gentle"),
        dict(id="bad-quote", kind="scene", template="comment_mockup", window=dict(first=5, last=10),
             quote=dict(first=0, last=6)),
        dict(id="missing-scene", kind="scene_transition", scene="absent", edge="entry", preset="wipe"),
        dict(id="not-finance", kind="cut", shot=1, preset="flash"),
    ]))
    path = tmp_path / "answer.json"
    path.write_text(answer, encoding="utf8")
    cfg = schema.load_ai()
    live = ai_director.decide(cands, shots, profile, rules, cfg, call=lambda *args: answer)
    mock = ai_director.decide(cands, shots, profile, rules, cfg, mock=path)
    assert live.model_dump(exclude={"source"}) == mock.model_dump(exclude={"source"})
    assert [e.id for e in live.events] == ["valid"] and len(live.warnings) == 6
    live_plan, _ = make_plan.build_editorial(timing, faces, shots, cands, live, rules, profile, 101)
    mock_plan = make_plan.build(timing, faces, shots, cands, mock, rules, profile, 101)
    assert live_plan.items == mock_plan.items and live_plan.segments == mock_plan.segments
    assert any(it.kind == "keyword_text" for it in live_plan.items)
    assert all(it.kind != "hook_title" for it in live_plan.items)


def test_cut_has_its_own_budget_and_camera_respects_cut_and_cooldown(rules, editorial_case):
    timing = make_words("A decisive opening sentence with several words.", start=1.0, step=.4)
    shots, faces, profile, cands = editorial_case(timing, make_shots(0, 2))
    choices = ai_director.validate(json.dumps(dict(events=[
        dict(id="cut-settle", kind="camera", word=3, intensity="gentle"),
        dict(id="settled", kind="camera", word=4, intensity="gentle"),
        dict(id="nearby", kind="camera", word=5, intensity="strong"),
        dict(id="effect", kind="cut", shot=1, preset="zoom_punch"),
    ])), cands, shots, profile, rules)
    plan, editorial = make_plan.build_editorial(timing, faces, shots, cands, choices, rules, profile, 101)
    assert any(it.start < 2 < it.end for it in plan.items)
    assert plan.segments[1].transition == "zoom_punch"
    assert [(d.event.id, d.status) for d in editorial.decisions] == [
        ("cut-settle", "dropped"), ("settled", "applied"), ("nearby", "dropped"), ("effect", "applied")]
    assert editorial.decisions[2].reason == "camera cooldown"


def test_scene_overlap_drops_its_transition(rules, editorial_case):
    timing = make_words("Count these words through the scene and out into the next scene for a while.")
    shots, faces, profile, cands = editorial_case(timing)
    choices = ai_director.validate(json.dumps(dict(candidates=[dict(id=c.id, keep=False, reason="Use scenes")
        for c in cands.candidates if c.kind != "transition"], events=[
        dict(id="first", kind="scene", template="comment_mockup", window=dict(first=0, last=5), quote=dict(first=2, last=5)),
        dict(id="second", kind="scene", template="mirror_illustration", window=dict(first=4, last=10), quote=dict(first=5, last=6)),
        dict(id="wipe", kind="scene_transition", scene="second", edge="entry", preset="wipe"),
    ])), cands, shots, profile, rules)
    _, editorial = make_plan.build_editorial(timing, faces, shots, cands, choices, rules, profile, 101)
    assert [d.status for d in editorial.decisions] == ["applied", "dropped", "dropped"]
    assert editorial.decisions[2].reason == "parent scene was dropped"


def test_punch_rejects_a_new_face_crop(rules):
    faces = make_faces((.01, .3, .10, .5), seconds=2)
    seg = schema.Segment(start=0, end=2, cx=.5, cy=.5)
    assert not make_plan.crop_is_safe(seg, .8, .12, faces, rules)


@pytest.mark.parametrize("mode", ["rulebook", "mock"])
def test_offline_cli_never_loads_local_environment(monkeypatch, tmp_path, mode):
    import sys
    import run

    def unexpected():
        pytest.fail("offline planning called load_env")

    video, timing, mock = (tmp_path / name for name in ("input.mp4", "timing.json", "mock.json"))
    video.touch()
    schema.write_json(timing, make_words("Here is the opening sentence."))
    schema.write_json(mock, dict(hook_line=None))
    args = ["run.py", "--video", str(video), "--timing", str(timing), "--seed", "101", "--plan-only"]
    args += ["--no-ai"] if mode == "rulebook" else ["--ai-mock", str(mock)]
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run, "analyse_cached", lambda *_: (make_faces(), make_shots()))
    monkeypatch.setattr(schema, "load_env", unexpected)
    assert run.main() == 0
    out = tmp_path / "output" / "input_finance_101"
    plan = schema.Plan.model_validate(schema.read_json(out / "plan.json"))
    editorial = schema.EditorialPlan.model_validate(schema.read_json(out / "editorial_plan.json"))
    assert plan.version == 1 and editorial.version == 2 and editorial.source == mode


def test_phase_one_sidecar_compiles_and_replays(rules, editorial_case, monkeypatch, tmp_path):
    import sys
    import run

    timing = make_words("First leave room to listen. | Look in the mirror and pause a moment.")
    shots, faces, profile, cands = editorial_case(timing)
    plan, editorial = make_plan.build_editorial(timing, faces, shots, cands, None, rules, profile, 101)
    plan.items = []
    cue = schema.SceneCue(id="mirror", kind="scene", template="mirror_illustration",
                         window=dict(first=5, last=12), quote=dict(first=5, last=8))
    decisions = {}
    make_plan.preview_scenes(timing, [cue], rules, plan.duration, decisions)
    editorial.decisions = list(decisions.values())
    assert editorial.decisions[0].status == "pending"
    folder = tmp_path / "old"
    folder.mkdir()
    video, timing_file = tmp_path / "source.mp4", tmp_path / "timing.json"
    video.touch()
    schema.write_json(timing_file, timing)
    schema.write_json(folder / "plan.json", plan)
    schema.write_json(folder / "editorial_plan.json", editorial)
    assert "scenes" not in schema.read_json(folder / "plan.json")

    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run, "analyse_cached", lambda *_: (faces, shots))
    monkeypatch.setattr(run.analyse.media, "probe", lambda *_: {"duration": plan.duration})
    monkeypatch.setattr(sys, "argv", ["run.py", "--video", str(video), "--from-plan", str(folder / "editorial_plan.json"),
                                      "--plan-only", "--timing", str(timing_file)])
    assert run.main() == 0
    rebuilt = tmp_path / "output" / "old_rebuild"
    actual = schema.Plan.model_validate(schema.read_json(rebuilt / "plan.json"))
    assert actual.version == 2 and actual.scenes[0].id == "mirror"
    assert schema.read_json(rebuilt / "editorial_plan.json")["decisions"][0]["status"] == "applied"


def test_ui_mockup_is_dropped_when_it_cannot_avoid_face(rules, editorial_case):
    timing = make_words("They leave a comment. I don't feel good today.")
    shots, faces, profile, cands = editorial_case(timing, faces=make_faces((.05, .05, .95, .85)))
    req = dict(hook_line=None, events=[dict(id="comment", kind="scene", template="comment_mockup",
        window=dict(first=4, last=8), quote=dict(first=4, last=8))])
    choices = ai_director.validate(json.dumps(req), cands, shots, profile, rules)
    plan, editorial = make_plan.build_editorial(timing, faces, shots, cands, choices, rules, profile, 101)
    assert plan.scenes == [] and editorial.decisions[0].reason == "no safe space for the UI mockup"
