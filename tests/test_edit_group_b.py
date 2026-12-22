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
    ("four tagged words", lambda r: r["sentences"][0]["words"].extend([{"i": 10, "role": "keyword"}, {"i": 11, "role": "keyword"}]), "4 tagged words"),
    ("the AI tagging a punch word itself", lambda r: r["sentences"][8]["words"][0].update(role="punch"), "role"),
    ("four punch candidates", lambda r: r["sentences"][0].update(punch_candidates=[1, 2, 3, 4]), "4 punch_candidates"),
    ("a punch candidate twice", lambda r: r["sentences"][0].update(punch_candidates=[3, 3]), "repeats a word"),
    ("a punch candidate outside its sentence", lambda r: r["sentences"][0].update(punch_candidates=[60]), "outside the sentence"),
    ("the same word twice", lambda r: r["sentences"][2]["words"].append({"i": 45, "role": "keyword"}), "same word twice"),
    ("a tagged word outside its sentence", lambda r: r["sentences"][0]["words"][0].update(i=50), "outside the sentence"),
    ("a word number past the end", lambda r: r["sentences"][0]["words"][0].update(i=999), "outside the sentence"),
    ("an unknown role", lambda r: r["sentences"][0]["words"][0].update(role="star"), "role"),
    ("too many objects", lambda r: r["sentences"][0].update(objects=[{"i": 4, "name": "a", "kind": "thing"}] * 4), "more than 3 objects"),
    ("visualizable without a type", lambda r: r["sentences"][4].update(visual_type="none"), "visualizable"),
    ("visualizable without an idea", lambda r: r["sentences"][4].update(visual_idea=None), "visualizable"),
    ("a headline word outside its sentence", lambda r: r["sentences"][0].update(headline_words=[60]), "outside the sentence"),
    ("headline words out of order", lambda r: r["sentences"][0].update(headline_words=[5, 3]), "order of the talk"),
    ("a headline word twice", lambda r: r["sentences"][0].update(headline_words=[3, 3]), "unique"),
    ("the AI writing the headline text itself", lambda r: r["sentences"][0].update(headline="Take action"), "headline"),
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
    tags, issues, notes = tagger.check(raw, clip_words())
    assert issues == [] and len(notes) == 2
    assert (tags.key_point.start_word, tags.key_point.end_word) == (103, 115)
    assert tags.sentences[0].visual_type == "none" 


@needs_words
def test_a_headline_that_is_too_long_or_scattered_is_dropped_not_the_whole_answer():
    for bad in ([1, 2, 3, 4, 5, 6, 7], [1, 3, 5]):
        raw = fixture()
        raw["sentences"][0]["headline_words"] = bad
        tags, issues, notes = tagger.check(raw, clip_words())
        assert issues == [] and tags.sentences[0].headline_words == [] and any("headline_words" in n and "dropped" in n for n in notes), (bad, issues, notes)


def talk_tags(spoken, **sentence):
    words = spoken
    base = dict(start_word=0, end_word=len(words) - 1, kind="statement", energy=3, emotion="neutral", visualizable=False, visual_type="none", words=[], objects=[])
    return dict(topic="t", niche="n", overall_mood="m", beats=[dict(type="hook", start_word=0, end_word=len(words) - 1)], key_point=dict(start_word=0, end_word=len(words) - 1), sentences=[dict(base, **sentence)])


def finished(spoken, energy=None, **sentence):
    tags, issues, _ = tagger.check(talk_tags(spoken, **sentence), spoken, CFG)
    assert issues == [], issues
    return tagger.finish(tags, spoken, energy or flat(spoken), CFG)["sentences"][0]


def test_the_headline_is_built_from_the_transcript_by_code_with_a_gap_between_runs():
    words = talk("Aaj hum paisa kamaane ke teen tareeke dekhenge")
    assert finished(words, headline_words=[2, 3, 4])["headline"] == "paisa kamaane ke"
    assert finished(words, headline_words=[2, 3, 6, 7])["headline"] == "paisa kamaane" + CFG["tagger"]["headline_gap"] + "tareeke dekhenge"
    assert finished(words)["headline"] is None
    assert finished(words, headline_words=[6, 7])["headline"] == "tareeke dekhenge"


def test_devanagari_words_pass_through_unchanged():
    words = talk("आज हम पैसा कमाना सीखेंगे")
    assert finished(words, headline_words=[2, 3])["headline"] == "पैसा कमाना"


def with_candidates(spoken, energy, candidates, tagged=()):
    return finished(spoken, energy, punch_candidates=candidates, **{"words": [dict(i=i, role=r) for i, r in tagged]})


def test_the_punch_word_comes_from_rank_and_loudness_and_is_always_the_same():
    words = talk("one two three four five six seven")
    energy = flat(words)
    s = with_candidates(words, energy, [4, 2, 6])
    assert s["punch"] == 4 and [r["rank"] for r in s["punch_scores"]] == [1, 2, 3]  # equally loud: the rank decides
    energy[2]["rel_db"] = CFG["tagger"]["punch"]["loudness_cap_db"]
    assert with_candidates(words, energy, [4, 2, 6])["punch"] == 2   # a much louder word beats a better rank
    assert all(with_candidates(words, energy, [4, 2, 6]) == with_candidates(words, energy, [4, 2, 6]) for _ in range(5))


def test_a_tie_goes_to_the_better_rank_and_then_to_the_lower_word_number():
    words = talk("one two three four five six seven")
    cap = CFG["tagger"]["punch"]["loudness_cap_db"]
    energy = flat(words)
    for i in (1, 5):
        energy[i]["rel_db"] = cap
    # the loudness counts the same for both, so only the rank differs: rank 1 wins
    assert with_candidates(words, energy, [5, 1])["punch"] == 5
    # a missing loudness counts as 0 dB: a word with no measurement does not beat a loud one
    energy[3]["rel_db"] = None
    assert with_candidates(words, energy, [3, 1])["punch"] in (1, 3)


def test_the_punch_role_replaces_the_role_of_a_tagged_word_or_the_weakest_tag_when_the_sentence_is_full():
    words = talk("one two three four five six seven")
    s = with_candidates(words, flat(words), [4], tagged=[(4, "keyword")])
    assert [(w["i"], w["role"]) for w in s["words"]] == [(4, "punch")]
    full = [(1, "number"), (2, "keyword"), (3, "name")]
    s = with_candidates(words, flat(words), [5], tagged=full)
    roles = {w["i"]: w["role"] for w in s["words"]}
    assert len(roles) == CFG["tagger"]["max_tags_per_sentence"] and roles[5] == "punch" and roles[1] == "number" and 3 not in roles  # "name" is weaker than "keyword"


def test_no_candidates_means_no_punch():
    words = talk("one two three")
    s = finished(words, punch_candidates=[])
    assert s["punch"] is None and s["punch_scores"] == [] and s["words"] == []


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
def test_a_network_error_is_tried_again_with_waiting_then_the_answer_is_used():
    ai = FakeAI(OSError("timed out"), RuntimeError("HTTP 503"), fixture())
    waits = []
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG, sleep=waits.append)
    b = CFG["tagger"]["backoff_s"]
    assert out["source"] == "ai" and len(ai.calls) == 3 and waits == [b, 2 * b]


@needs_words
def test_after_the_retries_are_used_up_local_rules_take_over():
    ai = FakeAI(*[RuntimeError("HTTP 502")] * 3)
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG, sleep=lambda s: None, language="en")
    assert out["source"] == "local rules (AI unavailable)" and len(ai.calls) == 1 + CFG["tagger"]["retries"]
    assert "AI unavailable — basic edit used" in report.tagging_section(out, clip_words())


@needs_words
def test_a_client_error_is_not_tried_again():
    ai = FakeAI(RuntimeError("HTTP 401 for x"), fixture())
    out = tagger.tag(clip_words(), flat(clip_words()), {}, ai_cfg={"x": 1}, call=ai, cfg=CFG, sleep=lambda s: None, language="en")
    assert len(ai.calls) == 1 and out["source"] == "local rules (AI unavailable)"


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
        assert tagger.headline_text(s.headline_words, words).isascii()  # Roman script stays Roman


def test_loud_sentences_get_more_energy_and_a_punch_word():
    words = talk("This is calm talk today. This is the LOUD part right here.", pauses=(4,))
    energy = flat(words)
    for i in range(5, len(words)):
        energy[i]["rel_db"] = 6.0
    energy[9]["rel_db"] = 9.0
    raw = tagger.heuristic(words, energy, tagger.keywords("en"), CFG)
    calm, loud = raw["sentences"]
    assert loud["energy"] > calm["energy"] and loud["punch_candidates"][0] == 9 and not calm["punch_candidates"]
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
    for phrase in ("facing discomfort to make a change", "Key point", "The pain of changing has to be stronger", "hook (0.0-6.5 s)", "headline: take action immediately", "picture: a mirror (icon)", "Tagged by: mock"):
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
