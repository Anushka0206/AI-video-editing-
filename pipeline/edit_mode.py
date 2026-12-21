"""run.py --mode edit. Built group by group from EDITING_RULES.md.

Group A (done): input check (Part 18) -> faces and shots -> face report (Part 19).
Later groups add: tagger (B), colour and captions (C), zoom / cutout / blur (D), scenes and transitions (E), pacing (F), QC and timeline (G).
"""
from . import edit_config, face_report, input_check, people, report as report_md
from .schema import ROOT, read_json, write_json


def out_folder(a):
    seed = a.seed if a.seed is not None else edit_config.load()["seed_default"]
    folder = ROOT / "output" / f"{a.video.stem}_edit_{seed}"
    return seed, folder


def run(a, rules, step, analyse_cached):
    cfg = edit_config.load()
    seed, out = out_folder(a)
    out.mkdir(parents=True, exist_ok=True)
    trim = a.trim_pauses or cfg["trim_pauses_default"]

    video = a.video
    report = step("A1 input check", input_check.check, video, a.max_seconds)
    if a.upscale:
        video, note = step("A1b upscale", input_check.upscale, video, out, cfg, input_check.media.probe(video))
        report["warnings"].append(note)
    elif report["resolution"]["upscale_recommended"]:
        report["warnings"].append("source is below the target width: --upscale needs realesrgan-ncnn-vulkan")
    faces, shots = step("A2 analyse (faces, shots)", analyse_cached, video, rules, a.max_seconds)
    faces_report = step("A3 face report", face_report.build, video, faces, shots, rules, cfg)
    who = step("A4 who is in which shot", people.identify, video, shots, cfg)
    if who is None:
        report["warnings"].append("face models are not downloaded (python fetch_model.py yunet sface): people could not be told apart")
    input_check.add_faces(report, faces, shots, faces_report, who)
    for s, person in zip(faces_report["shots"], report["speakers"]["per_shot_person"] or [None] * len(faces_report["shots"])):
        s["person"] = person
    report.update(seed=seed, trim_pauses=trim)
    write_json(out / "input_report.json", report)
    write_json(out / "face_report.json", faces_report)
    report_md.write(out / "report.md", [report_md.input_section(report, faces_report)])
    describe(report, faces_report)
    print("reports:", out)
    return 0


def describe(report, faces_report):
    r = report
    print(f"        source: {r['width']}x{r['height']}, {r['duration']} s, {r['fps']} fps | aspect: {r['aspect']['action']}")
    if r["loudness"]:
        print(f"        loudness: {r['loudness']['lufs']} LUFS (gain {r['loudness']['gain_db']} dB to reach {r['loudness']['target_lufs']}), range {r['loudness']['lra']} LU")
    if r["noise"]:
        print(f"        noise floor: {r['noise']['noise_floor_db']} dB, denoise: {r['noise']['denoise']}")
    print(f"        existing cuts: {len(r['existing_cuts'])} | people: {r['speakers']['people']} | podcast likely: {r['podcast_likely']}")
    for s in faces_report["shots"]:
        print(f"        shot {s['start']}-{s['end']} s: headroom {s['headroom']}, text_behind lines {s['text_behind_lines']}, occluders {len(s['occluders'])}, person {s.get('person')}")
    for w in r["warnings"]:
        print("        warning:", w)
