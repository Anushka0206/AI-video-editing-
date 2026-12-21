"""Browser crash handling. HyperFrames itself is replaced, so no browser is needed."""
from types import SimpleNamespace

import pytest

from pipeline import render


def fake(monkeypatch, tmp_path, codes, half_file=False):
    """codes: the exit code of each attempt. Returns the list of commands that were run."""
    exe = tmp_path / "node_modules" / ".bin"
    exe.mkdir(parents=True)
    for name in ("hyperframes", "hyperframes.cmd"):
        (exe / name).touch()
    monkeypatch.setattr(render, "ROOT", tmp_path)
    calls, left = [], iter(codes)

    def run(cmd, **kw):
        code, out = next(left), tmp_path / "g.webm"
        calls.append((cmd, out.exists()))
        if code == 0 or half_file:
            out.write_bytes(b"x")
        return SimpleNamespace(returncode=code, stdout="", stderr=f"crash {code}")
    monkeypatch.setattr(render.subprocess, "run", run)
    return calls


def test_good_render_runs_once(monkeypatch, tmp_path, rules):
    calls = fake(monkeypatch, tmp_path, [0])
    render.render(tmp_path, tmp_path / "g.webm", rules, 2)
    assert len(calls) == 1 and "--low-memory-mode" not in calls[0][0]


def test_browser_crash_is_retried_in_safe_mode(monkeypatch, tmp_path, rules, capsys):
    calls = fake(monkeypatch, tmp_path, [0x80000003, 0], half_file=True)
    render.render(tmp_path, tmp_path / "g.webm", rules, 2)
    cmd, old_file = calls[1]
    assert len(calls) == 2 and set(render.SAFE) <= set(cmd) and cmd.count("--workers") == 1
    assert not old_file  # the half-written file of the crash is gone
    assert "safe mode" in capsys.readouterr().out


def test_two_crashes_report_both_errors(monkeypatch, tmp_path, rules):
    calls = fake(monkeypatch, tmp_path, [-2147483645, 1], half_file=True)
    with pytest.raises(RuntimeError, match="(?s)0x80000003.*crash 1"):
        render.render(tmp_path, tmp_path / "g.webm", rules, 2)
    assert len(calls) == 2
