"""Scene mode, picture: scene cut -> typeset words, camera and transitions -> graphics (HyperFrames) + speaker (OpenCV) -> final.mp4 + QC."""
import json
import math
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import islice
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import ImageFont

from . import compose, media, qc, render, scene_director, scene_library, scene_theme, scene_visuals
from .fill_templates import DEVANAGARI
from .rulebook import CLAUSE_END, SENTENCE_END, norm
from .schema import ROOT, QCReport, read_json, write_json

KIT = scene_director.KIT
MAX_W = 900
# preferred size, smallest size, letter spacing (em), line height (em), font, weight
STYLE = dict(small=(66, 48, -.03, 1.2, "sans", 600), big=(158, 92, -.055, 1.0, "sans", 800), serif=(184, 104, -.035, 1.0, "serif", None), pill=(166, 96, -.03, 1.42, "serif", None))
ZOOM = dict(punch=.16, close_up=.32, pull_back=0.0)


# ---------- type ----------
@lru_cache(None)
def font(name, weight):
    f = ImageFont.truetype(str(ROOT / "assets" / "fonts" / name), 200)
    if weight:
        try:
            f.set_variation_by_axes([weight])
        except OSError:
            pass  # not a variable font
    return f


def width(text, style, brand):
    """Width in em, words .24 em apart as in base.html."""
    if " " in text:
        parts = text.split(" ")
        return sum(width(p, style, brand) for p in parts) + .24 * (len(parts) - 1)
    _, _, space, _, family, weight = STYLE[style]
    total = 0
    for k, part in enumerate(DEVANAGARI.split(text)):
        if part:
            total += font(brand["hindi"], None).getlength(part) / 200 if k % 2 else font(brand[family], weight).getlength(part) / 200
    return total + space * len(text)


def make_lines(idx, words, style_of, brand):
    """Neighbouring words with the same style share a line; a line that is too wide is divided."""
    runs = []
    for i in idx:
        key = style_of.get(i, ("small", None))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(i)
        else:
            runs.append((key, [i]))
    lines = []
    for (style, _), run in runs:
        preferred, smallest, *_ = STYLE[style]
        limit = MAX_W - (116 if style == "pill" else 0)
        em = lambda part: width(" ".join(show(words[i].text) for i in part), style, brand)
        rows = [run]
        while any(em(r) * (preferred if style == "small" else smallest * 1.25) > limit * (.62 if style == "small" and len(r) > 5 else 1) and len(r) > 1 for r in rows) and len(rows) < len(run):
            count = len(rows) + 1
            cuts = [round(k * len(run) / count) for k in range(count + 1)]
            rows = [run[a:b] for a, b in zip(cuts, cuts[1:]) if b > a]
        px = min(preferred, *(limit / max(.01, em(r)) for r in rows))
        lines += [dict(style=style, accent=style == "serif", px=round(px, 1), idx=r) for r in rows]
    return lines


def show(text):
    return text.strip(" .,;:…") or text


def tall(lines):
    return sum(l["px"] * STYLE[l["style"]][3] + 18 for l in lines)


def make_groups(first, last, scene, words, band, brand, skip=None):
    """Words that are on screen together. Every word of the scene is in exactly one group."""
    style_of = {i: (e.style, n) for n, e in enumerate(scene.emphasis) for i in range(e.first, e.last + 1)}
    room = band[1] - band[0]
    chunks, cur = [], []
    for i in range(first, last + 1):
        if i != skip:  # a rolling number replaces its word
            cur.append(i)
        if not cur:
            continue
        inside = i < last and i in style_of and style_of.get(i + 1) == style_of[i]  # never break inside an emphasis
        pause = i < last and words[i + 1].start - words[i].end > .45
        if i == last or (not inside and (SENTENCE_END.search(words[i].text) or pause or (CLAUSE_END.search(words[i].text) and len(cur) >= 3))):
            chunks.append(cur)
            cur = []

    def fits(idx):
        lines = make_lines(idx, words, style_of, brand)
        return tall(lines) <= room and len(lines) <= 5 and len(idx) <= 10 and sum(l["style"] != "small" for l in lines) <= 3

    def split(idx):
        if len(idx) == 1 or fits(idx):
            return [idx]
        cuts = [k for k in range(1, len(idx)) if not (idx[k] in style_of and style_of.get(idx[k - 1]) == style_of[idx[k]])] or list(range(1, len(idx)))
        after_hero = lambda k: idx[k - 1] in style_of
        k = min(cuts, key=lambda k: abs(k - len(idx) / 2) - (1.5 if after_hero(k) else 0))
        return split(idx[:k]) + split(idx[k:])

    parts = [p for c in chunks for p in split(c)]
    # a flash of a word or two is hard to read: join it to a neighbour when there is room
    i = 0
    while i < len(parts):
        nxt = words[parts[i][-1] + 1].start if parts[i][-1] + 1 < len(words) else words[parts[i][-1]].end + .5
        if len(parts) > 1 and nxt - words[parts[i][0]].start < .65:
            for a, b in ((i, i + 1), (i - 1, i)):
                if 0 <= a and b < len(parts) and fits(parts[a] + parts[b]):
                    parts[a:b + 1] = [parts[a] + parts[b]]
                    i = max(0, a - 1)
                    break
            else:
                i += 1
            continue
        i += 1
    # a group with only small words looks empty: its longest meaningful word becomes big
    for p in parts:
        options = [i for i in p if len(norm(words[i].text)) >= 4 and norm(words[i].text) not in scene_director.WEAK]
        if options and not any(i in style_of for i in p):
            i = max(options, key=lambda i: (len(norm(words[i].text)), i))
            style_of[i] = ("big", f"auto{i}")
            if not fits(p):
                del style_of[i]
    return [make_lines(p, words, style_of, brand) for p in parts]


def enlarge(lines, band, brand, words, most=1.3):
    """Centred scenes have the whole frame, so their type grows until it reaches the margins."""
    def widest(l):
        return width(" ".join(show(words[i].text) for i in l["idx"]), l["style"], brand) * l["px"] + (116 if l["style"] == "pill" else 0)
    k = min([most, (band[1] - band[0]) / tall(lines)] + [MAX_W / widest(l) for l in lines])
    for l in lines:
        l["px"] = round(l["px"] * max(1, k), 1)


# ---------- plan ----------
def shot_faces(faces, shots, W, H):
    """Per source shot: where the main face sits in the output frame at zoom 1, and the crop offset."""
    k = max(W / faces.width, H / faces.height)
    sw, sh, out = faces.width * k, faces.height * k, []
    for s in shots.shots:
        boxes = [max(f.boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) for f in faces.frames if s.start <= f.t < s.end and f.boxes]
        x0, y0, x1, y1 = np.median(boxes, axis=0) if boxes else (.4, .2, .6, .4)
        ox = min(0, max(W - sw, W / 2 - (x0 + x1) / 2 * sw))
        oy = min(0, max(H - sh, H * .3 - (y0 + y1) / 2 * sh)) if sh > H + 1 else 0
        worst = max((b[3] for b in boxes), default=y1)
        out.append(dict(start=s.start, k=k, ox=float(ox), oy=float(oy), x=float((x0 + x1) / 2 * sw + ox), y=float((y0 + y1) / 2 * sh + oy),
                        top=float(y0 * sh + oy), chin=float((worst + .12 * (y1 - y0)) * sh + oy), found=bool(boxes)))
    return out


def head_boxes(faces, heads, camera, t0, t1):
    """Every head with hair and ears, in output pixels, as the moving camera shows it between two times."""
    out = []
    for f in faces.frames[::3]:
        if t0 - .1 <= f.t <= t1 + .1:
            h, z = face_at(heads, f.t), value(camera["zoom"], f.t)
            sw, sh = faces.width * h["k"], faces.height * h["k"]
            for x0, y0, x1, y1 in f.boxes:
                w, tall_ = x1 - x0, y1 - y0
                x0, x1, y0, y1 = (x0 - .3 * w) * sw + h["ox"], (x1 + .3 * w) * sw + h["ox"], (y0 - .5 * tall_) * sh + h["oy"], (y1 + .15 * tall_) * sh + h["oy"]
                out.append([h["x"] + (x0 - h["x"]) * z, h["y"] + (y0 - h["y"]) * z, h["x"] + (x1 - h["x"]) * z, h["y"] + (y1 - h["y"]) * z])
    return out


def face_at(shots, t):
    return next((s for s in reversed(shots) if t >= s["start"] - 1e-6), shots[0])


def build(cut, words, faces, shots, rules, duration):
    kit, sets = scene_director.templates(), scene_theme.themes()
    brand = {**read_json(KIT / "brand.json"), **sets.get(cut.theme, sets[scene_theme.DEFAULT])}
    W, H, fps = (rules["frame"][k] for k in ("width", "height", "fps"))
    snap = lambda t: round(round(t * fps) / fps, 4)
    heads, scenes, warnings = shot_faces(faces, shots, W, H), [], list(cut.warnings)
    for i, s in enumerate(cut.scenes):
        begin = 0.0 if i == 0 else scenes[-1]["end"]
        if i + 1 < len(cut.scenes):
            nxt = cut.scenes[i + 1].first
            end = snap(max(words[nxt].start - .04, min(words[nxt - 1].end, words[nxt].start)))
        else:
            end = snap(duration)
            if words[s.last].end < duration - 2:  # nobody speaks any more: do not freeze the last words on screen
                end = snap(words[s.last].end + .8)
        m, band = kit[s.template], list(kit[s.template]["band"])
        full = m["fullscreen"]
        max_zoom = 1.42
        if s.template == "speaker_title":
            here = [h for k, h in enumerate(heads) if h["start"] < end and (heads[k + 1]["start"] if k + 1 < len(heads) else duration) > begin and h["found"]]
            free = lambda z: all(h["y"] + (h["chin"] - h["y"]) * z <= band[0] for h in here)
            if not free(1.0):  # the face sits low: use the space under it, else the space above it
                low = max(h["chin"] for h in here) + 10
                top = min(h["top"] - .45 * (h["chin"] - h["top"]) for h in here) - 10
                bottom = round(rules["zones"]["bottom_unsafe"][0] * H)
                if bottom - low >= 300:
                    band = [round(low), bottom]
                elif top - H * .1 >= 260:
                    band = [round(H * .1), round(top)]
                else:
                    warnings.append(f"{begin:.1f} s: no free space for text beside the face")
            while max_zoom > 1 and band[0] > H * .3 and not free(max_zoom):
                max_zoom = round(max_zoom - .02, 2)
        last = s.quote.first - 1 if s.quote else s.last
        look = next((v for v in cut.visuals or [] if s.first <= v.word <= s.last), None)
        digits = scene_visuals.number(words[look.word].text) if look and look.icon == scene_visuals.NUMBER else None
        groups = make_groups(s.first, last, s, words, band, brand, look.word if digits else None) if last >= s.first else []
        item = dict(type=s.template, start=begin, end=end, fullscreen=full, band=band, max_zoom=max_zoom, first=s.first, last=s.last, reason=s.reason, groups=[])
        for g in groups:
            if band[1] - band[0] > 700:
                enlarge(g, band, brand, words)
            item["groups"].append(dict(first=g[0]["idx"][0], lines=[dict(style=l["style"], accent=l["accent"], px=l["px"],
                                  words=[dict(i=k, text=show(words[k].text), start=words[k].start) for k in l["idx"]]) for l in g]))
        if look:
            item["visual"] = dict(word=look.word, icon=look.icon, at=round(max(begin + .1, words[look.word].start - .08), 3), out=end)
            if digits:
                item["visual"].update(digits=digits, px=round(min(430, 860 / (width(digits, "big", brand) + .05 * len(digits)))))
            elif look.icon.startswith("emoji:"):
                item["visual"].update(emoji=True)
            else:
                curated = scene_visuals.index().get(look.icon)
                item["visual"].update(paths=scene_visuals.paths(look.icon) if curated else scene_library.paths(look.icon), motion=curated["motion"] if curated else "pop")
        if s.quote:
            card = [dict(i=k, text=words[k].text, start=words[k].start) for k in range(s.quote.first, s.quote.last + 1)]
            letters = sum(len(w["text"]) + 1 for w in card)
            item.update(card=card, card_px=82 if letters <= 46 else 68 if letters <= 80 else 56, feed_at=round(begin + .22, 3))
        scenes.append(item)

    if scenes[-1]["end"] < duration - .1:
        scenes.append(dict(type="outro", start=scenes[-1]["end"], end=snap(duration), fullscreen=False, band=[0, 0], max_zoom=1.1, first=len(words), last=len(words) - 1, reason="no speech", groups=[]))

    for i, s in enumerate(scenes):
        nxt = scenes[i + 1] if i + 1 < len(scenes) else None
        if nxt is None:
            s["exit"] = None
        elif nxt["fullscreen"]:
            last_lines = s["groups"][-1]["lines"] if s["groups"] else []
            s["exit"] = "zoom_through" if s["type"] == "fullscreen_text" and any(l["style"] == "pill" for l in last_lines) else "circle"
        else:
            s["exit"] = "slide_up" if s["fullscreen"] else None
        s["from_flood"] = i > 0 and scenes[i - 1]["exit"] in ("circle", "zoom_through")
        stop = s["card"][0]["start"] - .2 if "card" in s else s["end"]
        for k, g in enumerate(s["groups"]):
            g["in"] = s["start"] if k == 0 else round(max(s["start"], g["lines"][0]["words"][0]["start"] - .06), 3)
        for k, g in enumerate(s["groups"]):
            g["out"] = round(max(g["in"] + .2, s["groups"][k + 1]["in"] if k + 1 < len(s["groups"]) else stop), 3)
            g["hold"] = k + 1 == len(s["groups"]) and "card" not in s and (s["exit"] is not None or nxt_is_end(s, duration))
    camera = make_camera(scenes, cut.zooms, words)
    for s in (s for s in scenes if "visual" in s):
        v = s["visual"]
        if s["type"] == scene_visuals.SCENE:
            v.update(place="large", x=W // 2, y=690, size=620)
        elif s["type"] in ("blur_text", "fullscreen_text"):
            top = (s["band"][0] + s["band"][1] - max(tall(g["lines"]) for g in s["groups"])) / 2
            v.update(place="badge", x=W // 2, y=round(top - 150), size=220)
        else:
            spot = scene_visuals.place_badge(head_boxes(faces, heads, camera, v["at"], v["out"]), s["band"][0], W)
            room = s["band"][1] - s["band"][0] - max(tall(g["lines"]) for g in s["groups"]) if s["groups"] else 0
            if spot:
                v.update(place="badge", **spot)
            elif room >= 120:  # a close-up: on top of the text, under the chin
                size = min(190, round(room) - 14)
                v.update(place="badge", x=W // 2, y=s["band"][0] + size // 2, size=size)
                s["band"] = [s["band"][0] + size + 14, s["band"][1]]
            else:
                warnings.append(f"{v['at']:.1f} s: no free space beside the face for {v['icon']}")
                del s["visual"]
    return dict(version=1, source=cut.source, theme=cut.theme or scene_theme.DEFAULT, width=W, height=H, fps=fps, duration=round(duration, 3), brand=brand, scenes=scenes, camera=camera, faces=heads,
                zooms=[z.model_dump() | dict(t=words[z.word].start, text=words[z.word].text) for z in cut.zooms], warnings=warnings)


def nxt_is_end(s, duration):
    return s["end"] >= duration - .05


def make_camera(scenes, zooms, words):
    """Keyframes [time, value]. Zooms come from the chosen words; the speaker is already in place when a full-screen scene slides away."""
    zoom, blur, dim = [], [], []
    for i, s in enumerate(scenes):
        if s["fullscreen"]:
            continue
        before = scenes[i - 1] if i else None
        t0, soft = s["start"] - (.4 if before and before["fullscreen"] else 0), s["type"] == "blur_text"
        rest = 1.0 if i % 2 == 0 else 1.08
        mine = [x for x in zooms if s["first"] <= x.word <= s["last"]]
        if mine and mine[0].move == "pull_back":
            rest = 1.2  # there must be something to pull back from
        rest = min(rest, s["max_zoom"])
        z = rest
        zoom.append([t0, z])
        for x in mine:
            t = max(t0 + .02, words[x.word].start - .06)
            zoom.append([t, z])
            if x.move == "push":
                z = min(z + .08, s["max_zoom"])
                zoom.append([max(t + .3, s["end"] - .35), z])
                continue
            z = min(rest + ZOOM[x.move] if x.move != "pull_back" else 1.0, s["max_zoom"])
            zoom.append([t + (.28 if x.move != "pull_back" else .45), z])
        leaving = s["exit"] == "circle"
        if not mine:
            z = min(z + .04, s["max_zoom"])  # never completely still
        zoom.append([s["end"] - (.32 if leaving else .034), z])
        if leaving:
            zoom.append([s["end"], z + .3])
        level = 28 if soft else 0
        if soft and before and not before["fullscreen"]:
            blur += [[t0, 0], [t0 + .28, level]]
            dim += [[t0, 0], [t0 + .28, .42]]
        elif not soft and before and before["type"] == "blur_text":
            blur += [[t0, 28], [t0 + .22, 0]]
            dim += [[t0, .42], [t0 + .22, 0]]
        else:
            blur.append([t0, level])
            dim.append([t0, .42 if soft else 0])
        end = s["end"] - (.32 if leaving else .034)
        blur.append([end, level])
        dim.append([end, .42 if soft else 0])
        if leaving:
            blur.append([s["end"], max(14, level)])
    clean = lambda keys: [[round(max(0, t), 3), round(v, 3)] for t, v in keys]
    return dict(zoom=clean(zoom), blur=clean(blur), dim=clean(dim))


def value(keys, t):
    if not keys:
        return 0.0
    if t <= keys[0][0]:
        return keys[0][1]
    for (a, x), (b, y) in zip(keys, keys[1:]):
        if t < b:
            u = max(0.0, (t - a) / max(1e-6, b - a))
            return x + (y - x) * u * u * (3 - 2 * u)
    return keys[-1][1]


# ---------- picture ----------
def write_project(plan, folder):
    project = folder / "project_scenes"
    if project.exists():
        shutil.rmtree(project)
    (project / "assets" / "fonts").mkdir(parents=True)
    shutil.copytree(ROOT / "assets" / "vendor", project / "assets" / "vendor")
    for key in ("sans", "serif", "hindi"):
        shutil.copy(ROOT / "assets" / "fonts" / plan["brand"][key], project / "assets" / "fonts")
    read = lambda name: "\n".join(p.read_text(encoding="utf-8") for p in sorted((KIT / "templates").glob(f"*/{name}")))
    html = (KIT / "base.html").read_text(encoding="utf-8")
    data = {k: plan[k] for k in ("brand", "scenes", "duration")}
    data["scenes"] = [{**s, "visual": {**s["visual"], "lottie": scene_library.lottie(s["visual"]["icon"])}} if s.get("visual", {}).get("emoji") else s for s in data["scenes"]]
    for key, val in dict(SANS=plan["brand"]["sans"], SERIF=plan["brand"]["serif"], HINDI=plan["brand"]["hindi"], CSS=read("style.css"), JS=read("build.js"),
                         DURATION=plan["duration"], FPS=plan["fps"], DATA=json.dumps(data, ensure_ascii=False).replace("</", "<\\/")).items():
        html = html.replace("{{" + key + "}}", str(val))
    (project / "index.html").write_text(html, encoding="utf-8")
    write_json(project / "meta.json", dict(id="scenes", name="scenes"))
    return project


def graphics(plan, folder, rules):
    project = write_project(plan, folder)
    out = folder / "graphics_scenes.webm"
    render.render(project, out, {**rules, "render": {**rules["render"], "quality": "high"}}, 4)
    return out


def covered(plan):
    """Times when a full-screen scene hides the speaker completely, so the speaker need not be drawn."""
    scenes = plan["scenes"]
    return [(s["start"] + .1, s["end"] + (.11 if i + 1 < len(scenes) and scenes[i + 1]["fullscreen"] else -.42)) for i, s in enumerate(scenes) if s["fullscreen"]]


def speaker_frames(video, plan):
    W, H, fps, cam = plan["width"], plan["height"], plan["fps"], plan["camera"]
    info, total = media.probe(video), round(plan["duration"] * plan["fps"])
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = 1 - .42 * np.clip(((xx - W / 2) / (W * .75)) ** 2 + ((yy - H * .4) / (H * .72)) ** 2, 0, 1)
    vignette = cv2.merge([np.uint8(v * 255)] * 3)
    grain = [cv2.merge([np.clip(np.random.default_rng(i).normal(128, 2.2, (H, W)), 0, 255).astype(np.uint8)] * 3) for i in range(6)]
    hidden, black = covered(plan), bytes(W * H * 3)

    def draw(job):
        i, frame = job
        t = i / fps
        if any(a < t < b for a, b in hidden):
            return black
        f, z = face_at(plan["faces"], t), value(cam["zoom"], t)
        k = f["k"] * z  # scale around the face, so it stays where it is
        m = np.float32([[k, 0, f["x"] * (1 - z) + f["ox"] * z], [0, k, f["y"] * (1 - z) + f["oy"] * z]])
        img = cv2.warpAffine(frame, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        px = value(cam["blur"], t)
        if px > .5:
            small = cv2.GaussianBlur(cv2.resize(img, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), px / 4)
            img = cv2.addWeighted(img, max(0, 1 - px / 6), cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC), min(1, px / 6), 0)
        else:
            img = cv2.addWeighted(img, 1.35, cv2.GaussianBlur(img, (0, 0), 2.2), -.35, 0)
        curve = (np.arange(256) / 255) ** 1.12 * 255 * (1 - value(cam["dim"], t))
        lut = np.dstack([np.clip(curve * c, 0, 255) for c in (.93, .98, 1.04)]).astype(np.uint8)
        img = cv2.multiply(cv2.LUT(img, lut), vignette, scale=1 / 255)
        return cv2.addWeighted(img, 1, grain[i % 6], 1, -128).tobytes()

    jobs, last = enumerate(media.frames(video, fps, info["width"], info["height"])), None
    count = 0
    with ThreadPoolExecutor(5) as pool:
        while count < total:
            chunk = [(i, f) for i, f in islice(jobs, min(10, total - count))]
            if not chunk:  # the source is a frame or two short
                if last is None:
                    raise RuntimeError("the source video has no frames")
                chunk = [(count, last)]
            last = chunk[-1][1]
            for raw in pool.map(draw, chunk):
                yield raw
            count += len(chunk)


def export(video, plan, layer, final, rules):
    """Same stacking and export settings as compose.compose, with the scene camera."""
    cfg, info = rules["export"], media.probe(video)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{plan['width']}x{plan['height']}", "-r", str(plan["fps"]), "-i", "-",
           *compose.layer_inputs({"front": layer}), "-i", str(video), "-filter_complex", compose.filter_graph({"front": layer}) + ",scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]",
           "-map", "[v]", "-map", "2:a:0?", "-t", str(plan["duration"]), "-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]), "-maxrate", cfg["maxrate"], "-bufsize", cfg["bufsize"],
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-r", str(plan["fps"])]
    cmd += ["-c:a", "copy"] if info["audio"] and info["audio"]["codec_name"] == "aac" else ["-c:a", "aac", "-b:a", cfg["audio_bitrate"]]
    enc = subprocess.Popen(cmd + ["-movflags", "+faststart", str(final)], stdin=subprocess.PIPE)
    try:
        for raw in speaker_frames(video, plan):
            enc.stdin.write(raw)
        enc.stdin.close()
    except (BrokenPipeError, OSError):
        pass  # the exit code below says why
    if enc.wait():
        raise RuntimeError("FFmpeg could not write the final video (see the message above)")


# ---------- checks ----------
def check(final, video, layer, plan, words, rules, sheet):
    fails, fps = [], plan["fps"]
    checks = dict(stream=qc.check_stream(final, video, SimpleNamespace(**{k: plan[k] for k in ("width", "height", "fps", "duration")}), rules, fails))
    shown = [w["i"] for s in plan["scenes"] for g in s["groups"] for l in g["lines"] for w in l["words"]] + [w["i"] for s in plan["scenes"] for w in s.get("card", [])]
    shown += [s["visual"]["word"] for s in plan["scenes"] if s.get("visual", {}).get("digits")]
    if sorted(shown) != list(range(len(words))):
        fails.append(f"{len(set(range(len(words))) - set(shown))} spoken words are missing on screen or some appear twice")
    hidden, see_through, wide, empty = covered(plan), 0, set(), {i: True for i in range(len(plan["scenes"]))}
    count = 0
    for n, alpha in enumerate(media.frames(layer, fps, 270, 480, "gray", filters="alphaextract,")):
        t, count = n / fps, n + 1
        see_through += any(a < t < b for a, b in hidden) and alpha.min() < 245
        k = next((k for k, s in enumerate(plan["scenes"]) if s["start"] <= t < s["end"]), None)
        if k is not None and (alpha > 200).sum() > 60:
            empty[k] = False
        if k is not None and not plan["scenes"][k]["fullscreen"]:
            s = plan["scenes"][k]
            if s["start"] + .4 < t < s["end"] - .4 and max((alpha[:, :9] > 235).sum(), (alpha[:, -9:] > 235).sum()) > 3:
                wide.add(k)
    if count < plan["duration"] * fps - 2:
        fails.append(f"the graphics have {count} frames, expected {plan['duration'] * fps:.0f}")
    if see_through:
        fails.append(f"the speaker shows through a full-screen scene on {see_through} frames")
    fails += [f"scene {k + 1} at {plan['scenes'][k]['start']:.1f} s draws nothing" for k, e in empty.items() if e and plan["scenes"][k]["type"] != "outro"]
    fails += [f"scene {k + 1} at {plan['scenes'][k]['start']:.1f} s: text runs into the side margin" for k in sorted(wide)]
    smallest = min((l["px"] for s in plan["scenes"] for g in s["groups"] for l in g["lines"]), default=99)
    if smallest < rules["text"]["min_font_px"]:
        fails.append(f"text is only {smallest:.0f} px")
    full = sum(s["end"] - s["start"] for s in plan["scenes"] if s["fullscreen"])
    checks.update(scenes=len(plan["scenes"]), templates_used=sorted({s["type"] for s in plan["scenes"]}), theme=plan["theme"], visuals=[s["visual"]["icon"] for s in plan["scenes"] if "visual" in s], zooms=len(plan["zooms"]), fullscreen_share=round(full / plan["duration"], 2), smallest_text_px=smallest)
    times = [s["start"] + (s["end"] - s["start"]) * k for s in plan["scenes"] for k in (.45, .88)]
    cap, tiles = cv2.VideoCapture(str(final)), []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
        ok, frame = cap.read()
        if not ok or frame.mean() < 4:
            fails.append(f"the frame at {t:.1f} s is black or unreadable")
            continue
        tile = cv2.resize(frame, (270, 480), interpolation=cv2.INTER_AREA)
        cv2.putText(tile, f"{t:.1f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 0, 0), 5)
        cv2.putText(tile, f"{t:.1f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2)
        tiles.append(tile)
    cap.release()
    if tiles:
        tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % 8)
        cv2.imencode(".jpg", np.vstack([np.hstack(tiles[i:i + 8]) for i in range(0, len(tiles), 8)]))[1].tofile(str(sheet))
    src, warnings = media.probe(video), list(plan["warnings"])
    if src["width"] < 1080 or src["height"] < 1920:
        warnings.append(f"Input {src['width']}x{src['height']} is below 1080x1920, so the speaker looks soft.")
    return QCReport(passed=not fails, failures=fails, warnings=warnings, checks=checks)


def describe(plan):
    for s in plan["scenes"]:
        text = " / ".join(" ".join(("*" + w["text"] + "*") if l["style"] != "small" else w["text"] for l in g["lines"] for w in l["words"]) for g in s["groups"])
        if "card" in s:
            text += " [comment: " + " ".join(w["text"] for w in s["card"]) + "]"
        if "visual" in s:
            text += f"  <{s['visual'].get('digits') or scene_library.label(s['visual']['icon'])} at {s['visual']['at']:.1f} s>"
        print(f"        {s['start']:5.1f}-{s['end']:4.1f}s  {s['type']:<16} {text}")
    for z in plan["zooms"]:
        print(f"        {z['t']:5.1f}s  zoom {z['move']} on \"{z['text']}\"")


def run(a, rules, step, analyse_cached, load_ai, load_env, Timing):
    """Called by run.py --mode scenes."""
    timing = Timing.model_validate(read_json(a.timing))
    faces, shots = step("2 analyse (faces, shots)", analyse_cached, a.video, rules, a.max_seconds)
    words = [w for w in timing.words if w.start < faces.duration]
    if not words:
        raise SystemExit("the timing file has no words inside the video")
    seed = a.seed if a.seed is not None else 1
    out = ROOT / "output" / f"{a.video.stem}_scenes_{seed}"
    while a.seed is None and (out / "final.mp4").exists():
        seed += 1
        out = ROOT / "output" / f"{a.video.stem}_scenes_{seed}"
    if a.scenes_file:
        cut = scene_director.SceneCut.model_validate(read_json(a.scenes_file))
        cut.source, cut.warnings = "file", []
        if cut.scenes[-1].last != len(words) - 1:
            raise SystemExit(f"{a.scenes_file} covers {cut.scenes[-1].last + 1} words, but this video has {len(words)}: it belongs to another video or timing file")
        cut = scene_director.repair(cut, words, scene_director.templates())  # saved pictures are kept as they are
        cut.theme = a.theme or cut.theme or scene_theme.DEFAULT
    else:
        cfg, seen = None, scene_theme.look(faces, shots)
        if not a.no_ai and not a.ai_mock:
            load_env()
            cfg = load_ai()
            cfg = cfg if cfg["enabled"] else None
        cut = step("3 scene director", scene_director.decide, words, shots, cfg, a.ai_mock, picture=scene_theme.for_ai(seen, a.video.name), recent=scene_library.recent(a.video.name))
        cut.theme, note = (a.theme, None) if a.theme else scene_theme.choose(cut.theme, seen, a.video.name)
        cut.warnings += [note] if note else []
    out.mkdir(parents=True, exist_ok=True)
    plan = step("4 scene plan", build, cut, words, faces, shots, rules, faces.duration)
    write_json(out / "scenes.json", cut)
    write_json(out / "visuals.json", [dict(word=words[v.word].text, second=words[v.word].start, concept=v.concept, picture=scene_library.label(v.icon), id=v.icon, score=v.score) for v in cut.visuals or []])
    write_json(out / "scene_plan.json", plan)
    print(f"        scenes chosen by: {cut.source} | theme: {plan['theme']}")
    describe(plan)
    for w in plan["warnings"]:
        print("        note:", w)
    if a.plan_only:
        print("scenes:", out / "scenes.json", "\nEdit it if you like, then render it with --scenes-file")
        return 0
    layer = step("5 graphics (HyperFrames)", graphics, plan, out, rules)
    final = out / "final.mp4"
    step("6 speaker, zoom, blur and export", export, a.video, plan, layer, final, rules)
    report = step("7 QC", check, final, a.video, layer, plan, words, rules, out / "qc_sheet.jpg")
    write_json(out / "qc.json", report)
    if report.passed:
        scene_theme.remember(a.video.name, plan["theme"])
        scene_library.remember(a.video.name, [s["visual"]["icon"] for s in plan["scenes"] if "visual" in s and s["visual"]["icon"] != "number"])
    print("\nQC:", "PASSED, now watch the video once yourself" if report.passed else "FAILED")
    for f in report.failures:
        print("  -", f)
    print("video:", final, "\nsheet:", out / "qc_sheet.jpg")
    return 0 if report.passed else 2
