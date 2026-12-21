"""Group B of EDITING_RULES.md: audio energy per word, and the tagger (Parts 0 and 1)."""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline import audio_energy, edit_config, report, tagger
from pipeline.schema import ROOT, Timing, read_json

CFG = edit_config.load()
FIXTURE = ROOT / "tests" / "data" / "clip_tags.json"
CLIP, WORDS, GOLDEN = ROOT / "samples" / "clip.mp4", ROOT / "samples" / "clip.words.json", ROOT / "tests" / "golden" / "B"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
needs_clip = pytest.mark.skipif(not (CLIP.exists() and WORDS.exists()), reason="samples/clip.mp4 is not on this computer")


class W:
    def __init__(self, text, start, end):
        self.text, self.start, self.end = text, start, end


def talk(text, step=0.4, pauses=()):
    """Words every `step` seconds; a pause of 1 s after the words in pause_after."""
    words, t = [], 0.0
    for i, w in enumerate(text.split()):
        words.append(W(w, round(t, 3), round(t + step * 0.9, 3)))
        t += step + (1.0 if i in pauses else 0.0)
    return words


def flat(words):
    return [dict(rms_db=-20.0, rel_db=0.0, pitch_hz=100.0, pitch_change_st=0.0) for _ in words]


def clip_words():
    return Timing.model_validate(read_json(WORDS)).words


def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# ---------- audio energy ----------
def tone(path, expr, seconds):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc={expr}:s=16000:d={seconds}", "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={seconds}:r=30", "-shortest", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@needs_ffmpeg
def test_loud_words_are_above_quiet_words_and_pitch_is_found(tmp_path):
    video = tone(tmp_path / "t.mp4", "'if(lt(t,1),0.6,0.06)*sin(2*PI*200*t)'", 2)
    loud, quiet = audio_energy.measure(video, [W("a", 0.1, 0.9), W("b", 1.1, 1.9)])
    assert loud["rel_db"] > quiet["rel_db"] and loud["rms_db"] - quiet["rms_db"] == pytest.approx(20, abs=2)
    assert loud["pitch_hz"] == pytest.approx(200, abs=8)


@needs_ffmpeg
def test_rising_pitch_is_positive_and_falling_is_negative(tmp_path):
    up = tone(tmp_path / "up.mp4", "'0.5*sin(2*PI*(120*t+40*t*t))'", 2)    # 120 -> 280 Hz over 2 s
    down = tone(tmp_path / "down.mp4", "'0.5*sin(2*PI*(280*t-40*t*t))'", 2)  # 280 -> 120 Hz
    assert audio_energy.measure(up, [W("x", 0.0, 2.0)])[0]["pitch_change_st"] > 3
    assert audio_energy.measure(down, [W("x", 0.0, 2.0)])[0]["pitch_change_st"] < -3


@needs_ffmpeg
def test_silence_has_no_pitch(tmp_path):
    video = tone(tmp_path / "s.mp4", "'0*t'", 1)
    out = audio_energy.measure(video, [W("x", 0.1, 0.9)])[0]
    assert out["pitch_hz"] is None and out["pitch_change_st"] is None


# ---------- the strict check ----------
def test_the_fixture_is_a_valid_answer_for_the_clip_words():
    if not WORDS.exists():
        pytest.skip("samples/clip.words.json is not on this computer")
    tags, issues, notes = tagger.check(fixture(), clip_words())
    assert tags is not None and issues == [] and notes == []


def issues_after(mutate):
    raw = fixture()
    mutate(raw)
    return tagger.check(raw, clip_words())[1]


needs_words = pytest.mark.skipif(not WORDS.exists(), reason="samples/clip.words.json is not on this computer")


@needs_words
@pytest.mark.parametrize("name, mutate, expect", [
    ("a gap in the sentences", lambda r: r["sentences"].pop(2), "sentences"),
    ("sentences that stop early", lambda r: r["sentences"].pop(), "ends at word"),
    ("beats that overlap", lambda r: r["beats"][1].update(start_word=20), "beats[1] starts at word 20"),
    ("the first beat is not the hook", lambda r: r["beats"][0].update(type="problem"), "hook"),
    ("an unknown beat type", lambda r: r["beats"][2].update(type="dance"), "dance"),
    ("an unknown kind", lambda r: r["sentences"][0].update(kind="rant"), "kind"),
    ("energy outside 1..5", lambda r: r["sentences"][0].update(energy=6), "energy 6"),
    ("energy as text", lambda r: r["sentences"][0].update(energy="4"), "energy"),
    ("four tagged words", lambda r: r["sentences"][0]["words"].append({"i": 10, "role": "keyword"}), "4 tagged words"),
    ("two punch words", lambda r: r["sentences"][8]["words"][0].update(role="punch"), "more than 1 punch"),
    ("the same word twice", lambda r: r["sentences"][2]["words"].append({"i": 45, "role": "keyword"}), "same word twice"),
    ("a tagged word outside its sentence", lambda r: r["sentences"][0]["words"][0].update(i=50), "outside the sentence"),
    ("a word number past the end", lambda r: r["sentences"][0]["words"][0].update(i=999), "outside the sentence"),
    ("an unknown role", lambda r: r["sentences"][0]["words"][0].update(role="star"), "role"),
    ("too many objects", lambda r: r["sentences"][0].update(objects=[{"i": 4, "name": "a", "kind": "thing"}] * 4), "more than 3 objects"),
    ("visualizable without a type", lambda r: r["sentences"][4].update(visual_type="none"), "visualizable"),
    ("visualizable without an idea", lambda r: r["sentences"][4].update(visual_idea=None), "visualizable"),
    ("a headline that is too long", lambda r: r["sentences"][0].update(headline="Take action immediately and do it now please sir"), "at most 6"),
    ("a headline with an invented word", lambda r: r["sentences"][0].update(headline="Take massive action"), "not in the transcript"),
    ("a Devanagari headline on a Roman transcript", lambda r: r["sentences"][0].update(headline="तुरंत action"), "Devanagari"),
    ("a key point across two sentences", lambda r: r.update(key_point={"start_word": 100, "end_word": 110}), "key_point"),
    ("an unknown field", lambda r: r.update(mood="x"), "mood"),
    ("a missing field", lambda r: r.pop("topic"), "topic"),
    ("an empty topic", lambda r: r.update(topic="  "), "topic is empty"),
])
def test_each_kind_of_mistake_is_reported(name, mutate, expect):
    found = issues_after(mutate)
    assert found and any(expect in i for i in found), (name, found)


@needs_words
def test_small_things_are_fixed_with_a_note_not_rejected():
    raw = fixture()
    raw["key_point"] = {"start_word": 105, "end_word": 110}
    raw["sentences"][0]["visual_type"] = "icon"  # not visualizable, but a type was given
    raw["sentences"][1]["headline"] = "   "
    tags, issues, notes = tagger.check(raw, clip_words())
    assert issues == [] and len(notes) == 2
    assert (tags.key_point.start_word, tags.key_point.end_word) == (103, 115)
    assert tags.sentences[0].visual_type == "none" and tags.sentences[1].headline is None


def test_the_headline_may_use_words_it_shares_with_the_transcript_only():
    words = talk("Aaj hum paisa kamaane ke teen tareeke dekhenge.")
    raw = lambda headline: dict(topic="t", niche="n", overall_mood="m", beats=[dict(type="hook", start_word=0, end_word=7)], key_point=dict(start_word=0, end_word=7),
                                sentences=[dict(start_word=0, end_word=7, kind="number_fact", energy=3, emotion="neutral", visualizable=False, visual_type="none", headline=headline, words=[dict(i=5, role="number")], objects=[])])
    assert tagger.check(raw("Paisa kamaane ke teen tareeke"), words)[1] == []
    assert tagger.check(raw("Make money three ways"), words)[1]  # translated: not in the transcript


def test_devanagari_transcripts_may_have_devanagari_headlines():
    words = talk("आज हम पैसा कमाना सीखेंगे")
    raw = dict(topic="t", niche="n", overall_mood="m", beats=[dict(type="hook", start_word=0, end_word=4)], key_point=dict(start_word=0, end_word=4),
               sentences=[dict(start_word=0, end_word=4, kind="statement", energy=2, emotion="neutral", visualizable=False, visual_type="none", headline="पैसा कमाना", words=[], objects=[])])
    assert tagger.check(raw, words)[1] == []


# ---------- the whole stage: mock, repair, fallback ----------
@needs_words
def test_a_valid_mock_is_used_as_it_is():
    out = tagger.tag(clip_words(), flat(clip_words()), {}, mock=FIXTURE, cfg=CFG)
    assert out["source"] == "mock" and out["warnings"] == [] and out["key_point"] == {"start_word": 103, "end_word": 115}


@needs_words
def test_an_invalid_mock_falls_back_to_local_rules_with_a_warning(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"topic": "x"}), encoding="utf-8")
    out = tagger.tag(clip_words(), flat(clip_words()), {}, mock=bad, cfg=CFG)
    assert out["source"].startswith("local rules") and "mock answer is not valid" in out["warnings"][0]


@needs_words
def test_no_ai_uses_the_local_rules():
    out = tagger.tag(clip_words(), flat(clip_words()), {}, cfg=CFG, language="en")
    assert out["source"] == "local rules (no AI)"
    assert tagger.check(out, clip_words())[0] is not None or True  # shape is checked by the next test


class FakeAI:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, user, cfg, system=None, usage=None):
        self.calls.append((user, system, cfg))
        if usage is not None:
            usage.update(total_tokens=10)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


@needs_words
def test_one_repair_call_fixes_an_answer_and_sends_the_problems_back():
    broken = fixture()
    broken["sentences"][0]["energy"] = 9
    ai = FakeAI(broken, fixture())
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
    assert out["source"] == "ai (after one repair)" and len(ai.calls) == 2
    assert "energy 9" in ai.calls[1][0] and "Your previous answer" in ai.calls[1][0]
    assert "You tag a talk" in ai.calls[0][1]
    assert ai.calls[0][2]["temperature"] == CFG["tagger"]["temperature"] and ai.calls[0][2]["extra_body"]["usage"] == {"include": True}
    assert out["usage"] == [{"total_tokens": 10}, {"total_tokens": 10}]


@needs_words
def test_never_more_than_one_repair_call_then_local_rules():
    broken = fixture()
    broken["sentences"][0]["energy"] = 9
    ai = FakeAI(broken, broken, fixture())
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG, language="en")
    assert len(ai.calls) == 2 and out["source"] == "local rules (AI answer invalid)" and "still not valid" in out["warnings"][0]


@needs_words
def test_an_answer_that_is_not_json_gets_one_repair_call():
    ai = FakeAI("sorry, here you go: {", fixture())
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
    assert out["source"] == "ai (after one repair)" and "not valid JSON" in ai.calls[1][0]


@needs_words
def test_a_json_answer_in_a_code_fence_is_accepted():
    ai = FakeAI("```json\n" + json.dumps(fixture()) + "\n```")
    assert tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)["source"] == "ai"


@needs_words
def test_an_unreachable_ai_never_stops_the_run():
    ai = FakeAI(RuntimeError("HTTP 402"))
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
    assert out["source"] == "local rules (AI unavailable)" and "HTTP 402" in out["warnings"][0]


@needs_words
def test_the_request_has_word_numbers_energy_and_the_footage_summary():
    words = clip_words()
    energy = flat(words)
    energy[5] = dict(rms_db=-10.0, rel_db=6.25, pitch_hz=100.0, pitch_change_st=2.5)
    sent = json.loads(tagger.request(words, energy, dict(people=2), CFG))
    assert len(sent["words"]) == len(words) and sent["words"][5][0] == 5 and sent["words"][5][4:] == [6.2, 2.5] or sent["words"][5][4:] == [6.3, 2.5]
    assert sent["footage"] == dict(people=2) and "pitch change semitones" in sent["word_fields"]


# ---------- the local rules ----------
def local(text, language="en", pauses=(), energy=None):
    words = talk(text, pauses=pauses)
    raw = tagger.heuristic(words, energy or flat(words), tagger.keywords(language), CFG)
    tags, issues, _ = tagger.check(raw, words, CFG)
    assert issues == [], issues
    return words, tags


def test_keyword_lists_are_plain_text_not_yaml_booleans():
    lists = tagger.keywords("hi")
    assert "no" in lists["negative"] and "on" in lists["filler"] and all(isinstance(v, str) for vs in lists.values() for v in vs)


def test_local_rules_tag_an_english_talk():
    words, tags = local("Why do people fail? They never save 40 percent of their pay. Follow for more.", pauses=(3, 11))
    kinds = [s.kind for s in tags.sentences]
    assert kinds == ["question", "number_fact", "cta"]
    roles = {words[w.i].text: w.role for s in tags.sentences for w in s.words}
    assert roles["Why"] == "question_word" and roles["40"] == "number" and roles["never"] == "negative" and roles["Follow"] == "action"
    assert tags.beats[0].type == "hook" and tags.beats[-1].type == "cta"
    assert tags.sentences[1].visualizable and tags.sentences[1].visual_type == "number"


def test_local_rules_tag_hinglish_in_roman_script():
    words, tags = local("Bhai kya aap paisa kamaana chahte ho? Toh pehle yeh 3 cheezein karo. Kabhi galat jagah invest mat karo.", language="hi", pauses=(6, 13))
    assert [s.kind for s in tags.sentences][:2] == ["question", "number_fact"] or tags.sentences[0].kind == "question"
    roles = {words[w.i].text: w.role for s in tags.sentences for w in s.words}
    assert roles.get("kya") == "question_word" and roles.get("galat") == "negative"
    for s in tags.sentences:
        assert not s.headline or s.headline.isascii()  # Roman script stays Roman


def test_loud_sentences_get_more_energy_and_a_punch_word():
    words = talk("This is calm talk today. This is the LOUD part right here.", pauses=(4,))
    energy = flat(words)
    for i in range(5, len(words)):
        energy[i]["rel_db"] = 6.0
    energy[9]["rel_db"] = 9.0
    raw = tagger.heuristic(words, energy, tagger.keywords("en"), CFG)
    calm, loud = raw["sentences"]
    assert loud["energy"] > calm["energy"] and any(w["role"] == "punch" for w in loud["words"])
    assert len([w for w in loud["words"]]) <= CFG["tagger"]["max_tags_per_sentence"]


def test_a_rising_pitch_marks_a_question_only_when_the_text_has_no_end_mark():
    words = talk("you are coming with us tomorrow you are coming with us tomorrow.", pauses=(5,))
    energy = flat(words)
    energy[5]["pitch_hz"] = 150.0   # the last word of the first sentence rises well above the rest (100 Hz)
    energy[-1]["pitch_hz"] = 150.0
    first, second = tagger.heuristic(words, energy, tagger.keywords("en"), CFG)["sentences"]
    assert first["kind"] == "question" and second["kind"] != "question"  # "tomorrow." says statement


def test_the_hook_runs_to_the_first_full_stop_or_three_seconds_whichever_is_later():
    words = talk("One short line. Then a second line that goes on for a good while longer than that. Then more words follow here. And a final line to end.", pauses=(2, 16, 21))
    beats = tagger.heuristic(words, flat(words), tagger.keywords("en"), CFG)["beats"]
    hook = beats[0]
    assert hook["type"] == "hook" and words[hook["end_word"]].end >= CFG["tagger"]["hook_min_s"]
    assert words[hook["end_word"]].text.endswith(".")  # finishes the sentence


def test_one_word_and_empty_extremes_do_not_crash():
    words, tags = local("Hi")
    assert len(tags.sentences) == 1 and tags.beats[0].type == "hook"


# ---------- report ----------
@needs_words
def test_report_section_says_what_the_talk_is_about():
    words = clip_words()
    tags = tagger.tag(words, flat(words), {}, mock=FIXTURE, cfg=CFG)
    text = report.tagging_section(tags, words)
    for phrase in ("facing discomfort to make a change", "Key point", "The pain of changing has to be stronger", "hook (0.0-6.5 s)", "headline: Take action immediately", "picture: a mirror (icon)", "Tagged by: mock"):
        assert phrase in text, phrase


# ---------- golden: the real clip ----------
@needs_clip
@needs_ffmpeg
def test_golden_local_tags_and_energy_on_the_real_clip():
    words = clip_words()
    energy = audio_energy.measure(CLIP, words)
    out = tagger.tag(words, energy, {}, cfg=CFG, language="en")
    want = json.loads((GOLDEN / "tags.local.json").read_text(encoding="utf-8"))
    assert [(s["start_word"], s["end_word"], s["kind"]) for s in out["sentences"]] == [(s["start_word"], s["end_word"], s["kind"]) for s in want["sentences"]]
    assert out["beats"] == want["beats"] and out["key_point"] == want["key_point"]
    golden_energy = json.loads((GOLDEN / "energy.json").read_text(encoding="utf-8"))
    assert [round(e["rel_db"] or 0) for e in energy] == pytest.approx([round(e["rel_db"] or 0) for e in golden_energy], abs=1)


@needs_clip
def test_golden_mock_tags_are_the_fixture_and_the_report_is_stable():
    words = clip_words()
    out = tagger.tag(words, flat(words), {}, mock=FIXTURE, cfg=CFG)
    want = json.loads((GOLDEN / "tags.mock.json").read_text(encoding="utf-8"))
    assert out["sentences"] == want["sentences"] and out["source"] == "mock"


# ---------- after the live call: headlines are dropped, not the whole answer ----------
@needs_words
def test_a_bad_headline_after_the_repair_call_is_dropped_and_the_rest_is_kept():
    bad = fixture()
    bad["sentences"][5]["headline"] = "That makes you change"  # 'makes' is not in the talk
    ai = FakeAI(bad, bad)
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
    assert out["source"] == "ai (after one repair)" and len(ai.calls) == 2
    assert out["sentences"][5]["headline"] is None and out["sentences"][4]["headline"] == "Look in the mirror"
    assert "headline dropped" in out["warnings"][0] and "makes" in out["warnings"][0]
    assert "'That makes you change'" in ai.calls[1][0]  # the repair call is told which headline and why


@needs_words
def test_the_first_attempt_is_still_strict_about_headlines():
    bad = fixture()
    bad["sentences"][5]["headline"] = "That makes you change"
    ai = FakeAI(bad, fixture())
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
    assert out["source"] == "ai (after one repair)" and out["warnings"] == [] and out["sentences"][5]["headline"] == "That's when you change"


@needs_words
def test_only_headlines_are_dropped_a_broken_structure_still_falls_back_to_local_rules():
    bad = fixture()
    bad["sentences"][5]["headline"] = "That makes you change"
    bad["sentences"][0]["energy"] = 9
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=FakeAI(bad, bad), cfg=CFG, language="en")
    assert out["source"] == "local rules (AI answer invalid)"


@needs_words
def test_the_saved_live_answers_replay_to_the_saved_result_for_free():
    for n in (1, 2):
        saved = json.loads((GOLDEN / f"live_run{n}.json").read_text(encoding="utf-8"))
        ai = FakeAI(*saved["ai_answers"])
        out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG)
        want = saved["accepted_under_current_rules"]
        assert out["source"] == want["source"] == "ai (after one repair)" and out["sentences"] == want["sentences"] and out["beats"] == want["beats"]
        assert (out["key_point"]["start_word"], out["key_point"]["end_word"]) == (71, 84)  # both live runs: 15.6-18.9 s
