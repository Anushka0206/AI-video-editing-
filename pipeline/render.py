"""Stage 6: HyperFrames renders the transparent layers: graphics_back.webm (only if needed) and graphics_front.webm."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .schema import ROOT

# One browser, no GPU, plain screenshots: slower, but survives most Chrome capture crashes (for example exit 0x80000003)
SAFE = ["--workers", "1", "--low-memory-mode", "--no-browser-gpu"]


def render(project, out, rules, workers):
    os.environ.setdefault("HYPERFRAMES_NO_TELEMETRY","1")
    os.environ.setdefault("HYPERFRAMES_CACHE_DIR",str(ROOT/"output"/"browser"))
    cfg = rules["render"]
    exe = ROOT / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    if not exe.exists():
        raise RuntimeError("HyperFrames is not installed: run  npm install")
    base = [str(exe), "render", str(project), "--format", "webm", "--fps", str(rules["frame"]["fps"]), "--quality", cfg["quality"], "--quiet", "-o", str(out)]
    errors = []
    for name, flags in (("normal", ["--workers", str(workers)]), ("safe mode", SAFE)):
        out.unlink(missing_ok=True)  # a crashed attempt can leave half a file
        r = subprocess.run(base + flags, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=cfg["timeout_s"])
        if r.returncode == 0 and out.exists():
            return
        errors.append(f"{name} (exit {r.returncode & 0xFFFFFFFF:#x}):\n{(r.stderr or r.stdout)[-1500:]}")
        if name == "normal":
            print(f"WARNING: {out.stem}: browser render failed, trying once more in safe mode (slower)", flush=True)
    raise RuntimeError("HyperFrames render failed twice.\n" + "\n".join(errors))


def render_layers(projects, folder, rules):
    """projects: {"front": folder, "back": folder}. HyperFrames runs one render at a time, so the second layer waits for the first."""
    out = {name: folder / f"graphics_{name}.webm" for name in projects}
    for f in out.values():
        f.unlink(missing_ok=True)
    with ThreadPoolExecutor() as pool:
        jobs = [pool.submit(render, projects[n], out[n], rules, rules["render"]["workers" if n == "front" else "back_workers"]) for n in projects]
        for j in jobs:
            j.result()
    return out
