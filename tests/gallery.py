"""Design check: every template variant of one style on one page, without a video.
  python tests/gallery.py finance [colour_set]   ->  output/gallery_finance.jpg
"""
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import fill_templates, make_plan, schema  # noqa: E402

SECONDS = 2


def stat(number, suffix="", label="", before="", after="", percent=None, count=None):
    return dict(before=before, number=number, suffix=suffix, after=after, label=label, count_to=count, percent=percent)


DATA = {
    "stat_card": [stat("70", "%", "लोग video पूरा नहीं देखते", percent=70.0, count=70), stat("40", " lakh", "log har saal", before="up to", count=40),
                  stat("40 to 50", "%", "returns", before="not more than"), stat("₹5,000", "", "har mahine")],
    "hook_title": [dict(text="", lines=["I don't feel comfortable", "with where I'm at"]), dict(text="", lines=["क्या आप भी यही गलती", "कर रहे हैं"])],
    "list_card": [dict(marker="1", lines=["पैसा बचाना शुरू करो"]), dict(marker="2", lines=["Har mahine invest karo", "chahe thoda hi sahi"])],
    "icon_pop": [dict(icon=n, word=w) for n, w in (("money", "paisa"), ("growth", "growth"), ("idea", "idea"), ("fire", "motivated"), ("target", "goal"), ("bolt", "action"), ("car", "गाड़ी"))],
}


def main(style_name, colour=None):
    rules, profile = schema.load_rules(), schema.load_style(style_name)
    style = make_plan.pick_style(profile, 1)
    colour = colour or style.colour_set
    style = style.model_copy(update=dict(colour_set=colour, colours=profile.colour_sets[colour].model_dump(), animation="smooth"))
    items, captions = [], []
    for kind, samples in DATA.items():
        for data in samples:
            names = make_plan.allowed_templates(kind, data, profile)
            for name in names if kind != "icon_pop" else names[len(items) % max(1, len(names)):][:1]:
                t, (w, h) = len(items) * SECONDS, rules["graphics"][kind]["size"]
                items.append(schema.Item(id=f"g{len(items)}", kind=kind, start=t, end=t + SECONDS, box=(90, 850, 90 + w, 850 + h), position="free",
                                         template=name, animation=profile.animations[len(items) % len(profile.animations)], data=data))
                words = ["पैसा", "बचाना", "start", "karo"] if len(items) % 2 else ["feel", "uncomfortable", "because", "when"]
                captions.append(schema.Caption(start=t, end=t + SECONDS, words=[
                    schema.CaptionWord(text=x, start=t + i * .4, end=t + i * .4 + .4) for i, x in enumerate(words)]))
    plan = schema.Plan(seed=1, width=1080, height=1920, fps=30, duration=len(items) * SECONDS, style=style, items=items, captions=captions,
                       segments=[schema.Segment(start=0, end=len(items) * SECONDS, cx=.5, cy=.5)], choices=schema.Choices())
    out = schema.ROOT / "output" / f"gallery_{style_name}"
    fill_templates.fill(plan, out, rules)
    exe = schema.ROOT / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    at = ",".join(str(i * SECONDS + 1.4) for i in range(len(items)))
    r = subprocess.run([str(exe), "snapshot", str(out), "--at", at], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    shots = sorted(out.rglob("frame-*.png"))
    if not shots:
        raise SystemExit(f"no snapshots:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    tiles = []
    for p, it in zip(shots, items):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_UNCHANGED)
        img = cv2.resize(img, (1080, 1920))
        if img.shape[2] == 4:
            a = img[:, :, 3:] / 255
            img = (img[:, :, :3] * a + np.full_like(img[:, :, :3], 120) * (1 - a)).astype(np.uint8)
        tile = np.vstack([img[830:1100], img[1395:1545]])
        cv2.putText(tile, f"{it.kind}/{it.template}", (16, 265), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
        tiles.append(cv2.resize(tile, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
    tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % 4)
    sheet = out.with_suffix(".jpg")
    cv2.imencode(".jpg", np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]))[1].tofile(str(sheet))
    print(sheet)


if __name__ == "__main__":
    main(*sys.argv[1:])
