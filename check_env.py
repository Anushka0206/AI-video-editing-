"""Milestone 1: is this PC ready?
  python check_env.py            versions, packages, assets, sample files
  python check_env.py --smoke    the same + a 6-second render: transparent graphics -> overlay -> MP4
"""
import argparse, importlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config" / "env.json").read_text(encoding="utf-8"))
FAILS = []


def report(ok, name, detail=""):
    print(f"[{'OK  ' if ok else 'FAIL'}] {name}  {detail}")
    if not ok:
        FAILS.append(name)
    return ok


def version_tuple(text):
    m = re.search(r"(\d+)\.(\d+)", text)
    return (int(m[1]), int(m[2])) if m else None


def check_versions():
    need = CFG["min_versions"]
    found = {"python": sys.version.split()[0]}
    for tool, flag in (("node", "--version"), ("ffmpeg", "-version"), ("ffprobe", "-version")):
        exe = shutil.which(tool)
        found[tool] = subprocess.run([exe, flag], capture_output=True, text=True).stdout.split("\n")[0] if exe else "not found in PATH"
    for tool, text in found.items():
        # FFmpeg nightly builds have no x.y number ("N-1234-..."); accept them
        v = version_tuple(text.split("Copyright")[0])
        ok = v >= version_tuple(need[tool]) if v else "version N-" in text
        report(ok, tool, f"{text[:60]}  (need {need[tool]}+)")


def check_packages():
    for name in CFG["python_packages"]:
        try:
            report(True, f"python: {name}", getattr(importlib.import_module(name), "__version__", ""))
        except Exception as e:
            report(False, f"python: {name}", f"{e}  -> pip install -r requirements.txt")
    pkg = ROOT / "node_modules" / "hyperframes" / "package.json"
    report(pkg.exists(), "node: hyperframes", json.loads(pkg.read_text(encoding="utf-8"))["version"] if pkg.exists() else "-> npm install")


def check_files():
    for f in ("assets/vendor/gsap.min.js", "assets/vendor/lottie_light.min.js", "assets/fonts/Poppins-Bold.ttf", "assets/fonts/Mukta-Bold.ttf",
              "assets/icons/money.svg", "assets/lottie/money.json"):
        report((ROOT / f).exists(), f)
    for f in ("samples/clip.mp4", "samples/timing.json"):  # not needed for the smoke test, so only a note
        print(f"[{'OK  ' if (ROOT / f).exists() else 'NOTE'}] {f}  {'' if (ROOT / f).exists() else 'put your file here before milestone 3'}")


def run(cmd, timeout):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed:\n{(r.stderr or r.stdout)[-1500:]}")
    return r.stdout


def read_frame(path, t, pix_fmt, channels, s):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", pix_fmt, "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(s["height"], s["width"], channels)


def smoke():
    s = CFG["smoke"]
    out = ROOT / "output" / "smoke"
    proj = out / "project"
    proj.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "tests" / "smoke_project", proj, dirs_exist_ok=True)
    shutil.copytree(ROOT / "assets" / "vendor", proj / "assets" / "vendor", dirs_exist_ok=True)
    gfx, base, final = out / "graphics.mov", out / "base.mp4", out / "final.mp4"

    t = time.perf_counter()
    hf = ROOT / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    run([hf, "render", proj, "--format", "mov", "--quality", s["quality"], "--workers", s["workers"], "--quiet", "-o", gfx], s["render_timeout_s"])
    report(gfx.exists(), "smoke: HyperFrames render", f"{time.perf_counter() - t:.0f}s")

    x0, y0, x1, y1 = s["card_box"]
    alpha = read_frame(gfx, s["check_at_s"], "rgba", 4, s)[:, :, 3]
    report(alpha[:y0 - 80].max() == 0, "smoke: background is transparent")
    report(alpha[(y0 + y1) // 2, x0 + 20:x1 - 20].min() > 240, "smoke: card is solid")

    # A generated test clip with a tone, so this works without any sample video
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={s['width']}x{s['height']}:r={s['fps']}:d={s['seconds']}",
         "-f", "lavfi", "-i", f"sine=440:d={s['seconds']}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", base], 120)
    run(["ffmpeg", "-y", "-v", "error", "-i", base, "-i", gfx, "-filter_complex", "[0:v][1:v]overlay=format=auto[v]", "-map", "[v]", "-map", "0:a",
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", final], 120)

    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", final], 30))
    v = next(x for x in info["streams"] if x["codec_type"] == "video")
    dur = float(info["format"]["duration"])
    report((v["width"], v["height"]) == (s["width"], s["height"]), "smoke: size", f"{v['width']}x{v['height']}")
    report(abs(dur - s["seconds"]) <= s["duration_tolerance_s"], "smoke: duration", f"{dur:.2f}s")
    report(any(x["codec_type"] == "audio" for x in info["streams"]), "smoke: audio kept")
    import cv2
    cv2.imwrite(str(out / "frame.jpg"), read_frame(final, s["check_at_s"], "bgr24", 3, s))
    print(f"\nLook at: {final}\n         {out / 'frame.jpg'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    check_versions()
    check_packages()
    check_files()
    if args.smoke and not FAILS:
        try:
            smoke()
        except Exception as e:
            report(False, "smoke test", str(e))
    elif args.smoke:
        print("\nSmoke test skipped: fix the FAIL lines first.")
    print("\nRESULT:", "FAILED -> " + ", ".join(FAILS) if FAILS else "ALL OK")
    sys.exit(1 if FAILS else 0)
