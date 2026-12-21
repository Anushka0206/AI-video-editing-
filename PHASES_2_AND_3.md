# Phases 2 and 3

The ZIP is cumulative. Apply it over a copy of the original checkpoint or the Phase 1 checkout. It contains the full replacement files, the tests, both scene templates in one local HyperFrames module, and an offline response for the bundled sample.

## PowerShell commands

Run from the project directory containing `run.py`. Use the checkpoint README to set up Python, FFmpeg, Node, the HyperFrames browser, and MODNet if they are missing.

```powershell
$patch = 'C:\path\to\video-editor-phases-2-and-3.zip'
Expand-Archive -LiteralPath $patch -DestinationPath $PWD.Path -Force
$editorPython = Join-Path $PWD '.venv\Scripts\python.exe'
$env:HYPERFRAMES_CACHE_DIR = Join-Path $PWD 'output\browser'
$env:HYPERFRAMES_NO_TELEMETRY = '1'

& $editorPython -m pytest -k 'not test_env_file'

# Build the version 2 plans from the sample transcript and offline response.
& $editorPython run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 2301 --ai-mock tests\data\ai_answer.json --plan-only
$folder = Join-Path $PWD 'output\clip_finance_2301'
$edit = Get-Content (Join-Path $folder 'editorial_plan.json') -Raw | ConvertFrom-Json
$edit.decisions | Select-Object @{n='Id';e={$_.event.id}}, status, start, end, reason

# Render and run QC using the saved editorial plan and its sibling plan.json.
& $editorPython run.py --video samples\clip.mp4 --from-plan output\clip_finance_2301\editorial_plan.json --mask-model modnet
$result = Join-Path $PWD 'output\clip_finance_2301_rebuild'
Get-Content (Join-Path $result 'qc.json') -Raw
Get-Item (Join-Path $result 'final.mp4')
```

To render a saved Phase 1 editorial plan with pending scene requests, keep its sibling `plan.json` beside it and supply the original timing file. Change the run folder below if you used another seed.

```powershell
& $editorPython run.py --video samples\clip.mp4 --timing samples\timing.json --from-plan output\clip_finance_1201\editorial_plan.json --mask-model modnet
```

After changing scene requests or transitions, regenerate the plans with `--ai-mock` and the edited response JSON. The rendered replay uses the saved scene placements and frame numbers in the sibling `plan.json`. Version 1 render plans can still be opened directly with `--from-plan`.

## Sample details

- The generic comment card overlays the speaker from 7.200 to 10.333 seconds. Its dialogue appears on the corresponding spoken words.
- The fullscreen mirror illustration runs from 13.833 to 16.833 seconds. The first and last nine frames each form a wipe between the illustration and the source. Captions remain on top and source audio continues throughout.
- The scene layer has separate QC for alpha coverage, permitted wipe boundaries, scene timing and face clearance for the inset. Existing front, caption, behind-person, stream and audio checks run as before.
- The PowerShell test command excludes the original environment-file test, which reads a temporary file named `.env`. Both sample commands run without an AI provider or project environment file.

## Verification

On Windows with Python 3.12, 99 tests passed and one environment-file test was excluded. HyperFrames lint reported zero errors and warnings for the generated scene project. The saved Phase 1 editorial plan compiled with its original timing file, and the original version 1 render plan loaded. The new sample replay rendered all three graphics layers, generated the MODNet mask, and encoded a final MP4. QC passed, including all 508 scene-layer frames, and reported audio identical to the source.

Chrome capture was run outside the execution sandbox because Chrome startup was blocked inside it during Phase 1. No live AI call was made. The full render used the bundled clip and MODNet. Other source videos and a full BiRefNet render were outside this verification run.
