"""Part 27 (so far only the input part): report.md in plain words, next to the other files of the run. Later groups add their own sections."""
from .edit_config import load


def _say(v):
    return "yes" if v else "no"


def input_section(r, faces_report, cfg=None):
    calm = (cfg or load())["input_check"]["audio"]["calm_lra_lu"]
    lines = ["## The source", ""]
    q = r["resolution"]
    lines.append(f"- Size: {r['width']}x{r['height']}, {r['duration']} s, {r['fps']} fps. " + ("Good enough." if q["ok"] else q["warning"] + "."))
    lines.append(f"- Shape: {r['aspect']['action']}.")
    if r["loudness"]:
        lo = r["loudness"]
        lines.append(f"- Loudness: {lo['lufs']} LUFS; to reach {lo['target_lufs']} LUFS the volume changes by {lo['gain_db']} dB. Loudness range {lo['lra']} LU" + (" (even speaker: the edit gets more visual events)." if lo["lra"] is not None and lo["lra"] < calm else "."))
    if r["noise"]:
        lines.append(f"- Background noise: {r['noise']['noise_floor_db']} dB in the pauses, so " + ("a light denoise is applied." if r["noise"]["denoise"] else "no denoise is needed."))
    lines.append(f"- Cuts already in the clip: {len(r['existing_cuts'])}" + (" at " + ", ".join(f"{t} s" for t in r["existing_cuts"]) + ". Transitions and framing changes go there; no zoom moves across them." if r["existing_cuts"] else "."))
    sp = r["speakers"]
    who = ", ".join(f"{s['start']}-{s['end']} s: person {p}" for s, p in zip(faces_report["shots"], sp["per_shot_person"])) if sp.get("per_shot_person") else ""
    lines.append(f"- People: {sp['people']} ({sp['method']})." + (f" {who}." if who else ""))
    sig = r["podcast_signals"]
    lines.append(f"- Podcast / interview style: {_say(r['podcast_likely'])} (object near the chin: {_say(sig['occluder_near_mouth'])}, several people: {_say(sig['several_speakers'])}).")
    t = r["burned_in_text"]
    lines.append(f"- Burned-in text or watermark: {_say(t['found'])} (found with {t['method']}).")
    if t["found"]:
        lines.append("  - " + t["warning"])
        for z in t["no_caption_zones"]:
            lines.append(f"  - no captions or pop-ins at {z['box']} from {z['start']} to {z['end']} s ({z['source']})")
    lines += ["", "## Faces, shot by shot", ""]
    for s in faces_report["shots"]:
        if not s["found"]:
            lines.append(f"- {s['start']}-{s['end']} s: no face found.")
            continue
        lines.append(f"- {s['start']}-{s['end']} s: headroom {s['headroom']}, room for {s['text_behind_lines']} line(s) of text behind the person" + (f", something next to the chin at {s['occluders'][0]['box']}" if s["occluders"] else "") + ".")
        lines += [f"  - {rule}" for rule in s["rules"]]
    if r["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in r["warnings"]]
    return "\n".join(lines)


def tagging_section(tags, words):
    say = lambda a, b: " ".join(w.text for w in words[a:b + 1])
    lines = ["## What the talk is about", "", f"- Topic: {tags['topic']} (niche: {tags['niche']}, mood: {tags['overall_mood']}). Tagged by: {tags['source']}."]
    lines.append("- Beats: " + "; ".join(f"{b['type']} ({words[b['start_word']].start:.1f}-{words[b['end_word']].end:.1f} s)" for b in tags["beats"]) + ".")
    k = tags["key_point"]
    lines.append(f"- Key point (the one thing to remember): \"{say(k['start_word'], k['end_word'])}\"")
    for s in tags["sentences"]:
        marks = ", ".join(f"{words[w['i']].text} ({w['role']})" for w in s["words"])
        lines.append(f"- {words[s['start_word']].start:.1f}-{words[s['end_word']].end:.1f} s, {s['kind']}, energy {s['energy']}, {s['emotion']}" + (f"; tagged: {marks}" if marks else "") + (f"; headline: {s['headline']}" if s["headline"] else "") + (f"; picture: {s['visual_idea']} ({s['visual_type']})" if s["visualizable"] else ""))
    if tags["warnings"]:
        lines += ["", "Tagger notes:"] + [f"- {w}" for w in tags["warnings"]]
    return "\n".join(lines)


def write(path, sections):
    path.write_text("# Edit report\n\n" + "\n\n".join(sections) + "\n", encoding="utf-8")
