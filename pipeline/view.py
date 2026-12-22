"""The camera as numbers: the zoom curve from timeline.json `zoom` events, the micro shake, the smoothed face track, and the window it makes.
Used by the planner (where is the face on screen?), the caption placement (what is under a caption?) and the renderer (the warp of each frame)."""
import re

import numpy as np

from .captions import cover_map

POWER = re.compile(r"power(\d)\.(in|out|inOut)$")


def ease(name, x):
    """GSAP-style names: none, powerN.in, powerN.out, powerN.inOut (N is the digit in the name)."""
    x = min(1.0, max(0.0, x))
    if name == "none":
        return x
    m = POWER.match(name)
    if not m:
        raise ValueError(f"unknown ease {name}")
    n = int(m[1])
    if m[2] == "in":
        return x ** n
    if m[2] == "out":
        return 1 - (1 - x) ** n
    return 2 ** (n - 1) * x ** n if x < 1 / 2 else 1 - (-2 * x + 2) ** n / 2


def scale_at(zooms, frame, initial=1.0):
    """The zoom scale at a frame. A move goes from its `from_scale` to `to_scale` over its frames and then holds until the next move."""
    value = initial
    for z in zooms:
        if frame < z["start_frame"]:
            break
        span = max(1, z["end_frame"] - z["start_frame"])
        value = z["from_scale"] + (z["to_scale"] - z["from_scale"]) * ease(z["ease"], (frame - z["start_frame"]) / span)
    return value


def shake_at(shakes, frame):
    for s in shakes:
        if s["start_frame"] <= frame < s["end_frame"]:
            return s["offsets"][frame - s["start_frame"]]
    return (0, 0)


def smooth_track(raw, shots_frames, window, max_speed):
    """raw: per-frame (cx, cy). Moving average over `window` frames and a speed limit, restarted at every cut (shots_frames = first frame of each shot)."""
    out = [None] * len(raw)
    starts = list(shots_frames) + [len(raw)]
    for a, b in zip(starts, starts[1:]):
        seg = np.array(raw[a:b], float)
        if not len(seg):
            continue
        kernel = np.ones(window) / window
        pad = np.pad(seg, ((window // 2, window - 1 - window // 2), (0, 0)), mode="edge")
        avg = np.stack([np.convolve(pad[:, k], kernel, mode="valid") for k in range(seg.shape[1])], axis=1)
        cur = avg[0].copy()
        for i, target in enumerate(avg):
            step = np.clip(target - cur, -max_speed, max_speed)
            cur = cur + step
            out[a + i] = [float(cur[0]), float(cur[1])]
    return out


def geometry(z, centre, src, frame, shake=(0, 0)):
    """(M 2x3 from source pixels to frame pixels, (top-left x, y of the visible window in cover pixels)) for zoom z centred on `centre` (0..1 of the source)."""
    W, H = frame
    s0, ox, oy = cover_map(src[0], src[1], W, H)
    cx, cy = centre[0] * src[0] * s0 - ox, centre[1] * src[1] * s0 - oy
    tlx = min(max(cx - W / (2 * z), 0), W - W / z)
    tly = min(max(cy - H / (2 * z), 0), H - H / z)
    M = np.float32([[s0 * z, 0, -(ox + tlx) * z + shake[0]], [0, s0 * z, -(oy + tly) * z + shake[1]]])
    return M, (tlx, tly)


def box_on_screen(box, M, src):
    """A 0..1 source box -> frame pixels through the warp M."""
    x0, y0, x1, y1 = box
    (a, _, tx), (_, d, ty) = M
    return [x0 * src[0] * a + tx, y0 * src[1] * d + ty, x1 * src[0] * a + tx, y1 * src[1] * d + ty]
