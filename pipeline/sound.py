"""Group I (PROJECT_MASTER.md section 8): sound design.
plan() / apply() read the events of timeline.json (zoom, popin, transition, cutout, ...) and add `sfx_hook` events plus a `sound` block (speech spans, key point, the music chosen).
mix_audio() (called by edit_render.final) reads only timeline.json and the video's own audio: it puts the sfx and a ducked music bed under the voice and sets the loudness.
generate() makes every sound file with numpy (nothing is downloaded); the numbers are in config/rules.yaml `sound:`."""
import json
import math
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import edit_config, media
from .edit_config import pick_range, pick_weighted, rng
from .schema import ROOT, read_json, write_json


def sound_cfg(cfg=None):
    return (cfg or edit_config.load())["sound"]


def lin(db, c):
    return c["log_base"] ** (db / c["db_per_decade"])


def to_db(x, c):
    return c["db_per_decade"] * math.log(max(float(x), c["eps"]), c["log_base"])


def folder_of(c, folder=None):
    return Path(folder) if folder else ROOT / c["folder"]


# ---------- making the sound files ----------
def _noise(c, *salt):
    return rng("sound", *salt).getrandbits(c["noise_seed_bits"])


def _lowpass(x, cutoff, sr):
    """One-pole low-pass with a cut-off per sample."""
    a = (1 - np.exp(-2 * np.pi * cutoff / sr)).tolist()
    y, s, xs = [], 0.0, x.tolist()
    for k, v in enumerate(xs):
        s += a[k] * (v - s)
        y.append(s)
    return np.array(y)


def _phase(freq, sr):
    return np.cumsum(2 * np.pi * freq / sr)


def family_of(c, family):
    return c["sfx"]["family"][family]


def sfx_length(name, family, c):
    return c["sfx"][name]["length_s"] * family_of(c, family)["time_scale"]


def sfx_anchor_s(name, family, c):
    """Where in the file the sound 'happens' (the frame it must land on): the loudest moment of a whoosh, the end of a riser, the start of the rest."""
    spec = c["sfx"][name]
    if not spec["anchor_peak"]:
        return 0.0
    return spec["peak_at"] * sfx_length(name, family, c) if spec["kind"] == "sweep" else sfx_length(name, family, c)


def sfx_wave(name, family, c):
    spec, fam, sr = c["sfx"][name], family_of(c, family), c["sample_rate"]
    length = sfx_length(name, family, c)
    n = round(length * sr)
    t = np.arange(n) / sr
    u = t / length
    noise = np.random.default_rng(_noise(c, "sfx", family, name)).standard_normal(n)
    bright, kind = fam["bright"], spec["kind"]
    if kind == "sweep":
        cut = spec["f_start"] * bright * (spec["f_end"] / spec["f_start"]) ** u
        warp = u ** (math.log(1 / 2) / math.log(spec["peak_at"]))
        y = _lowpass(noise, cut, sr) * np.sqrt(cut[0] / cut) * np.sin(np.pi * warp)   # noise power grows with the cut-off; flatten it so the bell sets the loudest moment
    elif kind == "blip":
        freq = spec["f_end"] * bright * (spec["f_start"] / spec["f_end"]) ** np.exp(-t / spec["decay_s"])
        y = np.sin(_phase(freq, sr)) * np.minimum(t / max(spec["attack_s"], c["min_pulse_s"]), 1) * np.exp(-t / spec["decay_s"])
    elif kind == "thump":
        freq = spec["f_end"] + (spec["f_start"] - spec["f_end"]) * np.exp(-t / spec["decay_s"])
        tone = np.sin(_phase(freq, sr)) * np.exp(-t / spec["decay_s"])
        burst = _lowpass(noise, np.full(n, spec["noise_cut_hz"] * bright), sr) * np.exp(-t / spec["noise_decay_s"])
        y = (tone + spec["noise_mix"] * burst / max(np.abs(burst).max(), c["eps"])) * np.minimum(t / max(spec["attack_s"], c["min_pulse_s"]), 1)
    elif kind == "rise":
        cut = spec["f_start"] * bright * (spec["f_end"] / spec["f_start"]) ** u
        tone = np.sin(_phase(cut, sr))
        y = (_lowpass(noise, cut, sr) / max(np.abs(noise).max(), c["eps"]) + spec["sine_mix"] * tone) * u ** spec["curve"]
        tail = round(c["min_pulse_s"] * sr)
        y[-tail:] *= np.linspace(1, 0, tail)
    else:
        raise ValueError(f"unknown sound kind {kind}")
    return y / max(np.abs(y).max(), c["eps"]) * c["peak_norm"]


def music_wave(name, c):
    m, sr = c["music"], c["music_sample_rate"]
    t = m["tracks"][name]
    bar_s = m["beats_per_bar"] * c["sfx"]["minute_s"] / t["bpm"]
    n = round(m["bars"] * bar_s * sr)
    out, x, octave = np.zeros(n), m["xfade_s"], c["semitones_per_octave"]
    for b, semi in enumerate(t["progression"][:m["bars"]]):
        ts = np.arange(round((bar_s + 2 * x) * sr)) / sr - x
        win = np.where(ts < x, np.sin(np.pi / 2 * np.clip((ts + x) / (2 * x), 0, 1)) ** 2, np.where(ts > bar_s - x, np.cos(np.pi / 2 * np.clip((ts - (bar_s - x)) / (2 * x), 0, 1)) ** 2, 1.0))
        tt = b * bar_s + ts
        pad = sum(np.sin(2 * np.pi * h * t["root_hz"] * 2 ** ((semi + iv) / octave) * tt) / h for iv in m["chords"][t["chord"]] for h in range(1, m["harmonics"] + 1))
        idx = (round(b * bar_s * sr) - round(x * sr) + np.arange(len(ts))) % n
        out[idx] += pad * win * m["pad_gain"]
    out /= max(np.abs(out).max(), c["eps"])
    if t["pulse"]:
        k = m["kick"]
        tk = np.arange(round(k["length_s"] * sr)) / sr
        kick = np.sin(_phase(k["f_end"] + (k["f_start"] - k["f_end"]) * np.exp(-tk / k["decay_s"]), sr)) * np.exp(-tk / k["decay_s"])
        for beat in range(m["bars"] * m["beats_per_bar"]):
            out[(round(beat * c["sfx"]["minute_s"] / t["bpm"] * sr) + np.arange(len(kick))) % n] += t["pulse"] * kick
    w = max(1, round(sr / m["lowpass_hz"]))
    padded = np.concatenate([out[-w:], out, out[:w]])
    out = np.convolve(padded, np.ones(w) / w, mode="same")[w:-w]
    return out / max(np.abs(out).max(), c["eps"]) * c["peak_norm"]


def write_wav(path, y, sr, c):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((np.clip(y, -1, 1) * c["pcm_scale"]).astype("<i2").tobytes())


def read_wav(path, c):
    with wave.open(str(path), "rb") as f:
        sr, raw = f.getframerate(), f.readframes(f.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / c["pcm_scale"], sr


def sfx_file(name, family):
    return f"sfx_{family}_{name}.wav"


def music_file(name):
    return f"music_{name}.wav"


def generate(cfg=None, folder=None, force=False):
    """Make the files that are missing (all of them with force). Same config = same files. Returns the paths written."""
    c = sound_cfg(cfg)
    folder = folder_of(c, folder)
    folder.mkdir(parents=True, exist_ok=True)
    wrote = []
    for family in c["sfx"]["family"]:
        for name in c["sfx"]["family"][family]["allow"]:
            p = folder / sfx_file(name, family)
            if force or not p.exists():
                write_wav(p, sfx_wave(name, family, c), c["sample_rate"], c)
                wrote.append(p)
    for name in c["music"]["tracks"]:
        p = folder / music_file(name)
        if force or not p.exists():
            write_wav(p, music_wave(name, c), c["music_sample_rate"], c)
            wrote.append(p)
    return wrote


# ---------- the plan: sfx_hook events and the music choice ----------
def speech_frames(spans, fps, c):
    """[(start_s, end_s)] of the words -> merged [[start_frame, end_frame]]."""
    out = []
    for a, z in sorted(spans):
        if out and a - out[-1][1] < c["speech_merge_gap_s"]:
            out[-1][1] = max(out[-1][1], z)
        else:
            out.append([a, z])
    return [[round(a * fps), round(z * fps)] for a, z in out]


def energy_band(energy, c):
    bands = c["music"]["energy_bands"]
    return next((b for b, (lo, hi) in bands.items() if lo <= energy <= hi), sorted(bands, key=lambda b: abs(sum(bands[b]) / 2 - energy))[0])


def pick_track(mood, energy, seed, c, history=()):
    """The mood words, the video's energy and the BPM range score every track; the seed picks among the best; the last tracks used are skipped while another one matches as well."""
    m = c["music"]
    words = set(re.findall(r"[a-z]+", (mood or "").lower()))
    band = energy_band(energy, c)
    lo, hi = m["bpm_by_energy"][band]
    score, why = {}, {}
    for name, t in m["tracks"].items():
        hit = sorted(words & set(t["moods"]))
        fit_e, fit_b = t["energy"][0] <= energy <= t["energy"][1], lo <= t["bpm"] <= hi
        score[name] = 2 * len(hit) + fit_e + fit_b
        why[name] = f"mood {'+'.join(hit) or 'no match'}, energy {round(energy, edit_config.load()["precision"] // 2)} {'fits' if fit_e else 'is outside'} its range, {t['bpm']} BPM {'in' if fit_b else 'outside'} the {band} band {lo}-{hi}"
    best = max(score.values())
    top = sorted(n for n in score if score[n] == best)
    fresh = [n for n in top if n not in list(history)[-m["history_len"]:]]
    name = rng(seed, "music").choice(fresh or top)
    return name, why[name] + ("; recently used tracks skipped" if fresh and len(fresh) < len(top) else "")


def _key(e, c):
    m = c["sfx"]["map"]
    for k in (f"{e['type']}:{e.get('kind') or e.get('name')}", e["type"]):
        if k in m:
            return m[k]
    return None


def plan(events, fps, duration_s, cfg, seed, personality, key_s, spans, mood, energy, history=()):
    """-> dict(events=[sfx_hook, ...], sound={...}, notes=[...]). Nothing here reads a file."""
    c = sound_cfg(cfg)
    s = c["sfx"]
    family = s["personality_family"].get(personality) or pick_weighted(rng(seed, "sfx_family"), {f: 1 for f in sorted(s["family"])})
    fam, notes = family_of(c, family), []
    gap = math.ceil(s["min_gap_s"] * fps)
    order = {n: i for i, n in enumerate(s["priority"])}
    cands = []
    for e in events:
        name = _key(e, c)
        if name and name in fam["allow"]:
            cands.append(dict(sfx=name, anchor=e["start_frame"], source=e["id"], prio=order[name], reason=f"{e['type']}{':' + str(e['kind']) if e.get('kind') else ''} at frame {e['start_frame']}"))
    key_frame = None if key_s is None else round(key_s * fps)
    if key_frame is not None:
        if s["key_hit"] in fam["allow"]:
            cands.append(dict(sfx=s["key_hit"], anchor=key_frame, source="key_point", prio=-2, reason="the key point"))
        if s["key_riser"] in fam["allow"]:
            anchor = key_frame - round(s["riser_end_gap_s"] * fps)
            if anchor - round(sfx_length(s["key_riser"], family, c) * fps) >= 0:
                cands.append(dict(sfx=s["key_riser"], anchor=anchor, source="key_point", prio=-1, reason="a riser that ends just before the key point"))
            else:
                notes.append("no riser: the key point comes too early for it")
    accepted = []
    for cand in sorted(cands, key=lambda x: (x["prio"], x["anchor"])):
        if all(abs(cand["anchor"] - a["anchor"]) >= gap for a in accepted):
            accepted.append(cand)
        else:
            notes.append(f"dropped {cand['sfx']} at frame {cand['anchor']}: another sound is within {s['min_gap_s']} s")
    limit = math.ceil(duration_s / s["minute_s"] * fam["max_per_minute"])
    if len(accepted) > limit:
        notes.append(f"{len(accepted) - limit} sound(s) dropped: the {family} family allows {fam['max_per_minute']} a minute")
        accepted = accepted[:limit]
    out = []
    for n, a in enumerate(sorted(accepted, key=lambda x: (x["anchor"], x["prio"]))):
        start = a["anchor"] - round(sfx_anchor_s(a["sfx"], family, c) * fps)
        out.append(dict(type="sfx_hook", id=f"sfx_{n}", sfx=a["sfx"], family=family, file=f"{c['folder']}/{sfx_file(a['sfx'], family)}", source=a["source"], anchor_frame=a["anchor"], start_frame=start,
                        end_frame=start + max(1, round(sfx_length(a["sfx"], family, c) * fps)), gain_db=pick_range(rng(seed, "sfx_gain", n), s["gain_db"]), reason=a["reason"]))
    track, why = pick_track(mood, energy, seed, c, history)
    t = c["music"]["tracks"][track]
    block = dict(enabled=c["enabled"], family=family, personality=personality, key_frame=key_frame, speech=speech_frames(spans, fps, c),
                 music=dict(track=track, file=f"{c['folder']}/{music_file(track)}", bpm=t["bpm"], why=why, level_db=c["music"]["level_db"], duck_db=c["music"]["duck_db"]))
    return dict(events=out, sound=block, notes=notes)


def _plain(x):
    """json default: a numpy number becomes a Python number."""
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.floating):
        return float(x)
    if isinstance(x, np.ndarray):
        return x.tolist()
    raise TypeError(f"{type(x).__name__} is not JSON serializable")


def apply(tl, words, tags, cfg=None, history=()):
    """Adds the sfx_hook events and the `sound` block to a timeline (in place). words: objects with .start/.end. Returns the plan."""
    c = sound_cfg(cfg)
    sentences = tags.get("sentences") or []
    energy = sum(x["energy"] for x in sentences) / len(sentences) if sentences else sorted(c["music"]["energy_bands"].values())[0][0]
    key = tags.get("key_point")
    p = plan(tl["events"], tl["fps"], tl["duration"], cfg, tl["seed"], tl.get("personality"), words[key["start_word"]].start if key else None, [(w.start, w.end) for w in words], tags.get("overall_mood"), energy, history)
    p = json.loads(json.dumps(p, default=_plain))  # numpy numbers (float32...) are not JSON: timeline.json must be able to hold the plan
    tl["events"] = sorted(tl["events"] + p["events"], key=lambda e: (e["start_frame"], e["end_frame"], e["id"]))
    tl["sound"] = p["sound"]
    return p


def history(cfg=None):
    path = ROOT / sound_cfg(cfg)["music"]["history_file"]
    return read_json(path) if path.exists() else []


def remember(track, cfg=None):
    c = sound_cfg(cfg)
    path = ROOT / c["music"]["history_file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, (history(cfg) + [track])[-c["music"]["history_len"] * 2:])


# ---------- the mix ----------
def duck_envelope(speech, fps, n, sr, c, key_frame=None):
    """Gain of the music bed, one value per sample (1 = the bed's own level). Ducked while there is speech (attack / release), out just before the key point, faded in and out."""
    m = c["music"]
    ctrl = m["control_hz"]
    steps = int(n / sr * ctrl) + 1
    hz = np.arange(steps) / ctrl
    want = np.ones(steps)
    for a, z in speech:
        want[(hz >= a / fps - m["duck_lead_s"]) & (hz < z / fps)] = lin(m["duck_db"] - m["level_db"], c)
    ca, cr = 1 - math.exp(-1 / (ctrl * m["attack_s"])), 1 - math.exp(-1 / (ctrl * m["release_s"]))
    g, out = 1.0, np.empty(steps)
    for k, w in enumerate(want):
        g += (w - g) * (ca if w < g else cr)
        out[k] = g
    if m["drop_before_key"] and key_frame is not None:
        a, z = key_frame / fps - m["drop_before_s"], key_frame / fps + m["return_s"]
        out *= np.interp(hz, [a - m["drop_ramp_s"], a, z, z + m["drop_ramp_s"]], [1, 0, 0, 1])
    total = n / sr
    out *= np.interp(hz, [m["start_s"], m["start_s"] + m["fade_in_s"]], [0, 1]) * np.interp(hz, [total - m["fade_out_s"], total], [1, 0])
    return np.interp(np.arange(n) / sr, hz, out)


def _level_db(x, spans, fps, sr, c):
    """RMS in dB over the speech stretches (the whole signal if there is none)."""
    parts = [x[round(a / fps * sr):round(z / fps * sr)] for a, z in spans]
    y = np.concatenate(parts) if parts and sum(map(len, parts)) else x
    return to_db(math.sqrt(float(np.mean(y ** 2))) if len(y) else 0, c)


def _resample(y, sr_from, sr_to):
    return y if sr_from == sr_to else np.interp(np.arange(round(len(y) * sr_to / sr_from)) / sr_to, np.arange(len(y)) / sr_from, y)


def mix(voice, tl, cfg=None, folder=None):
    """voice: mono float array at sample_rate. -> dict(mix, voice_db, music (the bed as mixed, or None), sfx (all sfx as mixed), envelope). Voice, sfx and music are separate arrays so each can be checked."""
    c = sound_cfg(cfg)
    sr, fps, block = c["sample_rate"], tl["fps"], tl["sound"]
    folder = folder_of(c, folder)
    n = len(voice)
    speech = block["speech"]
    voice_db = _level_db(voice, speech, fps, sr, c) if np.any(voice) else c["silent_voice_db"]
    sfx = np.zeros(n)
    for e in (e for e in tl["events"] if e["type"] == "sfx_hook"):
        y, rate = read_wav(folder / Path(e["file"]).name, c)
        y = _resample(y, rate, sr) * lin(voice_db + e["gain_db"] - to_db(math.sqrt(float(np.mean(y ** 2))), c), c)
        a = round(e["start_frame"] / fps * sr)
        lo, hi = max(a, 0), min(a + len(y), n)
        if hi > lo:
            sfx[lo:hi] += y[lo - a:hi - a]
    music, env = None, None
    mu = block.get("music")
    if mu:
        y, rate = read_wav(folder / Path(mu["file"]).name, c)
        y = _resample(y, rate, sr)
        y = np.tile(y, n // len(y) + 1)[:n]
        env = duck_envelope(speech, fps, n, sr, c, block.get("key_frame"))
        music = y * lin(voice_db + mu["level_db"] - to_db(math.sqrt(float(np.mean(y ** 2))), c), c) * env
    return dict(mix=voice + sfx + (music if music is not None else 0), voice_db=voice_db, music=music, sfx=sfx, envelope=env)


def measure(source, c, raw=False, pre=None):
    """Integrated loudness and true peak of a file (or of raw float32 mono at sample_rate with raw=True), as FFmpeg's loudnorm reports them."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats"] + (["-f", "f32le", "-ar", str(c["sample_rate"]), "-ac", "1"] if raw else []) + ["-i", str(source), "-vn", "-af", (pre + "," if pre else "") + f"loudnorm=I={c['target_lufs']}:TP={c['true_peak_db']}:LRA={c['loudness_range']}:print_format=json", "-f", "null", "-"]
    err = subprocess.run(cmd, capture_output=True).stderr.decode("utf-8", "replace")
    j = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    return dict(lufs=float(j["input_i"]), true_peak=float(j["input_tp"]), lra=float(j["input_lra"]), thresh=float(j["input_thresh"]), offset=float(j["target_offset"]))


def fit_loudness(raw, c):
    """Gain + a peak limiter, repeated until the loudness is at the target. A voice with high peaks needs the limiter to reach -14 LUFS under the true-peak ceiling, so the gain is corrected by what is still missing (times `step`) on every pass.
    -> (gain_db, the FFmpeg filter chain, what the last pass measured)."""
    lim = c["limiter"]
    gain = c["target_lufs"] - measure(raw, c, raw=True)["lufs"]
    tried, best = [], None
    for _ in range(lim["passes"]):
        chain = f"volume={gain:.3f}dB,alimiter=limit={lin(c['true_peak_db'] - lim['margin_db'], c):.4f}:level=disabled:attack={lim['attack_ms']}:release={lim['release_ms']}:asc=1,aresample={c['sample_rate']}"
        got = measure(raw, c, raw=True, pre=chain)
        miss = c["target_lufs"] - got["lufs"]
        tried.append((gain, got["lufs"]))
        if best is None or abs(miss) < abs(best["miss"]):
            best = dict(gain=gain, chain=chain, got=got, miss=miss)
        if abs(miss) <= c["loudness_tolerance_lu"] / lim["settle_div"]:
            break
        below = [t for t in tried if t[1] < c["target_lufs"]]
        above = [t for t in tried if t[1] > c["target_lufs"]]
        if below and above:   # the target is between two tries: interpolate between the closest ones
            (g0, l0), (g1, l1) = max(below, key=lambda t: t[1]), min(above, key=lambda t: t[1])
            gain = g0 + (g1 - g0) * (c["target_lufs"] - l0) / (l1 - l0)
        else:
            gain += miss * lim["step"]
    return best["gain"], best["chain"], best["got"]


def decode(video, c, seconds):
    """The video's audio as mono float at sample_rate, exactly `seconds` long (zeros if there is no audio)."""
    n = round(seconds * c["sample_rate"])
    if media.probe(video)["audio"]:
        y = np.frombuffer(media.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", c["sample_rate"], "-f", "f32le", "-"]), dtype="<f4").astype(np.float64)
    else:
        y = np.zeros(0)
    return np.pad(y, (0, max(0, n - len(y))))[:n]


def mix_audio(video, out, timeline, rules=None, cfg=None):
    """Takes the composed video (picture + the source's audio), puts sfx and the music bed under the voice, sets the loudness, writes `out`. Without a sound block (or with sound off) the video is only moved to `out`.
    Returns a dict for the report: music, sfx count, loudness before and after."""
    c = sound_cfg(cfg)
    video, out = Path(video), Path(out)
    block = timeline.get("sound")
    if not block or not block.get("enabled"):
        video.replace(out)
        return dict(mixed=False)
    generate(cfg)
    voice = decode(video, c, timeline["duration"])
    parts = mix(voice, timeline, cfg)
    raw = out.with_name(out.stem + "_mix.f32")
    raw.write_bytes(parts["mix"].astype("<f4").tobytes())
    try:
        gain, chain, pre = fit_loudness(raw, c)
        bitrate = ((rules or {}).get("export") or {}).get("audio_bitrate")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", video, "-f", "f32le", "-ar", c["sample_rate"], "-ac", 1, "-i", raw, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-filter:a", chain, "-ac", c["channels"], "-c:a", "aac"]
        media.run(cmd + (["-b:a", bitrate] if bitrate else []) + ["-movflags", "+faststart", out])
    finally:
        raw.unlink(missing_ok=True)
    video.unlink()
    post = measure(out, c)
    return dict(mixed=True, voice_db=round(parts["voice_db"], edit_config.load()["precision"]), before=pre, gain_db=round(gain, edit_config.load()["precision"]), after=post, sfx=sum(e["type"] == "sfx_hook" for e in timeline["events"]), music=(block.get("music") or {}).get("track"))
