"""Run the whole pipeline for one clip.
  python run.py --video samples/clip.mp4 --timing samples/timing.json --style finance --seed 101
  python run.py ... --no-ai                 rule book only
  python run.py ... --ai-mock answer.json   test the AI stage without calling the API
  python run.py ... --back hook_title --stills       title behind the person, 3 test frames only
  python run.py --video ... --encode output/<run>    finish the video after --stills
  python run.py --video ... --from-plan output/<run>/plan.json     rebuild a video exactly
Edit mode (the rulebook in EDITING_RULES.md, built in groups; groups built so far: A input check + face report, B tagger):
  python run.py --mode edit --video samples/clip.mp4 --seed 1 [--trim-pauses] [--upscale]
  python run.py --mode edit ... --no-ai | --ai-mock tests/data/clip_tags.json     without an AI call
Scene mode (full-screen type, phone, blur and zoom, cut by the AI):
  python run.py --mode scenes --video samples/my.mp4                the words are taken from the video itself
  python run.py --mode scenes --video samples/clip.mp4 --timing samples/timing.json
  python run.py --mode scenes ... --plan-only                       show the scenes, render nothing
  python run.py --mode scenes ... --scenes-file output/<run>/scenes.json   render a saved or edited cut, no AI call
"""
import argparse
import hashlib
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pipeline import ai_director, analyse, compose, edit_mode, fill_templates, make_plan, qc, render, rulebook, scene_theme, scene_video, schema, segment, transcribe
from pipeline.schema import ROOT, read_json, write_json


def step(name, fn, *args, **kw):
    t = time.perf_counter()
    print(f"[ ... ] {name}, please wait", end="\r", flush=True)
    result = fn(*args, **kw)
    print(f"[{time.perf_counter() - t:5.1f}s] {name}             ")
    return result


def analyse_cached(video, rules, max_seconds):
    """Faces and shots are the same for every style and seed, so they are kept until the clip or the rules change."""
    st = video.stat()
    key = hashlib.sha1(f"{video.resolve()}|{st.st_size}|{st.st_mtime_ns}|{rules['face']}|{rules['shots']}|{rules['frame']}|{max_seconds}".encode()).hexdigest()[:12]
    folder = ROOT / "output" / "_analysis" / f"{video.stem}_{key}"
    f, s = folder / "faces.json", folder / "shots.json"
    if f.exists() and s.exists():
        return schema.Faces.model_validate(read_json(f)), schema.Shots.model_validate(read_json(s))
    folder.mkdir(parents=True, exist_ok=True)
    duration = min(analyse.media.probe(video)["duration"], max_seconds or 1e9)
    with ThreadPoolExecutor() as pool:
        faces, shots = pool.submit(analyse.detect_faces, video, rules, max_seconds), pool.submit(analyse.detect_shots, video, rules, duration, folder / "key_frames")
        faces, shots = faces.result(), shots.result()
    shots.shots[-1].end = faces.duration
    write_json(f, faces)
    write_json(s, shots)
    return faces, shots


def choose_seed(profile, rules):
    """No --seed: pick one whose look differs from the last few videos."""
    history = ROOT / "output" / "history.json"
    recent = read_json(history)[-rules["variety"]["remember_last"]:] if history.exists() else []
    for _ in range(200):
        seed = random.SystemRandom().randrange(1, 1_000_000)
        look = make_plan.combo(make_plan.pick_style(profile, seed))
        # the colour set must also differ from the previous video when there is a choice
        if look not in recent and (not recent or look[:2] != recent[-1][:2]):
            break
    return seed


def remember(style):
    path = ROOT / "output" / "history.json"
    write_json(path, (read_json(path) if path.exists() else [])[-50:] + [make_plan.combo(style)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--timing", type=Path)
    ap.add_argument("--mode", choices=["graphics", "scenes", "edit"], default="graphics", help="scenes: the AI cuts the whole talk into designed scenes; edit: the rulebook engine (EDITING_RULES.md)")
    ap.add_argument("--language", help="spoken language for speech-to-text, for example hi or en; detected when left out")
    ap.add_argument("--new-words", action="store_true", help="listen to the video again and replace its saved .words.json")
    ap.add_argument("--theme", choices=sorted(scene_theme.themes()), help="colour theme for scene mode; the AI chooses when left out")
    ap.add_argument("--scenes-file", type=Path, help="scenes.json of an earlier run (scene mode)")
    ap.add_argument("--style", choices=schema.list_styles(), default="finance")
    ap.add_argument("--seed", type=int, help="leave out for a new look each time")
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--ai-mock", type=Path)
    ap.add_argument("--lut", type=Path, help=".cube file")
    ap.add_argument("--max-seconds", type=float, help="only the first part of the clip, for quick tests")
    ap.add_argument("--from-plan", type=Path, help="plan.json or editorial_plan.json with its sibling plan.json")
    ap.add_argument("--plan-only", action="store_true", help="stop after plan.json")
    ap.add_argument("--back", nargs="+", default=[], choices=[k for k in schema.KINDS if k != "transition"], help="graphics to put behind the person")
    ap.add_argument("--mask-model", choices=["birefnet", "modnet", "mediapipe"], help="person cutout; birefnet is cleanest but about 30x slower than modnet on a CPU")
    ap.add_argument("--stills", action="store_true", help="save 3 finished frames instead of encoding the video")
    ap.add_argument("--encode", type=Path, help="run folder made with --stills")
    ap.add_argument("--variants", type=int, default=0, help="edit mode: K different directions with one AI call; writes preview_1..K.mp4 (540x960)")
    ap.add_argument("--direction", help="edit mode: use this direction from scene_kit/directions.json (an explicit --seed repeats a run exactly)")
    ap.add_argument("--trim-pauses", action="store_true", help="edit mode: cut long pauses (also on when trim_pauses_default is true in config/rules.yaml)")
    ap.add_argument("--no-sound", action="store_true", help="edit mode: no sfx and no music bed; the voice only")
    ap.add_argument("--no-transcript", action="store_true", help="edit mode: skip speech to text and edit from the sound alone (Part 25; no captions)")
    ap.add_argument("--text", type=Path, help="edit mode: an .srt or plain text for the captions, placed on the sound of the voice (use with a failed or skipped transcript)")
    ap.add_argument("--no-render", action="store_true", help="edit mode: write timeline.json and the reports but do not render final.mp4")
    ap.add_argument("--upscale", action="store_true", help="edit mode: upscale a low-resolution source with realesrgan-ncnn-vulkan, if installed")
    a = ap.parse_args()
    for f in (a.video, a.text, a.timing, a.ai_mock, a.lut, a.from_plan, a.encode, a.scenes_file):
        if f and not f.exists():
            ap.error(f"file not found: {f}")

    if a.scenes_file and a.mode != "scenes":
        ap.error("--scenes-file needs --mode scenes")
    if a.mode == "scenes" and (a.lut or a.from_plan or a.encode or a.stills or a.back or a.mask_model):
        ap.error("--mode scenes works without --lut, --from-plan, --encode, --stills, --back and --mask-model")

    if a.mode == "edit":  # the input check runs first, before any transcription
        if a.scenes_file or a.lut or a.from_plan or a.encode or a.stills or a.back:
            ap.error("--mode edit does not use --scenes-file, --lut, --from-plan, --encode, --stills or --back")
        return edit_mode.run(a, schema.load_rules(), step, analyse_cached, schema.load_ai, schema.load_env, transcribe, schema.Timing)
    if a.timing:
        wrong = transcribe.mismatch(read_json(a.timing), a.video)
        if wrong:
            ap.error(f"{a.timing} does not belong to {a.video}: {wrong}. Leave out --timing and the words are taken from the video itself.")
    elif not (a.from_plan or a.encode):
        timing, a.timing = step("1 speech to text", transcribe.load, a.video, a.language, a.new_words)
        print(f"        words: {a.timing} (correct mistakes there and run again)")
        print("       ", " ".join(w.text for w in timing.words))

    rules = schema.load_rules()
    if a.mode == "scenes":
        return scene_video.run(a, rules, step, analyse_cached, schema.load_ai, schema.load_env, schema.Timing)
    if a.encode:
        out = a.encode.resolve()
        plan, faces = schema.Plan.model_validate(read_json(out / "plan.json")), schema.Faces.model_validate(read_json(out / "faces.json"))
        return finish(a, plan, faces, read_json(out / "layout.json"), rules, out, save_look=True)
    editorial = None
    if a.from_plan:
        raw = read_json(a.from_plan)
        if raw.get("render_plan") == "plan.json":
            editorial = schema.EditorialPlan.model_validate(raw)
            raw = read_json(a.from_plan.with_name(editorial.render_plan))
        plan = schema.Plan.model_validate(raw)
        if editorial:
            if (editorial.seed, editorial.duration, editorial.fps, editorial.source) != (plan.seed, plan.duration, plan.fps, plan.choices.source):
                ap.error("editorial plan and sibling render plan are from different runs")
            scene_ids = {d.event.id for d in editorial.decisions if isinstance(d.event, schema.SceneCue) and d.status == "applied"}
            if scene_ids != {s.id for s in plan.scenes}:
                ap.error("editorial scene decisions and sibling render plan do not match")
            if any(d.status == "pending" for d in editorial.decisions) and not a.timing:
                ap.error("--timing is needed to compile pending Phase 1 scenes")
        a.max_seconds = plan.duration
        # a plan made from the full clip must not be cut by rounding
        if plan.duration >= analyse.media.probe(a.video)["duration"] - 0.1:
            a.max_seconds = None
    else:
        profile = schema.load_style(a.style)
        timing = schema.Timing.model_validate(read_json(a.timing))
    faces, shots = step("2 analyse (faces, shots)", analyse_cached, a.video, rules, a.max_seconds)

    if a.from_plan:
        out = ROOT / "output" / f"{a.from_plan.resolve().parent.name}_rebuild"
        out.mkdir(parents=True, exist_ok=True)
        if editorial:
            if any(d.status == "pending" for d in editorial.decisions):
                timing = schema.Timing.model_validate(read_json(a.timing))
                plan = step("4 compile saved scenes", make_plan.compile_scenes, plan, editorial, timing, faces, rules)
            write_json(out / "editorial_plan.json", editorial)
    else:
        seed = a.seed if a.seed is not None else choose_seed(profile, rules)
        out = ROOT / "output" / f"{a.video.stem}_{a.style}_{seed}"
        out.mkdir(parents=True, exist_ok=True)
        cands = step("3 rule book", rulebook.find_candidates, timing, shots, rules, schema.load_keywords(), faces.duration)
        cfg = {} if a.no_ai else schema.load_ai()
        if a.no_ai or (not cfg["enabled"] and not a.ai_mock):
            choices = schema.Choices(warnings=["Rulebook selected by --no-ai" if a.no_ai else "AI disabled in config/ai.json"])
        else:
            if not a.ai_mock:
                schema.load_env()
            choices = step("3 AI director", ai_director.decide, cands, shots, profile, rules, cfg, a.ai_mock)
        if choices.source=="rulebook":
            print("WARNING: rulebook fallback:", *choices.warnings)
        plan, editorial = step("4 plan + style", make_plan.build_editorial, timing, faces, shots, cands, choices, rules, profile, seed, back=a.back)
        for name, model in (("candidates", cands), ("choices", choices), ("editorial_plan", editorial)):
            write_json(out / f"{name}.json", model)
    for name, model in (("faces", faces), ("shots", shots), ("plan", plan)):
        write_json(out / f"{name}.json", model)
    print(f"        seed {plan.seed} | {plan.style.profile}/{plan.style.colour_set} | {plan.style.animation} | {plan.style.layout} | decisions: {plan.choices.source}")
    for it in plan.items:
        print(f"        {it.start:5.1f}-{it.end:4.1f}s  {it.kind}/{it.template}  {it.position} zone{', behind the person' if it.layer == 'back' else ''}")
    for scene in plan.scenes:
        print(f"        {scene.start_frame / plan.fps:5.1f}-{scene.end_frame / plan.fps:4.1f}s  {scene.template}")
    for w in plan.warnings:
        print("        note:", w)
    if a.plan_only:
        print("plan:", out / "plan.json")
        return 0

    projects, layout = step("5 templates", fill_templates.fill_layers, plan, out, rules)
    write_json(out / "layout.json", layout)
    step(f"6 render layers: {', '.join(projects)} (HyperFrames)", render.render_layers, projects, out, rules)
    if "back" in projects:
        step("6 person mask", segment.make_mask, a.video, plan, out / "mask.mp4", rules, faces, a.mask_model)
    if a.stills:
        shown = next((i for i in plan.items if i.layer == "back"), plan.items[0] if plan.items else None)
        s, e = (shown.start, shown.end) if shown else (0, plan.duration)
        times = [(scene.start_frame + scene.end_frame) / (2 * plan.fps) for scene in plan.scenes[:3]]
        times += [s + (e - s) * k for k in (0.3, 0.55, 0.8)][:3 - len(times)]
        paths = step("7 stills", compose.stills, a.video, plan, find_layers(out, plan), times, out, rules, a.lut)
        print("\nLook at:", *paths, sep="\n  ")
        print(f"Happy with them? Finish the same video with:\n  --video {a.video} --encode {out.relative_to(ROOT)}" + (f" --lut {a.lut}" if a.lut else ""))
        return 0
    return finish(a, plan, faces, layout, rules, out, save_look=not a.from_plan)


def find_layers(out, plan):
    names = dict(front="graphics_front.webm")
    if plan.scenes:
        names["scene"] = "graphics_scene.webm"
    if any(i.layer == "back" for i in plan.items):
        names = dict(back="graphics_back.webm", mask="mask.mp4", **names)
    missing = [f for f in names.values() if not (out / f).exists()]
    if missing:
        raise SystemExit(f"{out} has no {', '.join(missing)}: run it with --stills first")
    return {k: out / f for k, f in names.items()}


def finish(a, plan, faces, layout, rules, out, save_look):
    layers, final = find_layers(out, plan), out / "final.mp4"
    step("7 compose", compose.compose, a.video, plan, layers, final, rules, a.lut)
    report = step("8 QC", qc.run, final, a.video, layers, plan, faces, layout, rules, out / "qc_sheet.jpg")
    write_json(out / "qc.json", report)
    if save_look and report.passed:
        remember(plan.style)
    print("\nQC:", "PASSED, now watch the video once yourself" if report.passed else "FAILED")
    for warning in report.warnings: print("WARNING:", warning)
    for f in report.failures:
        print("  -", f)
    print("video:", final, "\nsheet:", out / "qc_sheet.jpg")
    return 0 if report.passed else 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
