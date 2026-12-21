"""Compose + QC on small generated clips. No browser needed: FFmpeg draws the stand-in graphics layer."""
import subprocess

import numpy as np
import pytest
from conftest import make_faces

from pipeline import compose, media, qc, schema

SECONDS = 2


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def clip(path, size="1080x1920", rate="30", audio="aac"):
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={SECONDS}", "-f", "lavfi", "-i", f"sine=440:d={SECONDS}", "-c:v", "libx264",
           "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", audio, path)
    return path


def layer(path, box):
    x0, y0, x1, y1 = box
    ffmpeg("-f", "lavfi", "-i", f"color=black@0:s=1080x1920:r=30:d={SECONDS},format=rgba", "-vf",
           f"drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color=red@1:t=fill:replace=1", "-c:v", "qtrle", path)
    return path


def make_plan(box=(100, 1170, 980, 1390), transition=None):
    profile = schema.load_style("finance")
    style = schema.Style(profile="finance", colour_set="navy_gold", colours=profile.colour_sets["navy_gold"].model_dump(), fonts=profile.fonts, icon_source="tabler",
                         speed=1, animation="smooth", layout="center", captions="clean", transition="zoom_punch")
    item = schema.Item(id="stat_card_1", kind="stat_card", start=0, end=SECONDS, box=box, position="graphics", template="panel_bar", animation="smooth", data={})
    return schema.Plan(seed=1, width=1080, height=1920, fps=30, duration=SECONDS, style=style, items=[item], captions=[], choices=schema.Choices(), segments=[
        schema.Segment(start=0, end=1, cx=.5, cy=.5), schema.Segment(start=1, end=SECONDS, cx=.5, cy=.5, transition=transition)])


LAYOUT = dict(items=[dict(id="stat_card_1", min_px=40)], captions_min_px=None)


def check(tmp_path, rules, video, box, face=None, plan=None):
    plan, gfx, final = plan or make_plan(), layer(tmp_path / "g.mov", box), tmp_path / "final.mp4"
    compose.compose(video, plan, {"front":gfx}, final, rules)
    info = media.probe(video)
    return final, qc.run(final, video, {"front":gfx}, plan, make_faces(face, SECONDS, info["width"], info["height"]), LAYOUT, rules, tmp_path / "sheet.jpg")


def test_good_video_passes_and_audio_is_untouched(tmp_path, rules):
    final, report = check(tmp_path, rules, clip(tmp_path / "in.mp4"), (100, 1170, 980, 1390), (.35, .15, .65, .35), make_plan(transition="whip_blur"))
    assert report.passed, report.failures
    assert report.checks["stream"]["audio"] == "identical to the source" and (tmp_path / "sheet.jpg").exists()


@pytest.mark.parametrize("box, face, words", [
    ((100, 1500, 980, 1700), None, "unsafe zone"), ((0, 1170, 300, 1390), None, "unsafe zone"), ((300, 400, 700, 600), (.35, .15, .65, .35), "padded face")])
def test_qc_catches_bad_graphics(tmp_path, rules, box, face, words):
    _, report = check(tmp_path, rules, clip(tmp_path / "in.mp4"), box, face)
    assert not report.passed and any(words in f for f in report.failures)


@pytest.mark.parametrize("size, rate, audio", [("1280x720", "25", "aac"), ("720x1280", "60", "libmp3lame")])
def test_other_sources_become_a_vertical_30fps_reel(tmp_path, rules, size, rate, audio):
    final, report = check(tmp_path, rules, clip(tmp_path / "in.mp4", size, rate, audio), (100, 1170, 980, 1390))
    assert report.passed, report.failures


def test_rotated_phone_clip_is_upright(tmp_path, rules):
    flat = clip(tmp_path / "flat.mp4", "1280x720")
    ffmpeg("-display_rotation", "90", "-i", flat, "-c", "copy", tmp_path / "phone.mp4")
    info = media.probe(tmp_path / "phone.mp4")
    assert (info["width"], info["height"]) == (720, 1280)
    final, report = check(tmp_path, rules, tmp_path / "phone.mp4", (100, 1170, 980, 1390))
    assert report.passed, report.failures
    want = next(media.frames(tmp_path / "phone.mp4", 30, 270, 480)).astype(int)
    got = next(media.frames(final, 30, 270, 480)).astype(int)
    assert np.abs(want[:280] - got[:280]).mean() < 12  # same picture, above the graphics


def test_lut_path_with_drive_letter(tmp_path, rules):
    lut = tmp_path / "invert.cube"
    rows = [f"{1 - r} {1 - g} {1 - b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
    lut.write_text("LUT_3D_SIZE 2\n" + "\n".join(rows))
    video, gfx = clip(tmp_path / "in.mp4"), layer(tmp_path / "g.mov", (100, 1170, 980, 1390))
    compose.compose(video, make_plan(), {"front":gfx}, tmp_path / "f.mp4", rules, lut)
    a, b = (next(media.frames(p, 30, 270, 480)).astype(int) for p in (video, tmp_path / "f.mp4"))
    assert np.abs(255 - a[:280] - b[:280]).mean() < 15


@pytest.mark.parametrize("person, readable", [((0, 1000, 1080, 1920), True), ((400, 560, 700, 1920), False)])
def test_qc_measures_each_title_line(tmp_path, rules, person, readable):
    """The person covers 38% of line 2 only: 19% of the whole title, which an average would let through."""
    plan = make_plan(box=(80, 400, 1000, 680))
    plan.items[0] = plan.items[0].model_copy(update=dict(id="t", kind="hook_title", layer="back", data=dict(lines=["ONE", "TWO"])))
    gfx, mask, fails = layer(tmp_path / "g.mov", (140, 420, 940, 660)), tmp_path / "m.mp4", []
    x0, y0, x1, y1 = person
    ffmpeg("-f", "lavfi", "-i", f"color=black:s=1080x1920:r=30:d={SECONDS}", "-vf", f"drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color=white:t=fill", mask)
    out = qc.scan_layer(gfx, plan, make_faces(None, SECONDS), rules, fails, "back", mask, {"t": 120})
    assert out["hidden_by_person"]["t"]["ONE"] == 0
    assert (not fails) if readable else (len(fails) == 1 and '"TWO"' in fails[0])


@pytest.mark.parametrize("fault", [None, "coverage", "leak", "short"])
def test_scene_qc_checks_wipe_alpha_and_outside_frames(monkeypatch, rules, fault):
    fps, w, h = 30, 270, 480
    plan = make_plan()
    plan.scenes = [schema.RenderScene(id="mirror", template="mirror_illustration", start_frame=1, end_frame=9,
        entry_frames=2, exit_frames=2, box=(0, 0, 1080, 1920), content_box=(120, 980, 950, 1210), font_px=70,
        lines=[[schema.CaptionWord(text="mirror", start=.10, end=.15)]])]
    frames = [np.zeros((h, w), np.uint8) for _ in range(10)]
    frames[2][:, :w // 2] = 255
    for i in range(3, 8):
        frames[i][:] = 255
    frames[8][:, w // 2:] = 255
    if fault == "coverage":
        frames[3][200:220, 100:150] = 0
    elif fault == "leak":
        frames[2][200:220, 200:220] = 255
    elif fault == "short":
        frames = frames[:8]
    monkeypatch.setattr(media, "frames", lambda *_args, **_kwargs: iter(frames))
    failures = []
    result = qc.scan_scenes("scene.webm", plan, make_faces(seconds=2), rules, failures)
    assert bool(failures) is (fault is not None)
    assert result["coverage_error_frames"] == int(fault == "coverage")
    assert result["outside_scene_frames"] == int(fault == "leak")


def test_ffmpeg_stacks_scene_above_person_and_below_front():
    graph = compose.filter_graph({"scene": "s.webm", "back": "b.webm", "mask": "m.mp4", "front": "f.webm"})
    assert "[3:v]setpts=PTS-STARTPTS[scene]" in graph
    assert "[with_person][scene]overlay=" in graph and graph.endswith("[with_scene][front]overlay=format=gbrp:eof_action=pass")
