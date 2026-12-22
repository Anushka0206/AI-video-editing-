# Video editor v2 • Windows checkpoint
Extract to a fresh folder. Keep your original project and local API key separate. Run these commands from the folder containing run.py. Python 3.11 was used here. FFmpeg and ffprobe must be on PATH. Use Node 22.19 or newer.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
$env:HYPERFRAMES_CACHE_DIR = Join-Path $PWD 'output\browser'
$env:HYPERFRAMES_NO_TELEMETRY = '1'
.\node_modules\.bin\hyperframes.cmd browser ensure
.\.venv\Scripts\python.exe fetch_model.py modnet
.\.venv\Scripts\python.exe fetch_model.py birefnet
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 101 --no-ai --plan-only
.\.venv\Scripts\python.exe run.py --video samples\clip.mp4 --timing samples\timing.json --style finance --seed 101 --no-ai --stills
# Only after the 3 stills are generated successfully
.\.venv\Scripts\python.exe run.py --video samples\clip.mp4 --encode output\clip_finance_101
~~~

If BiRefNet download fails, MODNet will be used when installed. The weights are separate and hash checked. If both are missing the editor tries MediaPipe. For another video pass its path and matching timing JSON. Reuse timing only for an identical edit. Place the real 1080 source at samples/clip_1080.mp4 when available.

## AI and editing
Remove --no-ai to let a DeepSeek model choose the graphics. config/ai.json selects the provider: openrouter (OPENROUTER_API_KEY, the current setting) or deepseek (DEEPSEEK_API_KEY). Put the key in .env. That sends text to the provider and may incur charges. Frames are disabled by default. A missing key uses local rules with a warning. Review output/<run>/choices.json, candidates.json, plan.json, layout.json, mask.timing.json and qc.json. Use a fresh seed or folder after changing inputs. Inspect any caption placement warnings before publishing. The previous long reference guide is in REFERENCE.md. The executable editorial prompt is rulebook.md plus sections 1–8 of that guide. Local heuristics are in pipeline/rulebook.py and make_plan.py. No Qwen weights or training are included.

## Scene mode
The AI cuts the whole talk into designed scenes: big type under the speaker, full-screen type, a phone with a quoted comment, and a blurred speaker behind large words. It also picks the words to zoom on.

~~~powershell
.\.venv\Scripts\python.exe run.py --mode scenes --video samples\my.mp4
~~~

Without --timing the words are taken from the video on this computer (faster-whisper large-v3-turbo; the 1.6 GB model is downloaded on first use) and saved as samples\my.words.json. Correct mistakes in that file and run again. --new-words listens again and replaces it. --language hi or en skips detection. A timing file made for another video is refused.

Each run asks the AI once, and a second time only if its answer has mistakes. Add --plan-only to see the scenes first. The cut is saved as output/<clip>_scenes_<number>/scenes.json. Edit it if needed and render it with --scenes-file <that file>, without an AI call. --no-ai uses a simple rotation of scenes that does not understand the text, and it is also used when the AI cannot be reached.

- scene_kit/guide.md: the instructions the AI gets. Change the editing taste here.
- scene_kit/templates/<name>: one folder per scene type. manifest.json tells the AI when to use it (use_for) and how long it may last. The AI is told about every folder found here, but a new folder also needs a build.js that adds T.<name>.
- scene_kit/themes/<name>.json: colours and the mood they suit. The AI picks one by name. If the accent is too close to the colours in the picture, the app picks another. --theme <name> overrides both. Only colour shares are sent, never a picture.
- scene_kit/icons: 65 Tabler icons (MIT). index.json gives each one its meaning for the AI, its movement, and trigger words that are used when the AI picks no picture. To add one, save a Tabler outline .svg here and add a line to index.json.
- scene_kit/library: 4,911 Tabler icons and 609 Noto animated emoji. The AI names a short concept, pipeline/scene_library.py searches names, tags and scene_kit/library/synonyms.json, and weak matches are refused. What was chosen, with its score, is in output/<run>/visuals.json. tools/import_library.py downloads the library again. Noto emoji are CC BY 4.0: credit Google when you publish.
- scene_kit/brand.json: fonts.
- pipeline/scene_visuals.py: pictures on the spoken word. An icon draws itself beside the face or above the text; a spoken number ("70 years") rolls on a full-screen scene. No icon covers a sharp face. Scenes files made before this feature render without pictures.
- pipeline/scene_director.py asks, checks and repairs the cut. pipeline/scene_video.py sets the type, moves the camera, renders and runs QC.

The AI answers with word numbers only, so the text on screen always comes from the timing file. If it chooses no blur moment, the first question in the talk gets it. Cutouts, LUTs and the --style presets are not used in this mode.

## Person cutout
Add --mask-model modnet for a fast cutout. The default BiRefNet is cleaner around furniture but took about 13 s per masked frame and 6.4 GB of memory on a 16-thread laptop CPU, against about 0.5 s for MODNet. If BiRefNet runs out of memory the editor falls back to MODNet.

## Titles behind the person
A title goes behind the person only if the head covers at most 10% of every line (plan_line_hidden in config/rules.json). The planner first moves it up, then tries one line, and otherwise puts it in front with a note. QC measures the finished layers and fails above 15% of any line (max_line_hidden).

## Browser crashes
If a HyperFrames render fails, it is tried once more in safe mode: one browser, no GPU, plain screenshots. If both fail, both errors are shown. HyperFrames runs one render at a time per user account, so a second run waits for the first.

## Verification boundary
Checked on Windows 11 with Python 3.12: the smoke render and one complete run (samples/clip.mp4, finance, seed 101, --no-ai, MODNet) finished and passed QC. Safe mode was checked by simulating a crash and rendering the smoke project in real Chrome. BiRefNet was checked on three single frames, not on a complete video. An earlier test machine crashed with 0x80000003 during capture; safe mode has not been tried there. Browser-free rendering is not included. The AI director was checked with one live call through OpenRouter (seed 104), and that video passed QC. Scene mode was checked on one 28 s English clip: the AI chose the scenes live, and the video rendered from that saved cut passed QC. Hindi text, other clips and a low face were checked only by tests or not at all. No 1080p source was tested. If no safe caption zone exists the planner warns and omits the affected caption. No guarantee of reference-style parity.

## Model provenance
- https://huggingface.co/ZhengPeng7/BiRefNet_lite (MIT), community ONNX export https://huggingface.co/onnx-community/BiRefNet_lite-ONNX (1024 square)
- https://github.com/ZHKKKe/MODNet/tree/master/onnx (Apache 2.0 project, portrait matting)
- https://api-docs.deepseek.com/quick_start/pricing and https://api-docs.deepseek.com/guides/json_mode
- Asset attribution in assets/CREDITS.md. Include credit for Google Noto Animated Emoji on publication.

## Edit mode (`--mode edit`, built group by group from EDITING_RULES.md)
`python run.py --mode edit --video samples/clip.mp4 --seed 1` runs the input check, the face and people report, the same-camera check, the speech tagger and writes `output/<video>_edit_<seed>/report.md` plus the JSON reports. Scene mode (`--mode scenes`) is unchanged.
- The AI tagger is the default. Before ANY live call (`dev.confirm_live_ai: true` in config/rules.yaml) it prints what is sent and the cost and waits for you to type `yes`; with no keyboard it refuses and uses the local rules ("AI unavailable — basic edit used" in report.md). Network errors and HTTP 5xx are retried twice with a wait, then the local rules are used. `--ai-mock FILE` and `--no-ai` never call the API.
- Objects at the face (microphone, hand, phone) come from YOLO-World: `pip install ultralytics`, then `python fetch_model.py yoloworld`. Without them a dark-blob fallback is used and the report says so.
- Watermark / text detection is postponed to group K (`input_check.ocr.enabled: false`).
- Every number is in config/rules.yaml and carries a marker: `# from EDITING_RULES.md`, `# default, untuned` or `# tuned_on: clip.mp4 only`. Re-tune the last kind on `samples/eval/` (12+ clips): `python tools/eval_inputs.py`.
- Camera (group D): `framing:` in config/rules.yaml. The planner (`pipeline/framing.py`) writes `zoom`, `shake`, `blur`, `cutout` and `headline` events with a reason each to `timeline.json`; `pipeline/edit_frames.py` draws every frame (zoom, shake, face track, person mask) into `base.mp4` and `mask.mp4`; HyperFrames draws a `back` layer (behind the person) and a `front` layer (captions); FFmpeg stacks them. Cutouts and blur need the person-mask model (`python fetch_model.py modnet`); without it the report says so and there are none. Captions are placed and checked for contrast where the zoom puts the face, and are off while a headline is on screen.

### Manual override: `samples/<video>.zones.json`
A file next to the video (for `samples/clip.mp4`: `samples/clip.zones.json`) always wins over detection. See `samples/zones.example.json` (its values are an example, not defaults):
- `keep_clear`: list of `{"box": [x0, y0, x1, y1] (0..1), "start": s, "end": s, "label": "...", "kind": "watermark" | "object" | "other"}`; `start`/`end`/`label` are optional. `watermark` and `other` boxes get no captions or pop-ins; an `object` box is treated like a microphone or hand at the face in the shots it overlaps.
- `"watermark"`: `"auto"` (default), `"none"` (drop what was detected) or `"here"` (needs a `watermark` box).
- `"objects"`: `"auto"` (default) or `"none"` (drop what was detected).
A file with anything else in it is refused with the reason. What was applied is listed in report.md under "Manual override".
