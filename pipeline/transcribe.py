"""Speech to words with times, on this computer (faster-whisper). The result is kept next to the video as <video>.words.json, so it can be corrected."""
import os

import numpy as np

from .media import probe, run
from .schema import ROOT, Timing, read_json, write_json

MODEL = ROOT / "models" / "whisper-large-v3-turbo"

# an example in the same language makes the model write full stops, commas and question marks
PUNCTUATED = dict(en="So, what do you do first? You start. Then, you keep going, right? Yes.", hi="तो, सबसे पहले क्या करना है? शुरू करो। फिर, रुकना मत, ठीक है? हाँ।")


def words_file(video):
    return video.with_name(video.stem + ".words.json")


def sound(video):
    """16 kHz mono samples, read with the same FFmpeg as everything else (faster-whisper's own reader breaks with newer PyAV versions)."""
    if not probe(video)["audio"]:
        raise SystemExit(f"{video.name} has no sound, so there are no words to take from it")
    return np.frombuffer(run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]), np.float32)


def transcribe(video, language=None):
    """language: hi, en, ... or None to detect it."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    try:
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model
    except ImportError:
        raise SystemExit("faster-whisper is missing: install requirements.txt again, or give a --timing file")
    if not (MODEL / "model.bin").exists():
        print("\nDownloading the speech model once (1.6 GB) ...", flush=True)
        download_model("large-v3-turbo", output_dir=str(MODEL))
    model = WhisperModel(str(MODEL), device="cpu", compute_type="int8", cpu_threads=8)
    audio = sound(video)
    language = language or model.detect_language(audio)[0]
    segments, info = model.transcribe(audio, language=language, initial_prompt=PUNCTUATED.get(language), word_timestamps=True, vad_filter=True, beam_size=5, condition_on_previous_text=False)
    limit, words = probe(video)["duration"], []
    for s in segments:
        for w in s.words or []:
            text, start = w.word.strip(), max(w.start, words[-1]["end"] if words else 0)
            if text and start < limit:
                words.append(dict(text=text, start=round(start, 3), end=round(min(limit, max(w.end, start + .05)), 3), confidence=round(min(1, w.probability), 3)))
    if not words:
        raise SystemExit(f"no speech was found in {video.name}")
    return dict(video=video.name, language=info.language, words=words)


def load(video, language=None, again=False):
    """The saved words of this video, or new ones when there are none or the video is newer."""
    path = words_file(video)
    if again or not path.exists() or path.stat().st_mtime < video.stat().st_mtime:
        write_json(path, transcribe(video, language))
    return Timing.model_validate(read_json(path)), path


def mismatch(raw, video):
    """Why a timing file cannot belong to this video, or None. A wrong file puts another video's words on screen."""
    try:
        length = probe(video)["duration"]
    except RuntimeError:
        return None  # an unreadable video is reported by the next step
    name, noted = raw.get("video"), raw.get("duration")
    if name and name != video.name:
        return f"it was made for {name}"
    if noted and abs(noted - length) > 1.5:
        return f"it was made for a video of {noted:.1f} s, this one has {length:.1f} s"
    last = max(w.end for w in Timing.model_validate(raw).words)
    if last > length + 1:
        return f"its last word ends at {last:.1f} s, after the end of the video ({length:.1f} s)"
