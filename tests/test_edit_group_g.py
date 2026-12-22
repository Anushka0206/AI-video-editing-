"""Group G2 + G3 of EDITING_RULES.md: an edit without a transcript (Part 25) and the full report (Part 27). No live AI anywhere."""
import copy
from collections import Counter
from types import SimpleNamespace

import numpy as np
import pytest

from pipeline import edit_config, edit_mode, fallback, framing, report as report_md
from pipeline.schema import ROOT, Timing, read_json
from test_edit_group_d import FPS, FRAME, GOLD

CFG = edit_config.load()
STEP = CFG["energy"]["hop_s"]


def signal(parts):
    """parts: [(seconds, dB)] -> dB per hop."""
    return np.concatenate([np.full(round(s / STEP), float(db)) for s, db in parts])


def spans_of(parts):
    return fallback.spans_from_db(signal(parts), STEP, CFG)


# ---------- phrases from the sound ----------
def test_phrases_split_on_a_long_pause_and_join_over_a_short_one():
    pause = CFG["fallback"]["pause_s"]
    s = spans_of([(1, -60), (1, -20), (pause * 2, -60), (1, -20), (pause / 2, -60), (1, -20), (1, -60)])
    assert len(s) == 2
    assert s[0][1] - s[0][0] == pytest.approx(1, abs=0.02)
    assert s[1][1] - s[1][0] > 2  # the two voiced parts with a short breath between were joined


def test_a_click_is_not_a_phrase_and_silence_gives_none():
    short = CFG["fallback"]["min_phrase_s"] / 2
    assert spans_of([(1, -60), (short, -20), (1, -60), (1, -20), (1, -60)]) and len(spans_of([(1, -60), (short, -20), (1, -60), (1, -20), (1, -60)])) == 1
    assert fallback.spans_from_db(np.array([]), STEP, CFG) == []


def test_the_floor_follows_the_clip_so_a_quiet_recording_still_has_phrases():
    quiet = spans_of([(1, -80), (1, -45), (1, -80), (1, -45), (1, -80)])
    assert len(quiet) == 2


def synth_spans():
    return spans_of([(0.5, -60), (1, -30), (1, -60), (1, -20), (1, -60), (1, -28), (0.5, -60)])


def test_placeholder_words_and_tags_have_the_shape_the_planners_read():
    words, energy = fallback.placeholders(synth_spans(), CFG)
    tags = fallback.tags(energy, CFG)
    assert [w.text for w in words] == ["", "", ""] and all(a.end > a.start for a in words)
    assert tags["key_point"] == dict(start_word=1, end_word=1)       # the loudest phrase
    assert [b["type"] for b in tags["beats"]] == ["hook", CFG["fallback"]["body_beat"]]
    assert tags["sentences"][1]["energy"] > tags["sentences"][0]["energy"]
    assert tags["warnings"] == [CFG["fallback"]["warning"]]
    assert all(s["headline"] is None and not s["visualizable"] for s in tags["sentences"])


def test_the_camera_planner_works_on_phrases_and_makes_no_headline():
    words, energy = fallback.placeholders(synth_spans(), CFG)
    tags = fallback.tags(energy, CFG)
    report, face = read_json(GOLD / "input_report.json"), copy.deepcopy(read_json(GOLD / "face_report.json"))
    faces = SimpleNamespace(frames=[SimpleNamespace(boxes=[]) for _ in range(round(report["duration"] * FPS))])
    res = framing.plan_camera(words, tags, energy, faces, face, report, CFG, 1, FPS, FRAME, round(report["duration"] * FPS), None)
    assert res["zoom"] and not res["cutout"]
    assert all(not e.get("headline") for e in res["cutout"] + res["blur"])


# ---------- text on the sound ----------
SRT = "1\n00:00:00,000 --> 00:00:02,500\nhello there my friend\n\n2\n00:00:05,000 --> 00:00:07,000\nsecond cue here\n"


def test_srt_and_plain_text_are_told_apart():
    cues = fallback.parse_text(SRT, CFG)
    assert [(a, b, t) for a, b, t in cues] == [(0.0, 2.5, "hello there my friend"), (5.0, 7.0, "second cue here")]
    assert fallback.parse_text("just some\n\nplain text", CFG) == [(None, None, "just some plain text")]


def test_srt_words_stay_inside_their_cue_and_on_the_voice():
    voice = [(0.5, 2.0, -20.0), (5.5, 6.5, -20.0)]
    words = fallback.align(SRT, voice, 10, CFG)
    assert [w.text for w in words] == "hello there my friend second cue here".split()
    assert all(0.5 <= w.start and w.end <= 2.0 + CFG["fallback"]["min_word_s"] for w in words[:4])
    assert all(5.5 <= w.start for w in words[4:])
    assert all(a.end <= b.start for a, b in zip(words, words[1:]))


def test_plain_text_is_spread_over_the_speech_only():
    voice = [(1.0, 2.0, -20.0), (6.0, 8.0, -20.0)]
    words = fallback.align("one two three four five six", voice, 10, CFG)
    assert len(words) == 6
    assert all(not (2.0 + 0.01 < w.start < 6.0 - 0.01) for w in words)    # nothing in the silence
    assert words[0].start >= 1.0 and words[-1].end <= 8.0 + CFG["fallback"]["min_word_s"]
    assert [w.start for w in words] == sorted(w.start for w in words)


def test_words_never_pass_the_end_of_the_video():
    words = fallback.align("a b c d", [(0.0, 5.0, -20.0)], 2.0, CFG)
    assert all(w.end <= 2.0 for w in words)


# ---------- when the fallback starts ----------
def args(**kw):
    return SimpleNamespace(**{**dict(no_transcript=False, text=None, timing=None, language=None, new_words=False, max_seconds=None, video=ROOT / "x.mp4"), **kw})


class Boom:
    @staticmethod
    def load(*a):
        raise SystemExit("no speech was found in x.mp4")


def get(a, audio=True, step=lambda n, f, *x: f(*x), tr=Boom):
    faces, rep = SimpleNamespace(duration=10), dict(has_audio=audio)
    return edit_mode.get_words(a, a.video, faces, rep, CFG, step, tr, Timing)


def test_a_failed_transcript_falls_back_with_a_note():
    words, language, no_text, note = get(args())
    assert words is None and no_text is True


def test_the_flag_skips_the_speech_model_entirely():
    class Never:
        @staticmethod
        def load(*a):
            raise AssertionError("the speech model must not be asked")
    assert get(args(no_transcript=True), tr=Never)[2] is True


def test_no_sound_at_all_still_stops_and_a_bad_timing_file_is_not_hidden(tmp_path):
    with pytest.raises(SystemExit):
        get(args(), audio=False)
    empty = tmp_path / "t.json"
    empty.write_text('{"words": []}', encoding="utf-8")
    with pytest.raises(Exception):   # an explicit timing file is never silently replaced by the fallback
        get(args(timing=empty))


# ---------- report ----------
def timeline(types):
    return dict(personality="smooth", events=[dict(type=t) for t in types])


def report_in(**kw):
    r = read_json(GOLD / "input_report.json")
    r.update(kw)
    return r


def test_summary_counts_events_and_gathers_every_warning_once():
    r = report_in(warnings=["Low resolution: 480 wide."])
    text = report_md.summary_section(r, None, timeline(["zoom", "zoom", "cutout", "caption_group"]), FPS, "cream_and_black", "far from the video's colours",
                                     ["blur 3.0 s: the person mask flickers", "a plain note"], ["Low resolution: 480 wide.", CFG["fallback"]["warning"]], True, CFG)
    assert "Zoom moves: 2" in text and "Cutouts: 1" in text and "Cutaway scenes: 0" in text and "Pop-ins: 0" in text
    assert "Cuts made: 0, seconds saved: 0 (pause trimming off)" in text
    assert text.count("Low resolution") == 1 and "person mask flickers" in text and "a plain note" not in text and CFG["fallback"]["warning"] in text


def test_summary_shows_trim_numbers_when_trimming_ran_and_none_when_clean():
    r = report_in(warnings=[])
    text = report_md.summary_section(r, None, timeline([]), FPS, "t", "why", [], [], False, CFG, trim=dict(cuts=4, seconds_saved=2.5))
    assert "Cuts made: 4, seconds saved: 2.5." in text and "- none" in text


def test_fallback_section_says_what_was_and_was_not_made():
    s = synth_spans()
    _, energy = fallback.placeholders(s, CFG)
    text = report_md.fallback_section(fallback.tags(energy, CFG), s, CFG)
    assert CFG["fallback"]["warning"] in text and "3 phrases" in text and "Not made: captions" in text
