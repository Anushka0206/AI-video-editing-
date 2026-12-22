"""run.py --mode edit. Built group by group from EDITING_RULES.md.

Group A (done): input check (Part 18) -> faces and shots -> face report (Part 19) -> who is in which shot.
Group B (done): speech to text -> audio energy per word -> tagger (Parts 0-1): tags.json.
Later groups add: colour and captions (C), zoom / cutout / blur (D), scenes and transitions (E), pacing (F), QC and timeline (G).
"""
import sys
from collections import Counter

from . import audio_energy, camera, captions, colour_scan, edit_config, edit_frames, edit_render, fallback, framing, face_report, input_check, near_face, people, report as report_md, tagger, themes, timeline as timeline_mod, zones
from .schema import ROOT, read_json, write_json


def out_folder(a):
    seed = a.seed if a.seed is not None else edit_config.load()["seed_default"]
    folder = ROOT / "output" / f"{a.video.stem}_edit_{seed}"
    return seed, folder


def live_ai_allowed(words, ai_cfg, cfg, ask=input, interactive=None):
    """Before ANY live AI call: say what is sent and what it costs, and ask. No keyboard (a pipe, a scheduler) = no call. Returns (allowed, note)."""
    d = cfg["dev"]
    if not d["confirm_live_ai"]:
        return True, None
    interactive = sys.stdin.isatty() if interactive is None else interactive
    calls = d["max_calls_per_run"]
    print(f"        LIVE AI CALL: sends {len(words)} transcript words to {ai_cfg['provider']} / {ai_cfg['model']}; "
          f"up to {calls} calls (the answer and at most one repair), about {round(calls * d['expected_cost_usd_per_call'], cfg['precision'])} USD at most.")
    if not interactive:
        return False, "no keyboard to confirm the live AI call (dev.confirm_live_ai), so the AI was not called"
    try:
        answer = ask("        Type yes to make the call: ")
    except EOFError:
        return False, "no answer to the live AI call question, so the AI was not called"
    return answer.strip().lower() == "yes", None if answer.strip().lower() == "yes" else "the live AI call was not confirmed, so the AI was not called"


def analyse_inputs(source, rules, cfg, step, analyse_cached, max_seconds=None, upscale_to=None, tools="auto", segmenter="auto"):
    """Group A for one video: input check, faces and shots, face report, manual override, people, cameras. Used by --mode edit and by tools/eval_inputs.py.
    Returns (video used from here on, input report, faces, shots, face report)."""
    video = source
    report = step("A1 input check", input_check.check, video, max_seconds)
    if upscale_to:
        video, note = step("A1b upscale", input_check.upscale, video, upscale_to, cfg, input_check.media.probe(video))
        report["warnings"].append(note)
    elif report["resolution"]["upscale_recommended"]:
        report["warnings"].append("source is below the target width: --upscale needs realesrgan-ncnn-vulkan")
    faces, shots = step("A2 analyse (faces, shots)", analyse_cached, video, rules, max_seconds)
    faces_report = step("A3 face report", face_report.build, video, faces, shots, rules, cfg, tools)
    near_note = None
    if tools == "auto" and not any(o["source"] == "YOLO-World" for s in faces_report["shots"] for o in s["near_face"]) and near_face.load_detector(cfg) is None:
        near_note = "objects at the face were found with the dark-blob fallback: install ultralytics and run python fetch_model.py yoloworld for the real detector"
    report["warnings"] += [near_note] if near_note else []
    report["manual_override"] = zones.apply(zones.load_for(source), report, faces_report, cfg)  # always wins over the detectors
    who = step("A4 who is in which shot", people.identify, video, shots, cfg)
    if who is None:
        report["warnings"].append("face models are not downloaded (python fetch_model.py yunet sface): people could not be told apart")
    cams = step("A5 same camera (background)", camera.identify, video, shots, faces_report["shots"], cfg, segmenter)
    report["cameras"] = cams
    input_check.add_faces(report, faces, shots, faces_report, who)
    for s, person, cam in zip(faces_report["shots"], report["speakers"]["per_shot_person"] or [None] * len(faces_report["shots"]), cams["per_shot"]):
        s["person"], s["camera"] = person, cam
    input_check.short_shot_zones(report, faces_report, cfg)
    return video, report, faces, shots, faces_report


def run(a, rules, step, analyse_cached, load_ai, load_env, transcribe, Timing):
    cfg = edit_config.load()
    seed, out = out_folder(a)
    out.mkdir(parents=True, exist_ok=True)
    trim = a.trim_pauses or cfg["trim_pauses_default"]

    video, report, faces, shots, faces_report = analyse_inputs(a.video, rules, cfg, step, analyse_cached, a.max_seconds, upscale_to=out if a.upscale else None)
    report.update(seed=seed, trim_pauses=trim)
    write_json(out / "input_report.json", report)
    write_json(out / "face_report.json", faces_report)

    words, language, no_text, text_note = get_words(a, video, faces, report, cfg, step, transcribe, Timing)
    if no_text:  # Part 25: the sound alone
        spans = step("G2 phrases from the sound", fallback.speech_spans, video, cfg, a.max_seconds)
        if not spans:
            raise SystemExit("no speech and no transcript: there is nothing to edit from")
        words, energy = fallback.placeholders(spans, cfg)
    else:
        energy = step("B2 audio energy per word", audio_energy.measure, video, words, cfg, a.max_seconds)
    ai_cfg, ai_note = None, None
    if not a.no_ai and not a.ai_mock and not no_text:  # the AI is the default for --mode edit
        load_env()
        ai_cfg = load_ai()
        if not ai_cfg["enabled"]:
            ai_cfg, ai_note = None, "the AI is switched off in config/ai.json"
        else:
            allowed, ai_note = live_ai_allowed(words, ai_cfg, cfg)
            ai_cfg = ai_cfg if allowed else None
    tags = fallback.tags(energy, cfg) if no_text else step("B3 tagger", tagger.tag, words, energy, tagger.summarise(report, faces_report), ai_cfg, a.ai_mock, language=language, cfg=cfg)
    if text_note:
        tags["warnings"].append(text_note)
    if ai_note:
        tags["warnings"].append(ai_note)
    write_json(out / "energy.json", energy)
    write_json(out / "tags.json", tags)

    # group C: theme and accent from the video, caption groups, timeline.json, render
    all_themes = themes.load_all(cfg)
    seen = step("C1 colours of the video", colour_scan.scan, video, shots, faces_report["shots"], cfg)
    theme_name, ranking, why = colour_scan.choose(seen, all_themes, report["podcast_likely"], seed, cfg)
    theme = all_themes[theme_name]
    fps, frame = rules["frame"]["fps"], (rules["frame"]["width"], rules["frame"]["height"])
    frames = captions.SourceFrames(video)
    masks = edit_frames.Masks.load(video, cfg)
    total = round(report["duration"] * fps)
    context = dict(shots=faces_report["shots"], zones=report["burned_in_text"]["no_caption_zones"], source=(report["width"], report["height"]), frame=frame)
    try:
        # group D: what the camera does (zoom, shake, blur, cutouts), then the captions that keep out of the way of it
        cam = step("D1 camera plan", framing.plan_camera, words, tags, energy, faces, faces_report, report, cfg, seed, fps, frame, total, (lambda x, y: masks.ok(x, y, fps)) if masks else None)
        heads = framing.layout_overlays(cam, theme, theme_name, frame, context, cfg, seed)
        camera = framing.camera_matrix(cam, context["source"], frame, fps)
        quiet = [(e["start_frame"], e["end_frame"]) for e in cam["cutout"] + heads if e.get("headline_block")]
        cap_events, caption_notes = ([], []) if no_text else step("C2 caption groups", captions.build, words, tags, theme, cfg, seed, context, frames, fps, theme_name, camera, quiet)
    finally:
        frames.close()
    plan = cam.pop("plan")
    events = cap_events + cam["zoom"] + cam["shake"] + cam["blur"] + cam["cutout"] + heads
    tl = timeline_mod.build(events, fps, frame, report["duration"], a.video, seed, theme_name, theme, cfg, devanagari=not no_text and captions.is_devanagari(words), source_size=context["source"], camera=cam)
    timeline_mod.save(out / "timeline.json", tl)
    write_json(out / "theme.json", dict(theme=theme_name, why=why, ranking=ranking, scan=seen))
    if not no_text:
        (out / "captions.srt").write_text(captions.srt(cap_events, words, fps, cfg), encoding="utf-8")
    if not a.no_render:
        base, mask = step("D2 framed picture", edit_frames.render, video, tl, out, cfg, masks, rules)
        layer_files = step("C3 render layers", edit_render.layers, tl, out, rules, cfg, mask is not None)
        step("C4 final video", edit_render.final, video, base, mask, layer_files, tl, out / "final.mp4", rules)

    middle = [report_md.fallback_section(tags, spans, cfg)] if no_text else [report_md.tagging_section(tags, words), report_md.caption_section(theme_name, why, ranking, seen, cap_events, caption_notes, words, fps)]
    head = report_md.summary_section(report, faces_report, tl, fps, theme_name, why, plan.notes, tags["warnings"], no_text, cfg)
    report_md.write(out / "report.md", [head, report_md.input_section(report, faces_report)] + middle + [report_md.camera_section(tl, plan.notes, fps)])
    if masks:
        masks.close()
    describe(report, faces_report)
    print(f"        theme: {theme_name} | {why}")
    print(f"        captions: {len(cap_events)} groups, contrast fixes: " + (", ".join(f"{k} x{n}" for k, n in sorted(Counter(e['contrast']['fix'] for e in cap_events).items())) or "none"))
    if no_text:
        print("        note:", cfg["fallback"]["warning"])
    else:
        describe_tags(tags, words)
    print("reports:", out)
    return 0


def get_words(a, video, faces, report, cfg, step, transcribe, Timing):
    """(words, language, no_text, note). no_text = True when there is no transcript and no text to use: Part 25 takes over (words is then None)."""
    note = None
    if a.no_transcript and not a.text:
        return None, None, True, None
    try:
        if a.text:
            spans = fallback.speech_spans(video, cfg, a.max_seconds)
            words = fallback.align(a.text.read_text(encoding="utf-8"), spans, faces.duration, cfg)
            if not words:
                raise SystemExit(f"{a.text.name} has no words")
            return words, a.language, False, cfg["fallback"]["text_warning"]
        if a.timing:
            timing, words_file = Timing.model_validate(read_json(a.timing)), a.timing
        else:
            timing, words_file = step("B1 speech to text", transcribe.load, a.video, a.language, a.new_words)
        words = [w for w in timing.words if w.start < faces.duration]
        if not words:
            raise SystemExit("the timing file has no words inside the video")
        return words, a.language or read_json(words_file).get("language"), False, note
    except SystemExit as e:  # no speech, no speech model, an unusable timing file: still make an edit from the sound
        if a.timing or not report["has_audio"]:
            raise
        print(f"        no transcript ({e}); editing from the sound alone")
        return None, None, True, None


def describe_tags(tags, words):
    print(f"        tags by: {tags['source']} | topic: {tags['topic']} | mood: {tags['overall_mood']}")
    print("        beats:", ", ".join(f"{b['type']} {words[b['start_word']].start:.1f}-{words[b['end_word']].end:.1f}s" for b in tags["beats"]))
    k = tags["key_point"]
    print(f"        key point: {' '.join(w.text for w in words[k['start_word']:k['end_word'] + 1])}")
    for w in tags["warnings"]:
        print("        note:", w)


def describe(report, faces_report):
    r = report
    print(f"        source: {r['width']}x{r['height']}, {r['duration']} s, {r['fps']} fps | aspect: {r['aspect']['action']}")
    if r["loudness"]:
        print(f"        loudness: {r['loudness']['lufs']} LUFS (gain {r['loudness']['gain_db']} dB to reach {r['loudness']['target_lufs']}), range {r['loudness']['lra']} LU")
    if r["noise"]:
        print(f"        noise floor: {r['noise']['noise_floor_db']} dB, denoise: {r['noise']['denoise']}")
    print(f"        existing cuts: {len(r['existing_cuts'])} | people: {r['speakers']['people']} | podcast likely: {r['podcast_likely']}")
    for s in faces_report["shots"]:
        print(f"        shot {s['start']}-{s['end']} s: headroom {s['headroom']}, text_behind lines {s['text_behind_lines']}, near the face: {', '.join(o['label'] + ' (' + o['relation'] + ')' for o in s['near_face']) or 'nothing'}, person {s.get('person')}")
    for w in r["warnings"]:
        print("        warning:", w)
