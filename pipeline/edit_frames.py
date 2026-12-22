"""The picture itself: every frame of the source warped by the camera (zoom, shake, face track), with the background blur and the person mask where timeline.json asks for them.
Writes base.mp4 (the framed picture) and mask.mp4 (the person, white on black, only inside cutout windows). HyperFrames layers go over/under them (edit_render.py).
Reads timeline.json only (and the source video), so a hand-edited timeline renders the same way."""
import subprocess
from functools import lru_cache

import cv2
import numpy as np

from . import view
from .schema import ROOT, read_json


class Masks:
    """Person masks of the source frames (MODNet), one per source frame, cached; a smoothed one for rendering, a plain one for checking."""
    def __init__(self, video, cfg, predict=None):
        self.video, self.cfg = video, cfg
        self.cap = cv2.VideoCapture(str(video))
        self.fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.predict = predict
        self.cache = {}
        self.last = {}

    @classmethod
    def load(cls, video, cfg):
        """None when the mask model is not downloaded."""
        from . import segment
        seg = read_json(ROOT / "config/segment.json")
        name = cfg["input_check"]["camera"]["mask_model"] if "camera" in cfg["input_check"] else "modnet"
        if name == "mediapipe" or (ROOT / seg[name]["path"]).exists():
            try:
                return cls(video, cfg, segment.load(name, seg)[0])
            except Exception:
                return None
        return None

    def image(self, i):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, img = self.cap.read()
        return img if ok else None

    def raw(self, i):
        if i not in self.cache:
            img = self.image(i)
            self.cache[i] = None if img is None else self.predict(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).astype(np.float16)
        return self.cache[i]

    def source_index(self, frame, fps):
        return round(frame / fps * self.fps)

    def ok(self, a, b, fps):
        """True when the mask is steady between frames a and b (output frames): the overlap of the person in neighbouring frames is at least mask_iou_min."""
        c = self.cfg["framing"]["cutout"]
        pairs = c["mask_check_pairs"]
        picks = np.linspace(a, max(a, b - 2), pairs).round().astype(int)
        for f in picks:
            m1, m2 = self.raw(self.source_index(f, fps)), self.raw(self.source_index(f + 1, fps))
            if m1 is None or m2 is None:
                return False
            x, y = m1 > c["mask_threshold"], m2 > c["mask_threshold"]
            union = np.logical_or(x, y).sum()
            if union and np.logical_and(x, y).sum() / union < c["mask_iou_min"]:
                return False
        return True

    def smooth(self, i):
        """The mask of source frame i, averaged with the one before it (cutout.mask_smooth) so the edge does not flicker."""
        m = self.raw(i).astype(np.float32)
        prev = self.last.get(i - 1)
        out = m if prev is None else m * (1 - self.cfg["framing"]["cutout"]["mask_smooth"]) + prev * self.cfg["framing"]["cutout"]["mask_smooth"]
        self.last[i] = out
        return out

    def close(self):
        self.cap.release()


def windows(timeline):
    """[(start, end, event)] for cutouts and blurs, by start."""
    return sorted(((e["start_frame"], e["end_frame"], e) for e in timeline["events"] if e["type"] in ("cutout", "blur")), key=lambda w: w[0])


def blend(a, b, k):
    return (np.float32(a) * (1 - k) + np.float32(b) * k)


def ramp(frame, e, frames_in, frames_out, rising=False):
    """0..1 of how far a blur or cutout has come in at a frame: in over frames_in, out over frames_out. A rising blur grows over the whole window."""
    a, z = e["start_frame"], e["end_frame"]
    if rising:
        return (frame - a) / max(1, z - a)
    return min(1.0, (frame - a + 1) / max(1, frames_in), (z - frame) / max(1, frames_out))


def frame_matrix(timeline, camera, person_of, frame, ev):
    """The warp of an output frame. Inside a person cutout the warp moves from the camera to the shrunk person over enter_frames and back over exit_frames."""
    M = camera(frame)
    for a, z, e in ev:
        p = e.get("person") if e["type"] == "cutout" else None
        if p and a <= frame < z:
            k = min(1.0, (frame - a + 1) / max(1, p["enter_frames"]), (z - frame) / max(1, p["exit_frames"]))
            return blend(M, person_of(e), view.ease("power2.out", k))
    return M


def render(video, timeline, out_dir, cfg, masks, rules):
    """Writes base.mp4 and (when the timeline has cutouts) mask.mp4. Returns (base, mask or None)."""
    W, H, fps, n = timeline["width"], timeline["height"], timeline["fps"], timeline["duration_frames"]
    src = tuple(timeline["source_size"])
    events = timeline["events"]
    zooms = [e for e in events if e["type"] == "zoom"]
    shakes = [e for e in events if e["type"] == "shake"]
    track = timeline["face_track"]
    ev = windows(timeline)
    has_mask = any(e["type"] == "cutout" for _, _, e in ev)
    from .framing import camera_matrix, person_matrix
    camera = camera_matrix(dict(zoom=zooms, shake=shakes, face_track=track, initial_scale=timeline["initial_scale"]), src, (W, H), fps)
    person_of = lambda e: person_matrix(e, src, (W, H))
    base, mask = out_dir / "base.mp4", out_dir / "mask.mp4"

    def encoder(path, pix, extra):
        return subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", pix, "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"] + extra + ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(cfg["edit_render"]["base_crf"]), str(path)], stdin=subprocess.PIPE)
    enc_base = encoder(base, "bgr24", ["-pix_fmt", "yuv420p"])
    enc_mask = encoder(mask, "gray", ["-vf", "scale=in_range=pc:out_range=pc,format=yuv420p", "-color_range", "pc"]) if has_mask else None
    cap = cv2.VideoCapture(str(video))
    src_fps = cap.get(cv2.CAP_PROP_FPS)
    cur, img = -1, None
    black = np.zeros((H, W), np.uint8).tobytes()
    blur_cfg = cfg["framing"]["blur"]
    try:
        for i in range(n):
            want = round(i / fps * src_fps)
            while cur < want:
                ok, nxt = cap.read()
                if not ok:
                    break
                img, cur = nxt, cur + 1
            M = frame_matrix(timeline, camera, person_of, i, ev)
            out = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            active = next(((a, z, e) for a, z, e in ev if a <= i < z), None)
            matte = None
            if active and masks is not None:
                alpha = cv2.warpAffine(masks.smooth(want), M, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
                a, z, e = active
                if e["type"] == "blur":
                    k = ramp(i, e, blur_cfg["ramp_in_frames"], blur_cfg["ramp_out_frames"], e.get("rising", False))
                    px = max(1, round(e["px"] * k))
                    al = np.clip(alpha, 0, 1)[..., None]
                    sigma = px / 2
                    # blur only the background pixels (normalised): the bright person must not bleed into the blurred wall as a halo
                    back = cv2.GaussianBlur(out.astype(np.float32) * (1 - al), (0, 0), sigma) / np.maximum(cv2.GaussianBlur(1 - al, (0, 0), sigma)[..., None], cfg["framing"]["blur"]["min_weight"])
                    out = np.clip(out * al + back * (1 - al), 0, cfg["contrast"]["max_channel"]).astype(np.uint8)
                else:
                    matte = (np.clip(alpha, 0, 1) * cfg["contrast"]["max_channel"]).astype(np.uint8)
            enc_base.stdin.write(out.tobytes())
            if enc_mask:
                enc_mask.stdin.write(matte.tobytes() if matte is not None else black)
    finally:
        cap.release()
        for p in (enc_base, enc_mask):
            if p:
                p.stdin.close()
                p.wait()
    return base, (mask if has_mask else None)
