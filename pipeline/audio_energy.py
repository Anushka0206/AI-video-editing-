"""Part 21 inputs: how loud and how high every word is. FFmpeg decodes, numpy measures (no librosa needed).

For each word: rms_db (loudness), rel_db (above or below the clip's median voiced word), pitch_hz (median),
pitch_change_st (semitones from the start to the end of the word; positive = rising; None when unvoiced).
"""
import numpy as np

from . import media
from .edit_config import load


def _signal(video, c, max_seconds=None):
    cmd = ["ffmpeg", "-v", "error", "-i", str(video)] + (["-t", str(max_seconds)] if max_seconds else [])
    return np.frombuffer(media.run(cmd + ["-vn", "-ac", "1", "-ar", str(c["sample_rate"]), "-f", "f32le", "-"]), np.float32)


def _frames(x, c):
    size, hop = round(c["frame_s"] * c["sample_rate"]), round(c["hop_s"] * c["sample_rate"])
    count = max(0, (len(x) - size) // hop + 1)
    index = np.arange(size)[None, :] + hop * np.arange(count)[:, None]
    return x[index] if count else np.zeros((0, size), np.float32), hop


def _f0(frames, c):
    """Pitch per frame by autocorrelation; 0 where the frame is silent or not voiced."""
    out = np.zeros(len(frames))
    if not len(frames):
        return out
    lo, hi = round(c["sample_rate"] / c["f0_max_hz"]), round(c["sample_rate"] / c["f0_min_hz"])
    size = frames.shape[1]
    centred = frames - frames.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(centred, n=size * 2, axis=1)
    corr = np.fft.irfft(spectrum * np.conj(spectrum), axis=1)[:, :size]
    energy = corr[:, 0]
    for i in range(len(frames)):
        if energy[i] <= 0 or hi >= size:
            continue
        lag = lo + int(np.argmax(corr[i, lo:hi]))
        if corr[i, lag] / energy[i] >= c["voiced_corr"]:
            out[i] = c["sample_rate"] / lag
    return out


def _steady(f0, c):
    """Drop frames whose pitch jumps away from the voiced frames around them (octave errors)."""
    out, w = f0.copy(), c["f0_context_frames"]
    for i in np.flatnonzero(f0 > 0):
        near = f0[max(0, i - w):i + w + 1]
        near = near[near > 0]
        if len(near) and abs(c["semitones_per_octave"] * np.log2(f0[i] / np.median(near))) > c["f0_jump_st"]:
            out[i] = 0
    return out


def measure(video, words, rules=None, max_seconds=None):
    """words: objects with .start and .end. Returns one dict per word."""
    c = (rules or load())["energy"]
    x = _signal(video, c, max_seconds)
    frames, hop = _frames(x, c)
    if not len(frames):
        return [dict(rms_db=None, rel_db=None, pitch_hz=None, pitch_change_st=None) for _ in words]
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    db = c["db_per_decade"] * np.log10(rms + c["eps"])
    f0 = _f0(frames, c)
    f0[db < c["gate_db"]] = 0
    f0 = _steady(f0, c)
    step = hop / c["sample_rate"]
    out = []
    for w in words:
        a, b = int(w.start / step), max(int(w.start / step) + 1, int(w.end / step))
        d, f = db[a:b], f0[a:b]
        item = dict(rms_db=float(np.mean(d)) if len(d) else None, pitch_hz=None, pitch_change_st=None)
        voiced = f[f > 0]
        if len(voiced):
            item["pitch_hz"] = float(np.median(voiced))
        if len(voiced) >= c["min_voiced_frames"]:
            third = max(1, round(len(voiced) / c["pitch_parts"]))
            first, last = float(np.median(voiced[:third])), float(np.median(voiced[-third:]))
            item["pitch_change_st"] = float(c["semitones_per_octave"] * np.log2(last / first))
        out.append(item)
    loud = [o["rms_db"] for o, f in zip(out, words) if o["rms_db"] is not None and o["pitch_hz"] is not None]
    median = float(np.median(loud)) if loud else 0.0
    for o in out:
        o["rel_db"] = None if o["rms_db"] is None else o["rms_db"] - median
    p = (rules or load())["precision"]
    return [{k: (None if v is None else round(v, p)) for k, v in o.items()} for o in out]
