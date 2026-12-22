"""Part 24: pause trimming. Pauses of trim.pause_min_s or more are cut down to a pad on each side; the pause before the key point and before the final line are kept
longer; nothing is cut on the last word. Cuts only happen inside pauses (between two words), so no word is ever cut.
plan() decides, apply() cuts the video and audio with FFmpeg, remap() moves the word times. Everything after it (faces, captions, zoom) is made for the trimmed video."""
from . import media


def plan(words, tags, duration, cfg):
    """dict(segments=[(old start, old end)], cuts=[new time of each cut], saved_s, kept=[(old gap start, old gap end, kept seconds)])."""
    t = cfg["trim"]
    key = tags["key_point"]["start_word"]
    last_line = tags["sentences"][-1]["start_word"]
    start = max(0.0, words[0].start - t["pad_s"])
    end = min(duration, words[-1].end + t["end_hold_s"])
    segments, here, kept_pauses = [], start, []
    for i, (w, nxt) in enumerate(zip(words, words[1:])):
        gap = nxt.start - w.end
        if gap < t["pause_min_s"]:
            continue
        keep = t["before_key_keep_s"] if i + 1 == key else t["before_last_keep_s"] if i + 1 == last_line else 2 * t["pad_s"]
        if gap - keep <= 0:
            continue
        cut_a, cut_b = w.end + keep / 2, nxt.start - keep / 2
        segments.append((here, cut_a))
        here = cut_b
        kept_pauses.append((w.end, nxt.start, keep))
    segments.append((here, end))
    new, cuts = 0.0, []
    for a, b in segments[:-1]:
        new += b - a
        cuts.append(round(new, cfg["precision"]))
    return dict(segments=segments, cuts=cuts, saved_s=round(duration - sum(b - a for a, b in segments), cfg["precision"]), kept=kept_pauses, new_duration=sum(b - a for a, b in segments))


def new_time(t, segments):
    """Old time -> time in the trimmed video (a time inside a removed stretch maps to the cut)."""
    total = 0.0
    for a, b in segments:
        if t < a:
            return total
        if t <= b:
            return total + (t - a)
        total += b - a
    return total


def remap(words, plan_):
    """The words with their times in the trimmed video."""
    seg = plan_["segments"]
    return [w.model_copy(update=dict(start=new_time(w.start, seg), end=new_time(w.end, seg))) if hasattr(w, "model_copy") else w.__class__(**{**w.__dict__, "start": new_time(w.start, seg), "end": new_time(w.end, seg)}) for w in words]


def apply(video, plan_, out, rules):
    """The trimmed video (same size and frame rate; the source's audio cut the same way)."""
    info = media.probe(video)
    seg = plan_["segments"]
    audio = bool(info["audio"])
    parts = []
    for n, (a, b) in enumerate(seg):
        parts.append(f"[0:v]trim=start={a:.4f}:end={b:.4f},setpts=PTS-STARTPTS[v{n}]")
        if audio:
            parts.append(f"[0:a]atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS[a{n}]")
    joined = "".join(f"[v{n}]" + (f"[a{n}]" if audio else "") for n in range(len(seg)))
    graph = ";".join(parts + [f"{joined}concat=n={len(seg)}:v=1:a={int(audio)}[v]" + ("[a]" if audio else "")])
    x = rules["export"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-filter_complex", graph, "-map", "[v]"] + (["-map", "[a]"] if audio else []) + \
          ["-c:v", "libx264", "-preset", x["preset"], "-crf", str(x["crf"]), "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-b:a", x["audio_bitrate"]] if audio else []) + [str(out)]
    media.run(cmd)
    return out
