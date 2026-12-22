"""Part 27 (so far only the input part): report.md in plain words, next to the other files of the run. Later groups add their own sections."""
from collections import Counter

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
    lines.append(f"- Podcast / interview style: {_say(r['podcast_likely'])} (object at the face: {_say(sig['occluder_near_mouth'])}, several people: {_say(sig['several_speakers'])}).")
    if r.get("cameras"):
        c = r["cameras"]
        lines.append(f"- Cameras: {c['cameras']} ({c['method']}). " + ", ".join(f"{s['start']}-{s['end']} s: camera {k}" for s, k in zip(faces_report["shots"], c["per_shot"]) if k) + ".")
    t = r["burned_in_text"]
    lines.append(f"- Burned-in text or watermark: {_say(t['found'])} (found with {t['method']}).")
    if t["found"]:
        lines.append("  - " + t["warning"])
        for z in t["no_caption_zones"]:
            lines.append(f"  - no captions or pop-ins at {z['box']} from {z['start']} to {z['end']} s ({z['source']})")
    if r.get("manual_override"):
        lines += ["- Manual override (it wins over detection):"] + [f"  - {n}" for n in r["manual_override"]]
    lines += ["", "## Faces, shot by shot", ""]
    for s in faces_report["shots"]:
        if not s["found"]:
            lines.append(f"- {s['start']}-{s['end']} s: no face found.")
            continue
        lines.append(f"- {s['start']}-{s['end']} s: headroom {s['headroom']}, room for {s['text_behind_lines']} line(s) of text behind the person" + "".join(f", {o['label']}{' (not sure)' if o['uncertain'] else ''} {o['relation']} at {o['box']}" for o in s["near_face"]) + ".")
        lines += [f"  - {rule}" for rule in s["rules"]]
    if r["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in r["warnings"]]
    return "\n".join(lines)


def tagging_section(tags, words):
    say = lambda a, b: " ".join(w.text for w in words[a:b + 1])
    lines = ["## What the talk is about", "", f"- Topic: {tags['topic']} (niche: {tags['niche']}, mood: {tags['overall_mood']}). Tagged by: {tags['source']}."]
    if tags["source"].startswith("local rules"):
        lines.append("- **AI unavailable — basic edit used.** The talk was tagged by local rules (" + tags["source"] + ").")
    if tags.get("usage"):
        tokens = sum((u.get("total_tokens") or 0) for u in tags["usage"])
        cost = sum((u.get("cost") or 0) for u in tags["usage"])
        lines.append(f"- AI use: {len(tags['usage'])} call(s), {tokens} tokens, cost {round(cost, load()['precision'])} USD ({tags['usage'][0].get('model')}).")
    lines.append("- Beats: " + "; ".join(f"{b['type']} ({words[b['start_word']].start:.1f}-{words[b['end_word']].end:.1f} s)" for b in tags["beats"]) + ".")
    k = tags["key_point"]
    lines.append(f"- Key point (the one thing to remember): \"{say(k['start_word'], k['end_word'])}\"")
    for s in tags["sentences"]:
        marks = ", ".join(f"{words[w['i']].text} ({w['role']})" for w in s["words"])
        lines.append(f"- {words[s['start_word']].start:.1f}-{words[s['end_word']].end:.1f} s, {s['kind']}, energy {s['energy']}, {s['emotion']}" + (f"; tagged: {marks}" if marks else "") + (f"; punch word: {words[s['punch']].text}" if s.get("punch") is not None else "") + (f"; headline: {s['headline']}" if s["headline"] else "") + (f"; picture: {s['visual_idea']} ({s['visual_type']})" if s["visualizable"] else ""))
    if tags["warnings"]:
        lines += ["", "Tagger notes:"] + [f"- {w}" for w in tags["warnings"]]
    return "\n".join(lines)


def write(path, sections):
    path.write_text("# Edit report\n\n" + "\n\n".join(sections) + "\n", encoding="utf-8")


def caption_section(theme, why, ranking, seen, events, notes, words, fps):
    """Theme, accent and every contrast fix, in plain words."""
    p = load()["precision"]
    lines = ["## Theme and captions", "", f"- Theme: **{theme}** - {why}."]
    lines.append("- Colours of the video (hue in degrees; no hue = white, grey or black, not used): " + "; ".join(
        f"{c['source']} {round(c['hue'])}° ({round(c['share'] * 100)}%)" if c["has_hue"] else f"{c['source']} no hue ({round(c['share'] * 100)}%)" for c in seen["colours"]) + ".")
    lines.append("- Themes by distance from those colours: " + ", ".join(f"{r['theme']} {round(r['hue_distance'])}°" for r in ranking) + ".")
    from collections import Counter
    fixes = Counter(e["contrast"]["fix"] for e in events)
    lines.append(f"- {len(events)} caption groups; places: " + ", ".join(f"{n} {k}" for k, n in Counter(e["position"] for e in events).items()) + "; contrast fixes: " + (", ".join(f"{n} x {k}" for k, n in fixes.items() if k != "none") or "none") + f" ({fixes.get('none', 0)} groups needed none).")
    for n, e in enumerate(events):
        c = e["contrast"]
        if c["fix"] != "none":
            text = " ".join(w["text"] for w in e["words"])
            lines.append(f"  - caption {n} \"{text}\" ({e['start_frame'] / fps:.1f}-{e['end_frame'] / fps:.1f} s): contrast {c['ratio_before']} -> {c['ratio_after']} with {c['fix']} (tried: {', '.join(c.get('tried', []))}); background luminance {c['background']['mean_luminance']} ± {c['background']['std']}")
    low = [n for n, e in enumerate(events) if e["contrast"]["ratio_before"] is None]
    if low:
        lines.append(f"- {len(low)} group(s) could not be checked (no frame read behind them).")
    lines += [f"- {x}" for x in notes]
    return "\n".join(lines)


def camera_section(timeline, notes, fps):
    """Every camera move with the reason it was made, in plain words."""
    ev = timeline["events"]
    zooms = [e for e in ev if e["type"] == "zoom"]
    lines = ["## Camera: zoom, blur, cutouts", "", f"- Motion personality: **{timeline.get('personality')}** (drawn with the seed); {len(zooms)} zoom moves, {sum(e['type'] == 'shake' for e in ev)} shake, {sum(e['type'] == 'blur' for e in ev)} blur, {sum(e['type'] == 'cutout' for e in ev)} cutout."]
    when = lambda e: f"{e['start_frame'] / fps:.1f}-{e['end_frame'] / fps:.1f} s"
    for e in zooms:
        lines.append(f"  - zoom {when(e)}: {e['kind']} {e['from_scale']} -> {e['to_scale']} ({e['ease']}): {e['reason']}")
    for e in ev:
        if e["type"] == "blur":
            lines.append(f"  - blur {when(e)}: {e['px']} px: {e['reason']}")
        elif e["type"] == "cutout":
            lines.append(f"  - cutout {when(e)}: {e['kind']} ({e['use']}) headline \"{e.get('headline')}\"")
        elif e["type"] == "headline":
            lines.append(f"  - headline {when(e)}: \"{e['text']}\" ({e['reason']})")
        elif e["type"] == "shake":
            lines.append(f"  - shake {when(e)}: {e['reason']}")
    lines += [f"- {x}" for x in notes]
    return "\n".join(lines)


def graphics_section(timeline, notes, fps):
    """Cutaway scenes, pop-ins and transitions with their reasons, and what was left out."""
    ev = timeline["events"]
    when = lambda e: f"{e['start_frame'] / fps:.1f}-{e['end_frame'] / fps:.1f} s"
    scenes = [e for e in ev if e["type"] == "scene"]
    popins = [e for e in ev if e["type"] == "popin"]
    trans = [e for e in ev if e["type"] == "transition"]
    cut = sum(e["end_frame"] - e["start_frame"] for e in scenes) / max(1, timeline["duration_frames"])
    lines = ["## Graphics: cutaways, pop-ins, transitions", "", f"- {len(scenes)} cutaway scene(s) ({round(cut * 100)}% of the time), {len(popins)} pop-in(s), {len(trans)} transition(s)."]
    for e in scenes:
        lines.append(f"  - scene {when(e)}: {e['kind']} in a {e['container']} (decor: {', '.join(e['decor'])}; motion {e['motion']['item']['name']}) - {e['reason']}"
                     + (f" - items: {' | '.join(i['text'] for i in e.get('items', []))}" if e.get("items") else "") + (f" - number {e['number']['value']}{e['number']['unit']} {e['number']['label']}" if e.get("number") else ""))
    for e in popins:
        lines.append(f"  - pop-in {when(e)}: {e['kind']} {e.get('label') or e['icon']['id']} at the {e['placement']} ({e['motion']['name']}) - {e['reason']}")
    for e in trans:
        lines.append(f"  - transition {when(e)}: {e['kind']} ({e['role']}, {e['frames']} frames)")
    lines += [f"- left out: {x}" for x in notes]
    return "\n".join(lines)


def pacing_section(info, notes, fps):
    """Pause trimming, the hook checklist, pacing fixes, ending and reaction shots."""
    lines = ["## Pacing, hook, ending", ""]
    if info["trim"]:
        t = info["trim"]
        lines.append(f"- Pause trimming: {t['cuts']} cut(s), {t['saved_s']} s saved; pauses kept longer: " + (", ".join(f"{a:.1f}-{b:.1f} s kept {k} s" for a, b, k in t["kept"] if k != min(x[2] for x in t["kept"])) or "none") + ".")
    else:
        lines.append("- Pause trimming: off (--trim-pauses switches it on).")
    lines.append("- Hook checklist (first 3 s):")
    lines += [f"  - {rule}: {result}" for rule, result in info["hook"]]
    gaps = info["gaps"]
    fixed = [g for g in gaps if g["fix"] != "none"]
    lines.append(f"- Pacing: {len(gaps)} stretch(es) were longer than their energy allows; {len(fixed)} fixed" + "".join(f"; {g['from'] / fps:.1f}-{g['to'] / fps:.1f} s {g['fix']}" for g in fixed) + ".")
    lines.append(f"- {info['calm_dropped']} optional event(s) dropped just before the key point.")
    lines.append(f"- Loudness rules: " + (", ".join(info["loud"]) or "nothing to add") + ".")
    e = info["ending"]
    lines.append(f"- Ending: {e['hold_s']} s after the last word ({'ok' if e['ok'] else 'too short'}); captions in the ending keep only the CTA verb as emphasis.")
    lines.append("- Reaction shots (the other person between two shots of the same person): " + (", ".join(f"{a:.1f}-{b:.1f} s" for a, b in info["reactions"]) or "none") + ".")
    lines += [f"- {x}" for x in notes]
    return "\n".join(lines)


def look_section(L, similar, note, top_n):
    """The direction and why, the theme, the personality, and whether the look was reshuffled because of the history."""
    top = L["ranking"][:top_n]
    lines = ["## Look (direction)", "", f"- Direction: **{L['name']}**, motion personality {L['personality']}, caption entry {L['entry']}, theme {L['theme_name']}, seed {L['seed']}."]
    lines.append("- Directions by score: " + "; ".join(f"{r['direction']} {r['score']} ({r['why'].strip('; ') or 'no match'})" if r.get("score") is not None else f"{r['direction']} ({r['why']})" for r in top) + ".")
    if similar is not None:
        lines.append(f"- Similarity to the recent runs of this video: {similar:.2f} (reshuffled above the limit).")
    if note:
        lines.append(f"- {note}")
    return "\n".join(lines)


def sound_section(timeline, plan, fps):
    """Group I: the sound events and the music chosen, in plain words."""
    s = timeline.get("sound") or {}
    if not s.get("enabled") or not plan:
        return "## Sound\n\n- Off: the voice only (no sfx, no music)."
    ev = [e for e in timeline["events"] if e["type"] == "sfx_hook"]
    m = s["music"]
    lines = ["## Sound", "", f"- Family **{s['family']}** (motion personality {s.get('personality')}); {len(ev)} sfx. Music bed: **{m['track']}** ({m['bpm']} BPM; {m['why']}); {m['level_db']} dB under the voice, {m['duck_db']} dB while words are spoken.",
             f"- Key point at frame {s['key_frame']}: riser before it, hit on it" + (", the bed drops out just before it." if s["key_frame"] is not None else ".")]
    lines += [f"  - {e['sfx']} at {e['anchor_frame'] / fps:.2f} s (file starts frame {e['start_frame']}, {e['gain_db']} dB): {e['reason']}" for e in ev]
    return "\n".join(lines + [f"- {x}" for x in plan["notes"]])


def fallback_section(tags, spans, cfg):
    f = cfg["fallback"]
    lines = ["## Edit from the sound alone", "", f"- **{f['warning']}**", f"- {len(spans)} phrases found by loudness (a pause of {f['pause_s']} s or more ends a phrase); the first is the hook, the loudest is the key point, the last gets the ending move.",
             "- Made: camera moves from phrase energy. Not made: captions, pop-ins, word colours, headlines, cutouts with text."]
    for k, (a, b, db) in enumerate(spans):
        lines.append(f"  - phrase {k}: {a:.1f}-{b:.1f} s, {round(db, cfg['precision'])} dB, energy {tags['sentences'][k]['energy']}")
    return "\n".join(lines)


def warnings_all(report, tags_warnings, notes, cfg):
    """Every warning of the run in one list: input check, tagger, no transcript, a cutout mask that fell back to a blurred background."""
    words = cfg["fallback"]["mask_note_words"]
    out = list(report["warnings"]) + list(tags_warnings) + [n for n in notes if any(w in n for w in words)]
    return list(dict.fromkeys(out))


def summary_section(report, faces_report, timeline, fps, theme_name, why, notes, tags_warnings, no_text, cfg, trim=None):
    """Part 27, the top of report.md: direction, edit summary, warnings."""
    ev, labels = timeline["events"], cfg["report_summary"]["labels"]
    count = Counter(e["type"] for e in ev)
    sp = report["speakers"]
    lines = ["## Summary", "", "### Direction", "",
             f"- Theme **{theme_name}**: {why}. Motion personality: {timeline.get('personality')}.",
             f"- Podcast / interview style: {_say(report['podcast_likely'])}; people: {sp['people']}."]
    lines += ["", "### What was made", ""]
    lines.append(f"- Cuts made: {trim['cuts'] if trim else 0}, seconds saved: {trim['seconds_saved'] if trim else 0}" + ("" if trim else " (pause trimming off)") + ".")
    lines += [f"- {labels[t].capitalize()}: {count.get(t, 0)}" for t in labels]
    lines += ["", "### Warnings", ""]
    ws = warnings_all(report, tags_warnings, notes, cfg)
    lines += [f"- {w}" for w in ws] or ["- none"]
    return "\n".join(lines)


def qc_section(qc):
    """The QC checks (Parts 15 and 26): what passed, what was fixed on its own, and what needs a person."""
    c = qc["counts"]
    lines = ["## Quality checks", "", f"- {c['pass']} check(s) passed, {c['auto-fixed']} problem(s) fixed automatically, {c['warn']} warning(s)" + ("." if qc["ok"] else ": look at the warnings below."), ""]
    for status, title in (("warn", "Warnings"), ("auto-fixed", "Fixed automatically"), ("pass", "Passed")):
        rows = [r for r in qc["results"] if r["status"] == status]
        if rows:
            lines += [f"**{title}**", ""] + [f"- {r['check']}: {r['reason']}" for r in rows] + [""]
    return "\n".join(lines).rstrip()
