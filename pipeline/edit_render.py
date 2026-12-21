"""Renders timeline.json: HyperFrames draws the caption layer (transparent), FFmpeg puts it on the source scaled to the frame.
The renderer reads only timeline.json (and the fonts), so an edited timeline can be rendered again with no AI and no analysis.
Group C draws captions; later groups add their layers here."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import media, render
from .schema import ROOT, write_json

TEMPLATE = ROOT / "templates" / "edit"


def font_faces(timeline, cfg):
    """@font-face rules: Sans = the variable Latin font, Hindi = one file per weight of the Devanagari font."""
    c = cfg["captions"]["fonts"]
    lo, hi = c["latin_weight_range"]
    css = [f'@font-face {{ font-family:"Sans"; src:url("assets/fonts/{c["latin"]}"); font-weight:{lo} {hi}; }}']
    css += [f'@font-face {{ font-family:"Hindi"; src:url("assets/fonts/{c["devanagari"]}-{name}.ttf"); font-weight:{w}; }}' for w, name in c["devanagari_weights"].items()]
    return "\n".join(css)


def write_project(timeline, folder, cfg):
    project = Path(folder) / "project_edit"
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
                 CSS=(TEMPLATE / "style.css").read_text(encoding="utf-8"), JS=(TEMPLATE / "captions.js").read_text(encoding="utf-8"),
                 DATA=json.dumps(timeline, ensure_ascii=False).replace("</", "<\\/"))
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: str(parts[m[1]]), html)
    (project / "index.html").write_text(html, encoding="utf-8")
    write_json(project / "meta.json", dict(id="edit", name="edit"))
    return project


def caption_layer(timeline, folder, rules, cfg):
    project = write_project(timeline, folder, cfg)
    out = Path(folder) / "captions_layer.webm"
    r = cfg["edit_render"]
    render.render(project, out, {**rules, "render": {**rules["render"], "quality": r["layer_quality"]}}, r["workers"])
    return out


def final(video, layer, timeline, out, rules):
    """The source scaled to cover the frame, the caption layer on top, the source's own audio."""
    cfg, info = rules["export"], media.probe(video)
    W, H, fps = timeline["width"], timeline["height"], timeline["fps"]
    graph = (f"[0:v]fps={fps},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,format=gbrp[base];"
             f"[1:v]setpts=PTS-STARTPTS[front];[base][front]overlay=format=gbrp:eof_action=pass,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-c:v", "libvpx-vp9", "-i", str(layer), "-filter_complex", graph, "-map", "[v]", "-map", "0:a:0?",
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
