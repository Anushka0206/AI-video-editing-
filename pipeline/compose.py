"""Stage 7: OpenCV zoom/reframe/transitions, then FFmpeg stacks the layers:
base video -> back graphics -> person (base + mask) -> front graphics + captions -> original audio."""
import subprocess

import cv2
import numpy as np

from . import geom, media


def transition(plan, t, rules):
    return geom.transition_state(geom.segment_at(plan.segments, t), t, rules["graphics"]["transition"]["duration"])


def reframe(frame, plan, t, rules, size=None):
    """Zoom/reframe only. The person mask uses the same function at a smaller size."""
    W, H = size or (plan.width, plan.height)
    sh, sw = frame.shape[:2]
    x, y, w, h = geom.window(geom.segment_at(plan.segments, t), t, sw, sh, rules)
    kx, ky = W / w, H / h
    # the 0.5 terms line up pixel centres, so there is no half-pixel shift
    m = np.float32([[kx, 0, (0.5 - x) * kx - 0.5], [0, ky, (0.5 - y) * ky - 0.5]])
    return cv2.warpAffine(frame, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def motion_blur(image, plan, t, rules):
    cfg, strength = transition(plan, t, rules)
    px = int(cfg["blur_px"] * strength) if cfg else 0
    return cv2.blur(image, (px, 1)) if px > 1 else image


def camera_frame(frame, plan, t, rules):
    out = motion_blur(reframe(frame, plan, t, rules), plan, t, rules)
    cfg, strength = transition(plan, t, rules)
    if cfg and cfg["flash"] * strength > 0.01:
        a = cfg["flash"] * strength
        out = cv2.addWeighted(out, 1 - a, np.full_like(out, 255), a, 0)
    return out


LAYER_ORDER = ("back", "mask", "scene", "front")


def layer_inputs(layers, seek=None):
    """Use the same layer ordering as the filter graph. VP9 needs libvpx-vp9 to decode alpha."""
    args = []
    for name in LAYER_ORDER:
        if name in layers:
            args += (["-ss", f"{seek:.4f}"] if seek is not None else []) + (["-c:v", "libvpx-vp9"] if str(layers[name]).endswith(".webm") else []) + ["-i", str(layers[name])]
    return args


def filter_graph(layers, lut=None):
    colour = f"lut3d=file='{str(lut).replace(chr(92), '/').replace(':', chr(92) + ':')}'," if lut else ""
    over = "overlay=format=gbrp:eof_action=pass"
    index = {name: i for i, name in enumerate((n for n in LAYER_ORDER if n in layers), 1)}
    graph = [f"[{i}:v]setpts=PTS-STARTPTS[{name}]" for name, i in index.items()]
    base = "base"
    if "back" in layers:
        graph.extend([f"[0:v]{colour}format=gbrp,split[base][copy]",
                      f"[base][back]{over}[with_back]",
                      "[mask]scale=in_range=pc:out_range=pc,format=gray[matte]",
                      "[copy][matte]alphamerge[person]", f"[with_back][person]{over}[with_person]"])
        base = "with_person"
    else:
        graph.append(f"[0:v]{colour}format=gbrp[base]")
    if "scene" in layers:
        graph.append(f"[{base}][scene]{over}[with_scene]")
        base = "with_scene"
    graph.append(f"[{base}][front]{over}")
    return ";".join(graph)


def stills(video, plan, layers, times, folder, rules, lut=None):
    """Finished single frames through the same filter graph as the full video, without encoding it."""
    info, paths, wanted = media.probe(video), [], {round(t * plan.fps): n for n, t in enumerate(times, 1)}
    for i, frame in enumerate(media.frames(video, plan.fps, info["width"], info["height"])):
        if i in wanted:
            base, out = folder / f"still_{wanted[i]}_base.png", folder / f"still_{wanted[i]}.png"
            cv2.imencode(".png", camera_frame(frame, plan, i / plan.fps, rules))[1].tofile(str(base))
            media.run(["ffmpeg", "-y", "-v", "error", "-i", base, *layer_inputs(layers, i / plan.fps), "-filter_complex", filter_graph(layers, lut) + "[v]",
                       "-map", "[v]", "-frames:v", "1", out])
            base.unlink()
            paths.append(out)
        if i >= max(wanted):
            break
    return paths


def compose(video, plan, layers, out, rules, lut=None):
    info, cfg, size = media.probe(video), rules["export"], f"{plan.width}x{plan.height}"
    graph = filter_graph(layers, lut) + ",scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", size, "-r", str(plan.fps), "-i", "-", *layer_inputs(layers),
           "-i", str(video), "-filter_complex", graph, "-map", "[v]", "-map", f"{len(layers) + 1}:a:0?", "-t", str(plan.duration),
           "-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]), "-maxrate", cfg["maxrate"], "-bufsize", cfg["bufsize"],
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-r", str(plan.fps)]
    # AAC is copied bit for bit; anything else cannot go into an Instagram MP4 and is converted
    cmd += ["-c:a", "copy"] if info["audio"] and info["audio"]["codec_name"] == "aac" else ["-c:a", "aac", "-b:a", cfg["audio_bitrate"]]
    enc = subprocess.Popen(cmd + ["-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    total, i, last = round(plan.duration * plan.fps), 0, None
    try:
        for frame in media.frames(video, plan.fps, info["width"], info["height"]):
            if i >= total:
                break
            last = frame
            enc.stdin.write(camera_frame(frame, plan, i / plan.fps, rules).tobytes())
            i += 1
        while last is not None and i < total:
            enc.stdin.write(camera_frame(last, plan, i / plan.fps, rules).tobytes())
            i += 1
        enc.stdin.close()
    except (BrokenPipeError, OSError):
        pass  # FFmpeg stopped early; its exit code below says why
    if enc.wait():
        raise RuntimeError("FFmpeg could not write the final video (see the message above)")
