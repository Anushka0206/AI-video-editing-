"""Run the input analysis of --mode edit on every samples/eval/*.mp4 and print one table. No AI, no rendering, no transcription.

    python tools/eval_inputs.py                 # all clips in samples/eval/
    python tools/eval_inputs.py --max-seconds 30 --json out.json

Optional samples/eval/labels.json says what is true about each clip, then the PASS / FAIL columns appear:
{ "clip_a.mp4": {"people": 2, "cameras": 2, "near_face": ["microphone"], "no_near_face": false, "watermark": null, "cuts": 2} }
- people / cameras / cuts: the expected number; near_face: labels that must be found (in any shot); no_near_face: true = nothing may be found;
- watermark is NOT checked yet (postponed to group K). Keys that are left out are not checked.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import edit_config, edit_mode, schema  # noqa: E402
from run import analyse_cached  # noqa: E402


def plain_step(name, fn, *args, **kwargs):
    return fn(*args, **kwargs)


def row_for(video, rules, cfg, max_seconds, tools, segmenter):
    start = time.perf_counter()
    _, report, faces, shots, fr = edit_mode.analyse_inputs(video, rules, cfg, plain_step, analyse_cached, max_seconds, tools=tools, segmenter=segmenter)
    loud = report["loudness"]
    return dict(file=video.name, size=f"{report['width']}x{report['height']}", cuts=len(report["existing_cuts"]), lufs=None if not loud else loud["lufs"], noise_db=(report["noise"] or {}).get("noise_floor_db"),
                people=report["speakers"]["people"], cameras=report["cameras"]["cameras"], watermark="not checked (group K)" if not report["burned_in_text"].get("enabled", True) else ("yes" if report["burned_in_text"]["found"] else "no"),
                near_face=[[f"{o['label']}{'?' if o['uncertain'] else ''}" for o in s["near_face"]] for s in fr["shots"]], camera_groups=[s["camera"] for s in fr["shots"]],
                detector="YOLO-World" if any(o["source"] == "YOLO-World" for s in fr["shots"] for o in s["near_face"]) or tools != "auto" else "fallback/none",
                seconds=round(time.perf_counter() - start, 1), manual=bool(report.get("manual_override")))


def judge(row, want):
    """{check: 'PASS'|'FAIL'} for the keys present in the labels."""
    out = {}
    for key in ("people", "cameras", "cuts"):
        if key in want:
            out[key] = "PASS" if row[key] == want[key] else f"FAIL (got {row[key]})"
    found = {label.rstrip("?") for shot in row["near_face"] for label in shot}
    if "near_face" in want:
        missing = [w for w in want["near_face"] if w not in found]
        out["near_face"] = "PASS" if not missing else f"FAIL (missing {missing})"
    if want.get("no_near_face"):
        out["no_near_face"] = "PASS" if not found else f"FAIL (found {sorted(found)})"
    return out


def table(rows, verdicts):
    head = ["file", "size", "cuts", "LUFS", "noise dB", "people", "cameras", "camera per shot", "watermark", "near the face per shot", "s"]
    body = [[r["file"], r["size"], r["cuts"], r["lufs"], r["noise_db"], r["people"], r["cameras"], "".join(str(c or "-") for c in r["camera_groups"]), r["watermark"],
             " | ".join(",".join(s) or "-" for s in r["near_face"]), r["seconds"]] for r in rows]
    if any(verdicts):
        head.append("labels")
        for b, v in zip(body, verdicts):
            b.append("; ".join(f"{k}: {x}" for k, x in v.items()) or "-")
    cells = [head] + [[str(c) for c in b] for b in body]
    widths = [max(len(r[i]) for r in cells) for i in range(len(head))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in cells)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, default=ROOT / "samples" / "eval")
    ap.add_argument("--max-seconds", type=float)
    ap.add_argument("--json", type=Path, help="also write the rows here")
    a = ap.parse_args(argv)
    videos = sorted(a.folder.glob("*.mp4"))
    if not videos:
        print(f"no .mp4 files in {a.folder}: put the eval clips there (handheld, clip-on mic, silver mic, hand or phone near the mouth, no watermark, outdoor, Hindi, 3 people ...)")
        return 1
    labels_file = a.folder / "labels.json"
    labels = json.loads(labels_file.read_text(encoding="utf-8")) if labels_file.exists() else {}
    cfg, rules = edit_config.load(), schema.load_rules()
    rows = []
    for v in videos:
        try:
            rows.append(row_for(v, rules, cfg, a.max_seconds, "auto", "auto"))
        except Exception as e:  # one broken clip must not hide the others
            rows.append(dict(file=v.name, size="error", cuts="", lufs=None, noise_db=None, people="", cameras="", camera_groups=[], watermark=str(e)[:60], near_face=[], seconds=0, detector=""))
    verdicts = [judge(r, labels.get(r["file"], {})) for r in rows]
    print(table(rows, verdicts))
    print(f"\nobject detector: {rows[0].get('detector')}; cuts, people, cameras and near-the-face objects are what the edit will use.")
    if a.json:
        a.json.write_text(json.dumps(dict(rows=rows, verdicts=verdicts), indent=1), encoding="utf-8")
    failed = [f"{r['file']}: {k} {x}" for r, v in zip(rows, verdicts) for k, x in v.items() if x.startswith("FAIL")]
    for f in failed:
        print("FAIL", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
