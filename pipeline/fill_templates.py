"""Stage 5: plan.json + templates/ -> a HyperFrames project that draws only graphics and captions on a transparent canvas.
Text is measured here with the real font files, so it always fits its card."""
import json
import re
import shutil
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from . import geom
from .schema import ROOT, write_json

TEMPLATE_DIRS = ("stat_card", "icon_pop", "hook_title", "list_card", "captions")
WEIGHT_NAMES = {500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold"}
DEVANAGARI = re.compile(r"([\u0900-\u097F\u200C\u200D\uA8E0-\uA8FF\u20B9]+)")


@lru_cache(None)
def font(family, weight):
    return ImageFont.truetype(str(ROOT / "assets" / "fonts" / f"{family}-{WEIGHT_NAMES[weight]}.ttf"), 200)


def text_width(text, fonts):
    """Width at font size 1."""
    total = 0
    for k, part in enumerate(DEVANAGARI.split(text)):
        if part:
            f = font(fonts["devanagari"], fonts["devanagari_weight"]) if k % 2 else font(fonts["latin"], fonts["latin_weight"])
            total += f.getlength(part) / 200
    return total


def fit(lines, fonts, max_width, max_px):
    widest = max((text_width(x, fonts) for x in lines if x), default=0)
    return round(min(max_px, max_width / (widest * 1.02)) if widest else max_px, 1)


def icon_file(source, name):
    f = ROOT / "assets" / ("icons" if source == "tabler" else "lottie") / (f"{name}.svg" if source == "tabler" else f"{name}.json")
    return f if f.exists() else None


# Usable text width as a share of the card, and the largest font as a share of the card height, per template.
NUMBER_W = dict(panel_bar=0.86, split_accent=0.44, ring=0.62, bold_line=0.96)
LABEL_W = dict(panel_bar=0.86, split_accent=0.40, ring=0.62, bold_line=0.86)


def layout_item(it, style, rules):
    """Add font sizes (px) and the final strings to one item."""
    w, h, fonts, d = it.box[2] - it.box[0], it.box[3] - it.box[1], style.fonts, dict(it.data)
    if it.kind == "stat_card":
        # qualifiers are drawn at 45% of the number size
        small = " ".join(x for x in (d["before"], d["after"]) if x)
        units = text_width(d["number"] + d["suffix"], fonts) + 0.45 * text_width(small, fonts) + 0.16 * bool(d["before"]) + 0.16 * bool(d["after"])
        tall = {"bold_line": 0.62, "split_accent": 0.50}.get(it.template, 0.52 if d["label"] else 0.62)
        if it.template == "panel_bar" and d["percent"] is not None:
            tall -= 0.08  # room for the progress bar
        d["number_px"] = round(min(h * tall, w * NUMBER_W[it.template] / (units * 1.03)), 1)
        lines = [d["label"]]
        if it.template == "split_accent" and " " in d["label"]:  # narrow side panel: use two lines
            words = d["label"].split()
            lines = list(min(((" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))),
                             key=lambda p: max(text_width(x, fonts) for x in p)))
        d["label_lines"], d["label_px"] = lines, fit(lines, fonts, w * LABEL_W[it.template], h * 0.2)
        sizes = [d["number_px"]] + [0.45 * d["number_px"]] * bool(small) + [d["label_px"]] * bool(d["label"])
    elif it.kind in ("hook_title","keyword_text") or it.kind=="icon_pop" and "lines" in d:
        card=it.kind=="icon_pop"
        cfg=rules["text"]
        limit=cfg["label_max" if card else "title_max"]
        available=w-222 if card else w*.94
        natural=available/(max(text_width(line,fonts) for line in d["lines"])+.01)
        d["px"]=round(min(limit,h*.91/len(d["lines"]),max(natural,cfg["label_min" if card else "title_min"])),1)
        d["squish"]=min(1.,natural/d["px"])
        sizes=[d["px"] if d["squish"]>=.65 else 0]
    elif it.kind == "list_card":
        d["marker_px"] = round(h * 0.42 / max(1, len(d["marker"]) / 2), 1)
        d["px"] = fit(d["lines"], fonts, w * 0.66, h * (0.27 if len(d["lines"]) > 1 else 0.34))
        sizes = [d["px"], d["marker_px"]]
    else:
        d["px"] = fit([d["word"]], fonts, w * 0.8, h * 0.17)
        sizes = [d["px"]] if it.template == "tag" else []
    d["min_px"] = round(min(sizes), 1) if sizes else None
    return d


def layout_caption(cap, style, rules):
    """One line if it fits, else the most even two lines."""
    cfg, words = rules["captions"], [w.text for w in cap.words]
    gap = 0.28
    width = lambda ws: sum(text_width(x, style.fonts) for x in ws) + gap * (len(ws) - 1)
    best = [len(words)]
    if width(words) * cfg["font_px"] > cfg["max_width_px"] and len(words) > 1:
        i = min(range(1, len(words)), key=lambda i: max(width(words[:i]), width(words[i:])))
        best = [i, len(words) - i]
    rows, at = [], 0
    for n in best:
        rows.append(words[at:at + n])
        at += n
    px = min(cfg["font_px"], cfg["max_width_px"] / (max(width(r) for r in rows) * 1.06))
    return dict(box=cap.box,scale_x=min(1.,px/cfg["min_px"]),start=cap.start, end=cap.end, words=[w.model_dump() for w in cap.words], rows=best, px=max(cfg["min_px"],round(px, 1)))


def font_face(fonts):
    css = []
    for key, ranges in (("latin", "U+0000-08FF,U+0980-200B,U+200E-20B8,U+20BA-A8DF,U+A900-FFFF"), ("devanagari", "U+0900-097F,U+200C-200D,U+20B9,U+A8E0-A8FF")):
        name = f"{fonts[key]}-{WEIGHT_NAMES[fonts[key + '_weight']]}.ttf"
        css.append(f'@font-face {{ font-family:"Title"; font-weight:700; font-display:block; src:url("assets/fonts/{name}") format("truetype"); unicode-range:{ranges}; }}')
    return "\n".join(css)


def fill_layers(plan, folder, rules):
    """Build only the layers used by the plan."""
    layers = ["front"] + ["back"] * any(i.layer == "back" for i in plan.items)
    if plan.scenes:
        layers.append("scene")
    projects = {n: folder / f"project_{n}" for n in layers}
    layouts = [fill(plan, projects[n], rules, n) for n in layers]
    return projects, dict(items=[i for x in layouts for i in x["items"]], captions_min_px=layouts[0]["captions_min_px"])


def fill(plan, project, rules, layer="front"):
    """Write the project folder of one layer and return the layout (font sizes) for QC."""
    project = Path(project)
    if project.exists():
        shutil.rmtree(project)
    (project / "assets" / "fonts").mkdir(parents=True)
    shutil.copytree(ROOT / "assets" / "vendor", project / "assets" / "vendor")
    for key in ("latin", "devanagari"):
        name = f"{plan.style.fonts[key]}-{WEIGHT_NAMES[plan.style.fonts[key + '_weight']]}.ttf"
        shutil.copy(ROOT / "assets" / "fonts" / name, project / "assets" / "fonts" / name)

    items, icons = [], {}
    for it in (i for i in plan.items if i.layer == layer):
        items.append(dict(it.model_dump(), data=layout_item(it, plan.style, rules)))
        if it.kind == "icon_pop":
            name = it.data["icon"]
            f = icon_file(plan.style.icon_source, name)
            if not f:
                raise FileNotFoundError(f"icon {name!r} is missing for source {plan.style.icon_source!r} (assets/)")
            text = f.read_text(encoding="utf-8")
            icons[name] = dict(type="lottie", data=json.loads(text)) if f.suffix == ".json" else dict(type="svg", markup=text)
    captions = [layout_caption(c, plan.style, rules) for c in plan.captions] if layer == "front" else []
    scenes = plan.scenes if layer == "scene" else []
    duration = plan.duration
    scene_hosts = []
    if scenes:
        duration = min(plan.duration, (scenes[-1].end_frame + 3) / plan.fps)
        for scene in scenes:
            start, span = scene.start_frame / plan.fps, (scene.end_frame - scene.start_frame) / plan.fps
            scene_hosts.append(f'<div id="scene-{scene.id}" class="clip scene-host" data-track-index="0" '
                               f'data-track-kind="graphics" data-start="{start}" data-duration="{span}"></div>')
    elif layer == "back":
        duration = round(min(plan.duration, max(i["end"] for i in items) + 0.1), 3)
    data = dict(style=plan.style.model_dump(), duration=duration, items=items, captions=captions,
                captions_box=geom.zone(rules, "captions"), icons=icons, fps=plan.fps, scenes=[s.model_dump() for s in scenes])

    read = lambda p: (ROOT / "templates" / p).read_text(encoding="utf-8")
    dirs = (*TEMPLATE_DIRS, "scene") if scenes else TEMPLATE_DIRS
    parts = dict(FONTS=font_face(plan.style.fonts), CSS="\n".join(read(f"{d}/style.css") for d in dirs),
                 JS="\n".join(read(f"{d}/build.js") for d in dirs), SCENE_HOSTS="\n".join(scene_hosts),
                 # "</" inside a spoken word must not close the script tag
                 DATA=json.dumps(data, ensure_ascii=False).replace("</", "<\\/"),
                 DURATION=duration, FPS=plan.fps, W=plan.width, H=plan.height)
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: str(parts[m[1]]), read("base.html"))
    (project / "index.html").write_text(html, encoding="utf-8")
    write_json(project / "meta.json", dict(id="graphics", name="graphics"))
    measured = [dict(id=i["id"], min_px=i["data"]["min_px"]) for i in items]
    measured += [dict(id=f"scene:{scene.id}", min_px=scene.font_px) for scene in scenes]
    return dict(items=measured, captions_min_px=min((c["px"] for c in captions), default=None))
