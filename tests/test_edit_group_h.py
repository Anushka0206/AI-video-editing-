"""Group H (PROJECT_MASTER section 6): directions, the choice, the history, variants."""
import copy

import pytest

from pipeline import colour_scan, edit_config, graphics, themes, variety
from pipeline.schema import ROOT, read_json
from test_edit_group_d import clip_inputs
from test_edit_group_e import scenes_for, sentence, FILLER, THEME
from test_edit_group_d import FPS, FRAME

CFG = edit_config.load()
V = CFG["variety"]
DIRECTIONS = variety.load(CFG)
PODCAST_REPORT = dict(podcast_likely=True)
TOPIC = dict(topic="facing discomfort to make a change", niche="motivation", overall_mood="serious-inspiring")


# ---------- the directions file ----------
def test_there_are_the_named_directions_and_each_one_is_complete():
    assert {"neon_tech", "clean_minimal", "bold_motivation", "finance_dark", "warm_lifestyle", "playful_creator", "editorial_magazine", "news_explainer", "editorial_podcast"} <= set(DIRECTIONS)
    all_themes = themes.load_all(CFG)
    containers = {c for names in CFG["graphics"]["parts"]["containers_by_kind"].values() for c in names}
    for name, d in DIRECTIONS.items():
        assert set(d["themes"]) <= set(all_themes), name
        assert d["personality"] in CFG["motion"]["table"]["popin"] and d["pacing"] in CFG["pacing"]["direction_factor"] and d["zoom_intensity"] in V["zoom_intensity"], name
        assert set(d["caption_entry_weights"]) <= set(CFG["captions"]["animation"]["entry"]), name
        assert set(d["container_weights"]) <= containers, name
        assert d["mood"] and d["suits_topics"] and isinstance(d["emoji_allowed"], bool) and isinstance(d["settings"], list), name


# ---------- choosing ----------
def pick(seed=1, glob=(), report=PODCAST_REPORT, tags=TOPIC, colour=None, **kw):
    return variety.choose(DIRECTIONS, tags, report, colour or {}, list(glob), seed, CFG, **kw)


def test_a_podcast_about_change_gets_the_podcast_or_motivation_direction():
    name, ranking = pick()
    assert ranking[0]["direction"] in ("editorial_podcast", "bold_motivation") and "podcast" in ranking[0]["why"]
    assert name in DIRECTIONS


def test_the_topic_moves_the_choice():
    money = dict(topic="how to invest your salary and grow wealth", niche="finance", overall_mood="serious")
    _, ranking = pick(tags=money, report=dict(podcast_likely=False))
    assert ranking[0]["direction"] == "finance_dark"
    tech = dict(topic="a new ai app for developers", niche="tech", overall_mood="exciting")
    assert pick(tags=tech, report=dict(podcast_likely=False))[1][0]["direction"] == "neon_tech"


def test_the_choice_is_the_same_for_the_same_seed_and_varies_with_it():
    assert pick(5)[0] == pick(5)[0]
    assert len({pick(s)[0] for s in range(1, 60)}) > 2


def test_a_user_direction_wins_and_an_unknown_one_is_refused():
    assert pick(force="finance_dark")[0] == "finance_dark"
    with pytest.raises(SystemExit, match="unknown direction"):
        pick(force="nope")


def test_variants_use_different_directions():
    names = []
    for k in range(5):
        names.append(pick(1 + k, exclude=names)[0])
    assert len(set(names)) == 5


def test_a_direction_far_from_the_videos_colours_scores_higher():
    near = {n: 20.0 for n in DIRECTIONS}
    far = dict(near, finance_dark=170.0)
    tags = dict(topic="", niche="", overall_mood="")
    a = {r["direction"]: r["score"] for r in pick(tags=tags, report={}, colour=near)[1]}
    b = {r["direction"]: r["score"] for r in pick(tags=tags, report={}, colour=far)[1]}
    assert b["finance_dark"] > a["finance_dark"] and b["neon_tech"] == a["neon_tech"]


def test_recently_used_things_get_a_lower_weight_but_never_zero():
    glob = [dict(video=str(i), directions=["editorial_podcast"], containers=["phone"]) for i in range(V["global_videos"])]
    used = variety.recent_use(glob, "directions", CFG)
    assert used["editorial_podcast"] == V["global_videos"] and variety.weight(used, "editorial_podcast", CFG) == V["min_weight"]
    assert variety.weight(used, "neon_tech", CFG) == 1
    fresh = {r["direction"]: r["weight"] for r in pick(glob=glob)[1]}
    base = {r["direction"]: r["weight"] for r in pick()[1]}
    assert fresh["editorial_podcast"] < base["editorial_podcast"] and fresh["neon_tech"] == base["neon_tech"]


def test_only_the_last_videos_count_for_the_global_history():
    glob = [dict(video="old", containers=["card"])] + [dict(video=str(i), containers=[]) for i in range(V["global_videos"])]
    assert variety.recent_use(glob, "containers", CFG) == {}


# ---------- a direction changes the rules it is given ----------
def test_apply_writes_the_direction_into_a_copy_of_the_rules():
    before = copy.deepcopy(CFG["framing"]["personality_weights"])
    cfg = variety.apply(CFG, "finance_dark", DIRECTIONS["finance_dark"], [])
    assert cfg["framing"]["personality_weights"] == {"smooth": 1} and cfg["pacing"]["direction_default"] == "medium"
    assert cfg["theme_pool"] == DIRECTIONS["finance_dark"]["themes"] and cfg["direction"] == "finance_dark"
    assert cfg["graphics"]["popin"]["emoji_allowed"] is False and cfg["framing"]["intensity"] == V["zoom_intensity"]["medium"]
    assert CFG["framing"]["personality_weights"] == before and "theme_pool" not in CFG                       # the shared rules are untouched


def test_a_direction_only_picks_its_own_themes_and_themes_used_lately_weigh_less():
    all_themes = themes.load_all(CFG)
    seen = dict(colours=[dict(source="wall", share=0.5, hue=20.0, saturation=0.5, value=0.5, has_hue=True)], frames=3)
    cfg = variety.apply(CFG, "neon_tech", DIRECTIONS["neon_tech"], [])
    assert {colour_scan.choose(seen, all_themes, False, s, cfg)[0] for s in range(1, 30)} <= set(DIRECTIONS["neon_tech"]["themes"])
    glob = [dict(video=str(i), themes=["electric_blue"]) for i in range(V["global_videos"])]
    assert variety.apply(CFG, "neon_tech", DIRECTIONS["neon_tech"], glob)["theme_weights"]["electric_blue"] == V["min_weight"]


def test_the_zoom_intensity_changes_how_far_the_levels_are_from_one():
    from pipeline import framing
    words, tags, report, face, faces, total = clip_inputs()
    report["resolution"]["zoom_cap"] = None
    levels = {}
    for name in ("clean_minimal", "bold_motivation"):
        cfg = variety.apply(CFG, name, DIRECTIONS[name], [])
        levels[name] = framing.plan_camera(words, tags, [], faces, face, report, cfg, 1, FPS, FRAME, total, lambda a, b: True)["plan"].level("close", 0)
    assert 1 < levels["clean_minimal"] < levels["bold_motivation"]


def test_container_weights_steer_the_scene_container():
    cfg = copy.deepcopy(CFG)
    cfg["graphics"]["parts"]["container_weights"] = {"phone": 1000, "chat_bubble": 0.0001}
    text = " ".join([FILLER] * 3)
    from test_edit_group_e import talk, tags_of, PAUSES
    words = talk(text, pause_after=PAUSES)
    tags = tags_of([sentence(0, 9), sentence(10, 19, visual="quote"), sentence(20, 29)], dict(start_word=20, end_word=29))
    got = {graphics.plan_scenes(words, tags, THEME, cfg, s, FPS, FRAME, 900, [], "snappy")[0][0]["container"] for s in range(1, 12)}
    assert got == {"phone"}


# ---------- history ----------
def test_looks_that_share_most_features_are_too_similar():
    a = variety.look_features("editorial_podcast", "warm_amber_on_slate", "smooth", "pop")
    same_but_entry = variety.look_features("editorial_podcast", "warm_amber_on_slate", "smooth", "slide_up")
    two_differ = variety.look_features("editorial_podcast", "cream_and_black", "smooth", "fade_scale")
    assert variety.similarity(a, a) == 1 and variety.similarity(a, same_but_entry) > V["similarity_max"] and variety.similarity(a, two_differ) <= V["similarity_max"]
    hist = [dict(features=sorted(a))]
    assert variety.too_similar(a, hist, CFG)[1] and not variety.too_similar(two_differ, hist, CFG)[1] and not variety.too_similar(a, [], CFG)[1]


def test_only_the_last_runs_of_a_video_are_compared():
    a = variety.look_features("x", "t", "p", "e")
    hist = [dict(features=sorted(a))] + [dict(features=[f"other:{i}"]) for i in range(V["history_runs"])]
    assert variety.too_similar(a, hist, CFG) == (0.0, False)


def test_history_is_written_per_video_and_globally(tmp_path):
    f = variety.look_features("d", "t", "p", "e")
    for n in range(V["global_videos"] + 3):
        variety.record(f"vid{n}", "d", n, f, dict(containers=["card"], icons=["tabler:bolt"], themes=["t"], directions=["d"], decor=[]), CFG, tmp_path)
    glob = variety.load_global(CFG, tmp_path)
    assert len(glob) == V["global_videos"] and glob[-1]["video"] == f"vid{V['global_videos'] + 2}"
    variety.record("vid_last", "d2", 9, f, dict(containers=[], icons=[], themes=[], directions=["d2"], decor=[]), CFG, tmp_path)
    variety.record("vid_last", "d3", 10, f, dict(containers=[], icons=[], themes=[], directions=["d3"], decor=[]), CFG, tmp_path)
    assert [g["video"] for g in variety.load_global(CFG, tmp_path)].count("vid_last") == 1                    # one entry per video
    mine = variety.load_video_history("vid_last", CFG, tmp_path)
    assert [m["name"] for m in mine] == ["d2", "d3"] and mine[-1]["seed"] == 10


def test_the_same_video_under_another_name_has_the_same_id(tmp_path):
    a, b, c = tmp_path / "a.mp4", tmp_path / "b.mp4", tmp_path / "c.mp4"
    a.write_bytes(b"x" * 5000)
    b.write_bytes(b"x" * 5000)
    c.write_bytes(b"y" * 5000)
    assert variety.video_hash(a, CFG) == variety.video_hash(b, CFG) != variety.video_hash(c, CFG)


def test_three_runs_of_one_video_give_three_clearly_different_looks():
    """The reshuffle loop of edit_mode: a seed is skipped while its look is too like a recent run."""
    hist, looks = [], []
    all_themes = themes.load_all(CFG)
    seen = dict(colours=[dict(source="wall", share=0.5, hue=218.0, saturation=0.5, value=0.5, has_hue=True)], frames=3)
    dist = colour_scan.distances(seen, all_themes, CFG)
    colour = {n: max(dist[t] for t in d["themes"]) for n, d in DIRECTIONS.items()}
    for run in range(3):
        best = None
        for attempt in range(V["max_reshuffles"] + 1):
            seed = 1 + attempt
            name, _ = variety.choose(DIRECTIONS, TOPIC, PODCAST_REPORT, colour, [], seed, CFG)
            cfg = variety.apply(CFG, name, DIRECTIONS[name], [])
            theme, _, _ = colour_scan.choose(seen, all_themes, True, seed, cfg)
            feats = variety.look_features(name, theme, edit_config.pick_weighted(edit_config.rng(seed, "personality"), cfg["framing"]["personality_weights"]),
                                          edit_config.pick_weighted(edit_config.rng(seed, "caption_animation"), cfg["captions"]["animation"]["entry_weights"]))
            top, bad = variety.too_similar(feats, hist, CFG)
            best = best if best and best[1] <= top else (feats, top)
            if not bad:
                break
        hist.append(dict(features=sorted(best[0])))
        looks.append(best[0])
    assert all(variety.similarity(a, b) <= V["similarity_max"] for i, a in enumerate(looks) for b in looks[i + 1:])


def test_what_a_run_used_is_listed_for_the_history():
    events = [dict(type="scene", container="card", decor=["glow"], kind="list_build"), dict(type="popin", icon=dict(id="tabler:bolt")), dict(type="popin", icon=None)]
    used = variety.used_things(events, "navy_and_gold", "finance_dark")
    assert used == dict(containers=["card"], decor=["glow"], icons=["tabler:bolt"], themes=["navy_and_gold"], directions=["finance_dark"])
    assert {"container:card", "scene:list_build"} <= variety.run_features(events, {"direction:finance_dark"})


# ---------- graphics density ----------
def test_low_density_gives_fewer_graphics_and_normal_leaves_the_rules_alone():
    low = variety.apply(CFG, "neon_tech", DIRECTIONS["neon_tech"], [])
    assert CFG["graphics"]["density"] == "low"
    assert low["graphics"]["cutaway"]["max_share"] < 0.4 and low["graphics"]["parts"]["background_blobs"] == [0, 0] and low["framing"]["cutout"]["bg_blobs"] == 0
    normal = copy.deepcopy(CFG)
    normal["graphics"]["density"] = "normal"
    same = variety.apply(normal, "neon_tech", DIRECTIONS["neon_tech"], [])
    assert same["graphics"]["cutaway"]["max_share"] == CFG["graphics"]["cutaway"]["max_share"] and same["framing"]["cutout"]["bg_blobs"] == CFG["framing"]["cutout"]["bg_blobs"]


# ---------- reaction bubbles and comment stacks (no AI: tags are built by hand) ----------
from test_edit_group_e import popin_setup, talk, tags_of, SRC
from pipeline import framing

REACT_TEXT = "so this is a long enough sentence, yo, that the speaker keeps going with more words after it ok, fine."


def reaction_setup(text, sentences, cfg=None, windows=(), personality="snappy"):
    words = talk(text)
    tags = tags_of(sentences)
    _, _, report, face, faces, total = clip_inputs()
    camera = framing.camera_matrix(dict(zoom=[], shake=[], face_track=[[0.5, 0.4]] * total, initial_scale=1.0), SRC, FRAME, FPS)
    ctx = dict(shots=face["shots"], zones=[], source=SRC, frame=FRAME)
    c = cfg or CFG
    return graphics.plan_reactions(words, tags, THEME, c, 1, FPS, FRAME, ctx, camera, [], list(windows), [], personality, total), words, tags, total


def test_a_set_off_word_becomes_a_reaction_with_text_only_from_the_transcript():
    (ev, notes), words, *_ = reaction_setup(REACT_TEXT, [sentence(0, len(talk(REACT_TEXT)) - 1)])
    assert len(ev) == 1 and ev[0]["type"] == "reaction" and ev[0]["layer"] == "front"
    assert ev[0]["label"] == "yo" and ev[0]["label"] in {w.text.strip(",.") for w in words}
    rc = CFG["graphics"]["reaction"]
    assert rc["stay_s"][0] <= (ev[0]["end_frame"] - ev[0]["start_frame"]) / FPS <= rc["stay_s"][1] + 1e-6
    assert ev[0]["colour"] == THEME[rc["colour_role"]] and ev[0]["text_colour"] == THEME[rc["text_role"]] and ev[0]["motion"]["name"] in CFG["motion"]["presets"]


def test_a_sentence_with_nothing_set_off_gives_no_reaction():
    text = "so this is one long run of plain words without any marks at all for the whole sentence"
    (ev, notes), *_ = reaction_setup(text, [sentence(0, len(text.split()) - 1)])
    assert ev == []


def test_reactions_are_the_same_for_the_same_seed_and_respect_density_and_windows():
    sents = [sentence(0, len(talk(REACT_TEXT)) - 1)]
    a = reaction_setup(REACT_TEXT, sents)[0][0]
    assert a == reaction_setup(REACT_TEXT, sents)[0][0]
    assert len(a) <= CFG["graphics"]["reaction"]["max_count"][CFG["graphics"]["density"]] and CFG["graphics"]["density"] == "low"
    off = copy.deepcopy(CFG)
    off["graphics"]["reaction"]["max_count"]["low"] = 0
    ev, notes = reaction_setup(REACT_TEXT, sents, cfg=off)[0]
    assert ev == [] and any("density" in n for n in notes)
    busy = reaction_setup(REACT_TEXT, sents, windows=[(0, 10 ** 6)])[0]
    assert busy[0] == [] and any("on screen" in n for n in busy[1])


def test_an_emoji_reaction_needs_emoji_to_be_allowed_and_a_good_match(monkeypatch):
    obj = [dict(i=5, name="happy", kind="feeling")]
    text = "so this is a happy day for all of us right now ok"
    sents = [sentence(0, len(text.split()) - 1, objects=obj)]
    assert reaction_setup(text, sents)[0][0] == []
    on = copy.deepcopy(CFG)
    on["graphics"]["popin"]["emoji_allowed"] = True
    monkeypatch.setattr(graphics.scene_library, "search", lambda concept, **kw: ("emoji:1f600", 0.9))
    ev = reaction_setup(text, sents, cfg=on)[0][0]
    assert len(ev) == 1 and ev[0]["glyph"] == "\U0001f600" and ev[0]["label"] is None
    monkeypatch.setattr(graphics.scene_library, "search", lambda concept, **kw: ("emoji:1f600", 0.1))
    assert reaction_setup(text, sents, cfg=on)[0][0] == []


COMMENTS = "so this is a long enough lead in sentence ok people write things like I love this, you are so right, this changed my life and then we move on"


def stack_for(text=COMMENTS, visual="quote", cfg=None, windows=()):
    words = talk(text)
    tags = tags_of([sentence(0, 9), sentence(10, len(words) - 1, visual=visual)])
    return graphics.plan_comment_stack(words, tags, THEME, cfg or CFG, 1, FPS, FRAME, list(windows), "snappy", round((words[-1].end + 2) * FPS)), words


def test_a_comment_stack_is_built_from_short_runs_of_the_sentence_in_order():
    (ev, notes), words = stack_for()
    assert len(ev) == 1 and ev[0]["type"] == "comment_stack" and len(ev[0]["cards"]) >= CFG["graphics"]["comment_stack"]["min_items"]
    spoken = {w.text.strip(",.") for w in words}
    for card in ev[0]["cards"]:
        assert card["text"] and all(t.strip(",.") in spoken for t in card["text"].split())
    ats = [c["at_frame"] for c in ev[0]["cards"]]
    assert ats == sorted(ats) and ev[0]["start_frame"] <= ats[0]
    ys = [c["box"][1] for c in ev[0]["cards"]]
    assert ys == sorted(ys) and ev[0]["colour"] == THEME[CFG["graphics"]["comment_stack"]["colour_role"]]


def test_the_stack_stays_out_of_the_caption_place_and_needs_a_comment_like_sentence_with_enough_runs():
    (ev, _), _ = stack_for()
    bottom = CFG["graphics"]["cutaway"]["area"]["bottom"] * FRAME[1]
    assert all(c["box"][3] <= bottom + 1e-6 for c in ev[0]["cards"])
    assert stack_for(visual="none")[0][0] == []
    assert stack_for(text="so this is a long enough lead in sentence ok people write one long thing without any marks at all")[0][0] == []
    busy = stack_for(windows=[(0, 10 ** 6)])[0]
    assert busy[0] == [] and busy[1]


def test_every_graphics_number_for_the_new_components_is_in_the_rules():
    for part in ("reaction", "comment_stack"):
        assert set(CFG["graphics"][part]["max_count"]) == {"low", "normal"}
    assert CFG["graphics"]["typing"]["lead_s"] > 0 and "typing" in (ROOT / "templates" / "edit" / "scenes.js").read_text(encoding="utf-8")
    assert "e.px" in (ROOT / "templates" / "edit" / "scenes.js").read_text(encoding="utf-8").split("function typingDots")[1].split("}")[0] + "e.px"
