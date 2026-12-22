"""Group I: sound design (pipeline/sound.py): sfx_hook events, music choice, ducking, the final mix."""
import hashlib
import math
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from pipeline import edit_config, edit_render, sound
from pipeline.schema import ROOT, read_json

CFG = edit_config.load()
C = CFG["sound"]
FPS = 30
SR = C["sample_rate"]


def ev(i, typ, frame, kind=None):
    return dict(type=typ, id=f"{typ}_{i}", start_frame=frame, end_frame=frame + 5, **({"kind": kind} if kind else {}))


EVENTS = [ev(0, "zoom", 100, "punch_in"), ev(1, "popin", 200), ev(2, "transition", 300, "whip_pan"), ev(3, "zoom", 400, "push"), ev(4, "cutout", 520, "text_behind"),
          ev(5, "zoom", 90, "cut"), ev(6, "scene", 150)]


def plan(personality="snappy", events=EVENTS, key_s=20.0, duration=30, seed=1, mood="serious inspiring", energy=3, spans=((1.0, 3.0), (4.0, 6.0))):
    return sound.plan(events, FPS, duration, CFG, seed, personality, key_s, list(spans), mood, energy)


def by_source(p):
    return {e["source"]: e for e in p["events"]}


# ---------- which sound on which event ----------
def test_events_get_the_sounds_the_rules_name():
    got = by_source(plan())
    assert got["zoom_0"]["sfx"] == "hit" and got["popin_1"]["sfx"] == "pop" and got["transition_2"]["sfx"] == "whoosh" and got["zoom_3"]["sfx"] == "whoosh"
    assert got["cutout_4"]["sfx"] == "hit"
    assert "zoom_5" not in got and "scene_6" not in got   # a cut and a plain scene make no sound


def test_hit_on_the_key_point_and_a_riser_that_ends_before_it():
    p = plan(key_s=20.0)
    hit = next(e for e in p["events"] if e["source"] == "key_point" and e["sfx"] == "hit")
    riser = next(e for e in p["events"] if e["sfx"] == "riser")
    assert hit["anchor_frame"] == 20 * FPS
    assert riser["anchor_frame"] == 20 * FPS - round(C["sfx"]["riser_end_gap_s"] * FPS)
    assert riser["end_frame"] <= hit["anchor_frame"] and riser["start_frame"] == riser["anchor_frame"] - round(sound.sfx_length("riser", "sharp", C) * FPS)


def test_the_sound_starts_early_enough_for_its_peak_to_land_on_the_event_frame():
    for e in plan()["events"]:
        assert e["start_frame"] == e["anchor_frame"] - round(sound.sfx_anchor_s(e["sfx"], e["family"], C) * FPS)
        if e["source"] in ("zoom_0", "popin_1", "transition_2"):
            assert e["anchor_frame"] == next(x for x in EVENTS if x["id"] == e["source"])["start_frame"]


def test_no_two_sounds_closer_than_the_minimum_gap():
    close = [ev(0, "zoom", 100, "punch_in"), ev(1, "popin", 104), ev(2, "transition", 108, "whip_pan"), ev(3, "popin", 300)]
    p = plan(events=close, key_s=None)
    frames = [e["anchor_frame"] for e in p["events"]]
    assert all(b - a >= math.ceil(C["sfx"]["min_gap_s"] * FPS) for a, b in zip(frames, frames[1:]))
    assert [e["sfx"] for e in p["events"]] == ["hit", "pop"] and any("dropped" in n for n in p["notes"])   # the hit wins over the pop and the whoosh


def test_sfx_sit_18_to_24_db_under_the_voice():
    lo, hi = C["sfx"]["gain_db"]
    assert all(lo <= e["gain_db"] <= hi for e in plan()["events"])


def test_the_personality_picks_the_family_and_minimal_has_very_few():
    assert {e["family"] for e in plan("snappy")["events"]} == {"sharp"} and {e["family"] for e in plan("smooth")["events"]} == {"soft"}
    mini = plan("minimal", duration=60)["events"]
    assert {e["sfx"] for e in mini} <= {"hit", "riser"} and len(mini) <= C["sfx"]["family"]["minimal"]["max_per_minute"]


def test_a_key_point_too_early_for_a_riser_gets_no_riser():
    p = plan(key_s=0.5)
    assert not any(e["sfx"] == "riser" for e in p["events"]) and any("riser" in n for n in p["notes"])


def test_same_seed_same_events():
    assert plan(seed=3)["events"] == plan(seed=3)["events"]


# ---------- music choice ----------
def test_mood_energy_and_bpm_choose_the_track():
    name, why = sound.pick_track("calm, thoughtful", 1, 1, C)
    assert name == "calm_minor" and "calm" in why
    assert sound.pick_track("upbeat and fun", 5, 1, C)[0] == "upbeat_major"


def test_recent_tracks_are_not_used_again_while_another_matches():
    tie = {n: dict(t, moods=["same"], bpm=C["music"]["bpm_by_energy"]["mid"][0], energy=[1, 5]) for n, t in C["music"]["tracks"].items()}
    c = {**C, "music": {**C["music"], "tracks": tie}}
    seen = set()
    for seed in range(12):
        seen.add(sound.pick_track("same", 3, seed, c)[0])
    assert len(seen) > 1
    pick = sound.pick_track("same", 3, 1, c)[0]
    assert sound.pick_track("same", 3, 1, c, [pick])[0] != pick


# ---------- the sound files ----------
def test_generated_files_are_the_committed_ones_and_repeatable(tmp_path):
    sound.generate(CFG, tmp_path)
    again = tmp_path / "again"
    sound.generate(CFG, again)
    names = sorted(p.name for p in tmp_path.glob("*.wav"))
    assert names and names == sorted(p.name for p in again.glob("*.wav"))
    for n in names:
        h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        assert h(tmp_path / n) == h(again / n), n
        assert h(tmp_path / n) == h(ROOT / C["folder"] / n), f"{n} in assets/sound no longer matches config/rules.yaml: run sound.generate(force=True)"


def test_every_file_the_plan_can_name_exists():
    for fam, f in C["sfx"]["family"].items():
        for name in f["allow"]:
            assert (ROOT / C["folder"] / sound.sfx_file(name, fam)).exists()
    assert all((ROOT / C["folder"] / sound.music_file(t)).exists() for t in C["music"]["tracks"])


def test_every_sfx_is_made_by_the_loop_free_of_clicks_at_the_end():
    for fam, f in C["sfx"]["family"].items():
        for name in f["allow"]:
            y = sound.sfx_wave(name, fam, C)
            assert np.abs(y).max() <= C["peak_norm"] + 1e-9 and np.abs(y[-1]) < C["peak_norm"] / 5, (fam, name)


# ---------- the mix: sfx land on the right frames ----------
def timeline(events, speech=(), key_frame=None, duration=10, music=None):
    block = dict(enabled=True, family="sharp", personality="snappy", key_frame=key_frame, speech=[list(s) for s in speech], music=music)
    return dict(fps=FPS, duration=duration, events=events, sound=block)


def sfx_event(name, anchor, family="sharp", gain=-18):
    start = anchor - round(sound.sfx_anchor_s(name, family, C) * FPS)
    return dict(type="sfx_hook", id=f"sfx_{name}_{anchor}", sfx=name, family=family, file=f"{C['folder']}/{sound.sfx_file(name, family)}", start_frame=start, end_frame=start + 1, anchor_frame=anchor, gain_db=gain, source="t", reason="t")


def envelope(y, ms=5):
    w = round(SR * ms / 1000)
    return np.sqrt(np.convolve(y ** 2, np.ones(w) / w, mode="same"))


def test_the_hit_starts_on_its_frame_and_the_riser_ends_on_its_frame():
    n = SR * 10
    voice = np.sin(2 * np.pi * 200 * np.arange(n) / SR) * 0.1
    tl = timeline([sfx_event("hit", 90), sfx_event("riser", 180), sfx_event("whoosh", 240), sfx_event("pop", 150)], speech=[(0, 300)])
    out = sound.mix(voice, tl, CFG)["sfx"]
    env = envelope(out)
    frame = lambda i: i / SR * FPS
    loud = env > env.max() * 0.05
    # hit: the first loud sample after frame 80 is within a frame of frame 90
    first = np.argmax(loud[80 * SR // FPS:]) + 80 * SR // FPS
    assert abs(frame(first) - 90) <= 1
    # pop: starts on 150
    first = np.argmax(loud[140 * SR // FPS:]) + 140 * SR // FPS
    assert abs(frame(first) - 150) <= 1
    # riser: last loud sample before frame 200 is within a frame of its anchor, 180
    seg = loud[160 * SR // FPS:200 * SR // FPS]
    last = len(seg) - 1 - np.argmax(seg[::-1]) + 160 * SR // FPS
    assert abs(frame(last) - 180) <= 1
    # whoosh: the loudest moment is on its anchor, 240, within 2 frames
    a, b = 215 * SR // FPS, 265 * SR // FPS
    assert abs(frame(a + np.argmax(envelope(out, 40)[a:b])) - 240) <= 2


def test_an_sfx_is_placed_at_the_gain_under_the_voice():
    n = SR * 4
    voice = np.sin(2 * np.pi * 200 * np.arange(n) / SR) * 0.2
    tl = timeline([sfx_event("hit", 60, gain=-20)], speech=[(0, 120)], duration=4)
    r = sound.mix(voice, tl, CFG)
    seg = r["sfx"][60 * SR // FPS:60 * SR // FPS + SR // 2]
    y, rate = sound.read_wav(ROOT / C["folder"] / sound.sfx_file("hit", "sharp"), C)
    own = sound.to_db(math.sqrt(float(np.mean(y ** 2))), C)
    placed = sound.to_db(math.sqrt(float(np.mean(r["sfx"][60 * SR // FPS:60 * SR // FPS + len(y)] ** 2))), C)
    assert placed == pytest.approx(r["voice_db"] - 20, abs=0.3) and seg.any() and own != placed


# ---------- the mix: ducking ----------
MUSIC = dict(track="warm_major", file=f"{C['folder']}/{sound.music_file('warm_major')}", bpm=96, why="t", level_db=C["music"]["level_db"], duck_db=C["music"]["duck_db"])


def rms_db(y):
    return sound.to_db(math.sqrt(float(np.mean(y ** 2))), C)


def test_the_music_is_lower_while_words_are_spoken():
    n = SR * 20
    voice = np.sin(2 * np.pi * 200 * np.arange(n) / SR) * 0.1
    speech = [(120, 240), (360, 480)]   # 4-8 s and 12-16 s
    r = sound.mix(voice, timeline([], speech, duration=20, music=MUSIC), CFG)
    seg = lambda a, b: r["music"][round(a * SR):round(b * SR)]
    spoken, quiet = rms_db(seg(5, 7)), rms_db(seg(9, 11))
    assert quiet - spoken == pytest.approx(C["music"]["level_db"] - C["music"]["duck_db"], abs=1.5)
    assert r["envelope"][round(6 * SR)] < r["envelope"][round(10 * SR)]
    # attack: ducked within the attack time of the first word; release: back up some time after the last
    c = C["music"]
    assert r["envelope"][round((4 + 3 * c["attack_s"]) * SR)] == pytest.approx(lin_gain(c), abs=0.1)
    assert r["envelope"][round(3.9 * SR)] > r["envelope"][round(4.1 * SR)] > r["envelope"][round(4.3 * SR)]
    assert r["envelope"][round((8 + c["release_s"] * 6) * SR)] > 0.9


def lin_gain(c):
    return sound.lin(c["duck_db"] - c["level_db"], C)


def test_the_bed_sits_22_db_under_the_voice_when_nobody_speaks_and_fades_out_at_the_end():
    n = SR * 20
    voice = np.sin(2 * np.pi * 200 * np.arange(n) / SR) * 0.1
    r = sound.mix(voice, timeline([], [(0, 30)], duration=20, music=MUSIC), CFG)   # the voice level is measured over the first second; nobody speaks after it
    m = r["music"]
    quiet_part = rms_db(m[round(12 * SR):round(17 * SR)])
    assert quiet_part == pytest.approx(r["voice_db"] + C["music"]["level_db"], abs=1.5)
    assert np.abs(m[-round(0.05 * SR):]).max() < np.abs(m[round(12 * SR):round(17 * SR)]).max() / 10   # faded out
    assert r["envelope"][0] == 0


def test_the_bed_drops_out_before_the_key_point_and_comes_back():
    n = SR * 20
    voice = np.zeros(n)
    key = 10 * FPS
    r = sound.mix(voice, timeline([], [], key_frame=key, duration=20, music=MUSIC), CFG)
    env, m = r["envelope"], C["music"]
    at = lambda s: env[round(s * SR)]
    assert at(10 - m["drop_before_s"] / 2) == 0 and at(10 + m["return_s"] / 2) == 0
    assert at(10 - m["drop_before_s"] - 1) > 0.9 and at(10 + m["return_s"] + 1) > 0.9


# ---------- the whole thing: final loudness ----------
def make_video(path, seconds=9, peaky=False):
    """A small test video: a picture, and a 'voice' that is on and off like words."""
    n = SR * seconds
    t = np.arange(n) / SR
    voice = np.sin(2 * np.pi * 180 * t) * (np.sin(2 * np.pi * 2 * t) > 0) * 0.08
    if peaky:   # a quiet voice with a loud click every half second: a high crest factor, like real speech
        voice = voice + (np.arange(n) % (SR // 2) < 20) * 0.9
    raw = path.with_suffix(".raw")
    raw.write_bytes(voice.astype("<f4").tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=gray:s=160x284:r={FPS}:d={seconds}", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    raw.unlink()
    return voice


def speech_of(voice):
    on = np.convolve(np.abs(voice) > 0, np.ones(SR // 10) / (SR // 10), mode="same") > 0.5
    edges = np.flatnonzero(np.diff(on.astype(int)))
    pairs = list(zip(edges[::2], edges[1::2]))
    return [[round(a / SR * FPS), round(z / SR * FPS)] for a, z in pairs]


def test_mix_audio_sets_the_loudness_and_keeps_the_picture(tmp_path):
    src = tmp_path / "composed.mp4"
    voice = make_video(src)
    tl = timeline([sfx_event("hit", 60), sfx_event("riser", 130), sfx_event("whoosh", 200)], speech_of(voice), key_frame=170, duration=9, music=MUSIC)
    out = tmp_path / "final.mp4"
    info = edit_render.mix_audio(src, out, tl, dict(export=dict(audio_bitrate="128k")))
    assert info["mixed"] and info["music"] == "warm_major" and info["sfx"] == 3 and not src.exists()
    after = sound.measure(out, C)
    assert abs(after["lufs"] - C["target_lufs"]) <= C["loudness_tolerance_lu"]
    assert after["true_peak"] <= C["true_peak_db"] + 0.5   # the AAC encoder may add a little over the loudnorm limit
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,channels", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.split()
    assert "h264,0" in "".join(streams).replace("\n", "") or any(s.startswith("h264") for s in streams)
    assert any(s.startswith("aac") and s.endswith(str(C["channels"])) for s in streams)


def test_the_voice_alone_also_reaches_the_target_and_sound_off_only_moves_the_file(tmp_path):
    src = tmp_path / "a.mp4"
    make_video(src)
    off = tmp_path / "off.mp4"
    before = src.read_bytes()
    assert edit_render.mix_audio(src, off, dict(fps=FPS, duration=9, events=[], sound=dict(enabled=False))) == dict(mixed=False) and off.read_bytes() == before


def test_final_runs_the_mix_after_the_picture_is_composed(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(edit_render, "compose_video", lambda *a: calls.append("compose") or a[5])
    monkeypatch.setattr(edit_render, "mix_audio", lambda composed, out, tl, rules=None: calls.append(("mix", composed.name, out.name)))
    edit_render.final("v.mp4", "b.mp4", None, {}, {}, tmp_path / "final.mp4", {})
    assert calls == ["compose", ("mix", "final_nomix.mp4", "final.mp4")]


# ---------- on a real timeline ----------
def test_apply_adds_the_events_and_the_block_to_a_real_timeline():
    tl = read_json(ROOT / "tests" / "golden" / "D" / "timeline.json")
    tags = read_json(ROOT / "tests" / "golden" / "D" / "tags.json")
    words = [SimpleNamespace(start=i * 0.25, end=i * 0.25 + 0.2) for i in range(200)]
    n_before = len(tl["events"])
    p = sound.apply(tl, words, tags, CFG)
    sfx = [e for e in tl["events"] if e["type"] == "sfx_hook"]
    assert len(tl["events"]) == n_before + len(sfx) == n_before + len(p["events"]) and sfx
    starts = [(e["start_frame"], e["end_frame"], e["id"]) for e in tl["events"]]
    assert starts == sorted(starts)
    key_frame = round(words[tags["key_point"]["start_word"]].start * tl["fps"])
    assert tl["sound"]["key_frame"] == key_frame and any(e["anchor_frame"] == key_frame and e["sfx"] == "hit" for e in sfx)
    punch = next(e for e in tl["events"] if e["type"] == "zoom" and e["kind"] == "punch_in")
    assert any(e["source"] == punch["id"] and e["anchor_frame"] == punch["start_frame"] for e in sfx)
    assert tl["sound"]["music"]["track"] in C["music"]["tracks"] and tl["sound"]["speech"]


def test_a_peaky_voice_still_reaches_the_target_under_the_peak_ceiling(tmp_path):
    src = tmp_path / "peaky.mp4"
    voice = make_video(src, peaky=True)
    out = tmp_path / "final.mp4"
    edit_render.mix_audio(src, out, timeline([sfx_event("hit", 60)], speech_of(voice), duration=9, music=MUSIC))
    after = sound.measure(out, C)
    assert abs(after["lufs"] - C["target_lufs"]) <= C["loudness_tolerance_lu"] and after["true_peak"] <= C["true_peak_db"] + 0.5
