# Phase 1 planning upgrade

Extract this ZIP over the root of a copy of the original checkpoint, in the directory that contains `run.py`. The archive contains full replacement files, the offline sample response, and this guide. Retain the original assets, templates, dependencies, sample media, and other tests.

## PowerShell

Run from the checkpoint root. The commands assume the checkpoint's Python environment is installed. Follow the original README for dependency setup if needed.

```powershell
$patch = 'C:\path\to\video-editor-phase-1.zip'
Expand-Archive -LiteralPath $patch -DestinationPath $PWD.Path -Force
$editorPython = Join-Path $PWD '.venv\Scripts\python.exe'

& $editorPython -m pytest -k 'not test_env_file'

& $editorPython run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 1201 --ai-mock tests\data\ai_answer.json --plan-only
$runDir = Join-Path $PWD 'output\clip_finance_1201'
$editorial = Get-Content (Join-Path $runDir 'editorial_plan.json') -Raw | ConvertFrom-Json
$editorial.decisions | Select-Object @{n='Id';e={$_.event.id}}, status, start, peak, end, reason

& $editorPython run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 1202 --no-ai --plan-only

# Check that an existing version 1 plan still loads.
& $editorPython run.py --video samples\clip.mp4 --from-plan output\clip_finance_105\plan.json --plan-only
```

The test selection skips the checkpoint's environment-file test, which creates and reads a temporary file named `.env`. The Phase 1 tests verify that offline planning never calls the environment loader.

To render the mock plan when your local HyperFrames browser and MODNet weights are installed, run this from the same directory.

```powershell
$env:HYPERFRAMES_CACHE_DIR = Join-Path $PWD 'output\browser'
$env:HYPERFRAMES_NO_TELEMETRY = '1'
& $editorPython run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 1201 --ai-mock tests\data\ai_answer.json --mask-model modnet
```

## Reading the results

- `editorial_plan.json` records version 2 requests, their timing and their disposition. Word IDs are zero-based indices after timing normalization. A span's first and last IDs are inclusive.
- `plan.json` is the version 1 projection consumed by the renderer and replay commands. It contains the placed overlays, camera segments, captions, and automatic fallback choices. Replay uses this file.
- `choices.json` records the validated director response. Validation warnings also appear in the plans. Invalid entries fall back to local rules. Omitted overlay candidates use local defaults. A reasoned `keep: false` removes a candidate, and an explicit `hook_line: null` declines the hook.
- With the bundled mock response, the two native cuts stay plain, and the punch-in on “action” peaks at 5.566667 seconds. The comment mockup, mirror illustration, and entry wipe are pending. They require future rendering work and do not appear in the version 1 projection.

## Verification

On Windows with the checkpoint's Python 3.12 environment, 92 tests passed and the environment-file test was excluded. The mock plan, rulebook plan, and replay of the saved version 1 plan all completed.

The full mock sample completed through HyperFrames, MODNet, FFmpeg, and QC. QC reported no unsafe-zone or face-overlap frames and confirmed that the AAC audio was identical to the source. Chrome could not start capture inside the execution sandbox. The offline render succeeded on retry outside that sandbox.

Provider requests were tested with mocked HTTP responses. No live AI call was made and no project environment file was read. Fullscreen scenes, UI mockups, and scene transitions were tested as planning records. Their visual rendering is outside Phase 1.

