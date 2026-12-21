"""Small FFmpeg helpers. FFmpeg decodes everything, so phone rotation and variable frame rates are handled once, here."""
import json
import subprocess

import numpy as np


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]} failed: {r.stderr.decode('utf-8', 'replace')[-1500:]}")
    return r.stdout


def probe(path):
    """Display size (after rotation), duration and the raw stream info."""
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not video:
        raise ValueError(f"{path}: no video stream")
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    turn = next((d["rotation"] for d in video.get("side_data_list", []) if "rotation" in d), video.get("tags", {}).get("rotate", 0))
    w, h = video["width"], video["height"]
    if round(abs(float(turn))) % 180 == 90:
        w, h = h, w
    return dict(width=w, height=h, duration=float(video.get("duration") or info["format"]["duration"]), video=video, audio=audio)


def frames(path, fps, width, height, pix_fmt="bgr24", max_seconds=None, filters=""):
    """Yield frames at a constant frame rate. Frame i is at time i / fps."""
    channels = {"bgr24": 3, "rgb24": 3, "gray": 1}[pix_fmt]
    cmd = ["ffmpeg", "-v", "error"]
    if str(path).endswith(".webm"):
        cmd += ["-c:v", "libvpx-vp9"]  # the default VP9 decoder drops the transparency
    cmd += ["-i", str(path)]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd += ["-map", "0:v:0", "-vf", f"{filters}fps={fps},scale={width}:{height}:flags=bicubic", "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = width * height * channels
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape((height, width, channels) if channels > 1 else (height, width))
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
        proc.wait()
