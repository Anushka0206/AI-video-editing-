"""Renders timeline.json: HyperFrames draws the caption layer (transparent), FFmpeg puts it on the source scaled to the frame.
The renderer reads only timeline.json (and the fonts), so an edited timeline can be rendered again with no AI and no analysis.
Group C draws captions; later groups add their layers here."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import compose, media, render, sound
from .schema import ROOT, _plain, write_json

TEMPLATE = ROOT / "templates" / "edit"


def font_faces(timeline, cfg):
    """@font-face rules: Sans = the variable Latin font, Hindi = one file per weight of the Devanagari font."""
    c = cfg["captions"]["fonts"]
    lo, hi = c["latin_weight_range"]
    css = [f'@font-face {{ font-family:"Sans"; src:url("assets/fonts/{c["latin"]}"); font-weight:{lo} {hi}; }}']
    css += [f'@font-face {{ font-family:"Hindi"; src:url("assets/fonts/{c["devanagari"]}-{name}.ttf"); font-weight:{w}; }}' for w, name in c["devanagari_weights"].items()]
    return "\n".join(css)


def write_project(timeline, folder, cfg, layer="front"):
    project = Path(folder) / f"project_edit_{layer}"
    if project.exists():
        shutil.rmtree(project)
    fonts = project / "assets" / "fonts"
    fonts.mkdir(parents=True)
    shutil.copytree(ROOT / "assets" / "vendor", project / "assets" / "vendor")
    c = cfg["captions"]["fonts"]
    for name in [c["latin"]] + [f"{c['devanagari']}-{n}.ttf" for n in c["devanagari_weights"].values()]:
        shutil.copy(ROOT / "assets" / "fonts" / name, fonts)
    html = (TEMPLATE / "base.html").read_text(encoding="utf-8")
    parts = dict(W=timeline["width"], H=timeline["height"], FPS=timeline["fps"], DURATION=timeline["duration"], FONTS=font_faces(timeline, cfg),
                 CSS=(TEMPLATE / "style.css").read_text(encoding="utf-8"), JS="".join((TEMPLATE / name).read_text(encoding="utf-8") for name in ("captions.js", "graphics.js", "scenes.js")),
                 DATA=json.dumps({k: v for k, v in timeline.items() if k != "face_track"} | {"layer": layer}, ensure_ascii=False, default=_plain).replace("</", "<\\/"))
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: str(parts[m[1]]), html)
    (project / "index.html").write_text(html, encoding="utf-8")
    write_json(project / "meta.json", dict(id="edit", name="edit"))
    return project


def layers(timeline, folder, rules, cfg):
    """HyperFrames layers: front = captions, headlines, pop-ins; back = cutout backgrounds and headlines behind the person; scene = cutaway scenes. Only the layers the timeline needs."""
    r = cfg["edit_render"]
    out = {}
    has = {e["type"] for e in timeline["events"]}
    for name in (("back",) if "cutout" in has else ()) + (("scene",) if "scene" in has else ()) + ("front",):
        project = write_project(timeline, folder, cfg, name)
        out[name] = Path(folder) / f"layer_{name}.webm"
        render.render(project, out[name], {**rules, "render": {**rules["render"], "quality": r["layer_quality"]}}, r["workers"])
    return out


def final(video, base, mask, layer_files, timeline, out, rules):
    """The framed picture (base.mp4), the person over the back layer (mask.mp4), the front layer, the source's own audio; then mix_audio() adds the sound design."""
    composed = compose_video(video, base, mask, layer_files, timeline, Path(out).with_name(Path(out).stem + "_nomix" + Path(out).suffix), rules)
    mix_audio(composed, out, timeline, rules)
    return out


def mix_audio(composed, out, timeline, rules=None):
    """Group I: sfx_hook events + the music bed (ducked under speech) + loudness. Reads only timeline.json and the composed video's audio. Returns the numbers for the report."""
    return sound.mix_audio(composed, out, timeline, rules)


def compose_video(video, base, mask, layer_files, timeline, out, rules):
    cfg, info = rules["export"], media.probe(video)
    files = dict(layer_files)
    if mask:
        files["mask"] = mask
    graph = compose.filter_graph(files) + f",scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"
    fps = timeline["fps"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(base)] + compose.layer_inputs(files) + ["-i", str(video), "-filter_complex", graph, "-map", "[v]", "-map", f"{len(files) + 1}:a:0?",
           "-t", str(timeline["duration"]), "-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]), "-maxrate", cfg["maxrate"], "-bufsize", cfg["bufsize"],
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-r", str(fps)]
    cmd += ["-c:a", "copy"] if info["audio"] and info["audio"]["codec_name"] == "aac" else ["-c:a", "aac", "-b:a", cfg["audio_bitrate"]]
    media.run(cmd + ["-movflags", "+faststart", str(out)])
    return out


def still(video, seconds, out, width=None):
    """One frame of a finished video as a PNG."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{seconds:.3f}", "-i", str(video), "-frames:v", "1"] + (["-vf", f"scale={width}:-2"] if width else []) + [str(out)]
    media.run(cmd)
    return out


def preview(video, out, width, height):
    """A small copy of a finished video for choosing between variants."""
    media.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", f"scale={width}:{height}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-c:a", "copy", str(out)])
    return out
