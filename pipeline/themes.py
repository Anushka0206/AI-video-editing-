"""Part 2.2: colour themes. Every theme defines the same roles (config/rules.yaml theme.roles) and nothing else is used.

Native themes are scene_kit/edit_themes/*.json. The old 3-colour scene themes (accent, ink, paper) in scene_kit/themes/ are mapped to the roles automatically.
Colours are only ever used through their role name; a hex colour never appears in the caption or render code.
"""
import colorsys

from .edit_config import load
from .schema import ROOT, read_json


def hex_to_rgb(colour):
    return tuple(bytes.fromhex(colour.lstrip("#")))


def rgb_to_hex(rgb):
    top = load()["contrast"]["max_channel"]
    return "#" + bytes(round(max(0, min(top, v))) for v in rgb).hex()


def hue_of(colour):
    """Degrees round the colour wheel."""
    cfg = load()
    return colorsys.rgb_to_hsv(*(v / cfg["contrast"]["max_channel"] for v in hex_to_rgb(colour)))[0] * cfg["accent"]["hue_circle"]


def hue_distance(a, b, circle):
    d = abs(a - b) % circle
    return min(d, circle - d)


def linear(v, c):
    """sRGB channel 0..1 -> linear light."""
    return v / c["srgb_div"] if v <= c["srgb_knee"] else ((v + c["srgb_off"]) / c["srgb_scale"]) ** c["srgb_gamma"]


def luminance(rgb, cfg=None):
    """WCAG relative luminance of an (r, g, b) in 0..1 sRGB."""
    c = (cfg or load())["contrast"]["luma"]
    r, g, b = (linear(v, c) for v in rgb)
    return c["r"] * r + c["g"] * g + c["b"] * b


def ratio(lum_a, lum_b, cfg=None):
    c = (cfg or load())["contrast"]["luma"]
    hi, lo = max(lum_a, lum_b), min(lum_a, lum_b)
    return (hi + c["offset"]) / (lo + c["offset"])


def colour_ratio(a, b, cfg=None):
    cfg = cfg or load()
    top = cfg["contrast"]["max_channel"]
    return ratio(luminance(tuple(v / top for v in hex_to_rgb(a)), cfg), luminance(tuple(v / top for v in hex_to_rgb(b)), cfg), cfg)


def from_legacy(data, cfg):
    """accent / ink / paper -> every role. accent_2 is the accent turned round the colour wheel."""
    t = cfg["theme"]["legacy"]
    h, s, v = colorsys.rgb_to_hsv(*(x / cfg["contrast"]["max_channel"] for x in hex_to_rgb(data["accent"])))
    second = colorsys.hsv_to_rgb(((h * cfg["accent"]["hue_circle"] + t["accent_2_hue_shift"]) % cfg["accent"]["hue_circle"]) / cfg["accent"]["hue_circle"], s, v)
    return dict(bg_light=data["paper"], bg_dark=data["ink"], text_on_video=t["text_on_video"], text_on_light=data["ink"], accent=data["accent"],
                accent_2=rgb_to_hex(tuple(x * cfg["contrast"]["max_channel"] for x in second)), positive=t["positive"], negative=t["negative"], shadow=data["ink"], scrim=data["ink"],
                use_for=data.get("use_for", ""), family=[], topics=[])


def load_all(cfg=None):
    """{name: theme with every role}. A native theme missing a role is an error: a theme must be complete."""
    cfg = cfg or load()
    roles, out = cfg["theme"]["roles"], {}
    for path in sorted((ROOT / cfg["theme"]["legacy_dir"]).glob("*.json")):
        out[path.stem] = from_legacy(read_json(path), cfg)
    for path in sorted((ROOT / cfg["theme"]["dir"]).glob("*.json")):
        data = read_json(path)
        missing = [r for r in roles if r not in data]
        if missing:
            raise ValueError(f"theme {path.stem} has no {missing}")
        out[path.stem] = dict(data, family=data.get("family", []), topics=data.get("topics", []))
    return out
