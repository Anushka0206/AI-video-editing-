"""Manual override: samples/<video>.zones.json (for example samples/clip.zones.json). It ALWAYS wins over what the detectors found.

Format (see samples/zones.example.json; the example values are NOT defaults, nothing is read from the example file):
{
  "keep_clear": [ {"box": [x0, y0, x1, y1], "start": 0.0, "end": 12.5, "label": "my handle", "kind": "watermark"} ],
  "watermark": "auto" | "none" | "here",
  "objects":   "auto" | "none"
}
- box: 0..1 of the frame (x0 < x1, y0 < y1). start / end in seconds, both optional (the whole clip when left out). label optional.
- kind: "watermark" (no captions or pop-ins there), "object" (a microphone, a hand, ...: treated like an object at the face in the shots it overlaps), "other" (no captions or pop-ins there).
- watermark: "auto" = trust the detector; "none" = there is no watermark, drop whatever was detected; "here" = there is one, and the boxes of kind "watermark" say where.
- objects: "auto" = trust the detector; "none" = nothing is at the face, drop whatever was detected.
Anything else in the file is an error, with the reason, and nothing is rendered.
"""
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, StrictFloat, StrictInt, StrictStr, field_validator, model_validator

from . import face_report as face_report_mod
from . import near_face
from .edit_config import load
from .schema import read_json

Number = StrictInt | StrictFloat
CORNERS = ("x0", "y0", "x1", "y1")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeepClear(Strict):
    box: list[Number]
    start: Optional[Number] = None
    end: Optional[Number] = None
    label: Optional[StrictStr] = None
    kind: Literal["watermark", "object", "other"] = "other"

    @field_validator("box")
    @classmethod
    def _box(cls, v):
        if len(v) != len(CORNERS):
            raise ValueError("box must be [x0, y0, x1, y1]")
        x0, y0, x1, y1 = v
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError("box must be [x0, y0, x1, y1] with 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
        return [float(n) for n in v]

    @model_validator(mode="after")
    def _times(self):
        if self.start is not None and self.start < 0 or self.end is not None and self.end < (self.start or 0):
            raise ValueError("start and end must be seconds with 0 <= start <= end")
        return self


class Zones(Strict):
    keep_clear: list[KeepClear] = []
    watermark: Literal["auto", "none", "here"] = "auto"
    objects: Literal["auto", "none"] = "auto"

    @model_validator(mode="after")
    def _here(self):
        if self.watermark == "here" and not any(k.kind == "watermark" for k in self.keep_clear):
            raise ValueError('"watermark": "here" needs at least one keep_clear box with kind "watermark" that says where')
        if self.watermark == "none" and any(k.kind == "watermark" for k in self.keep_clear):
            raise ValueError('"watermark": "none" contradicts a keep_clear box of kind "watermark"')
        return self


def path_for(video):
    video = Path(video)
    return video.with_name(video.stem + ".zones.json")


def load_for(video):
    """Zones for the video, or None when there is no file. A bad file raises ValueError with the reason."""
    path = path_for(video)
    if not path.exists():
        return None
    try:
        return Zones.model_validate(read_json(path))
    except Exception as e:  # pydantic and JSON errors: say which file and what is wrong, in plain words
        raise ValueError(f"{path.name} is not valid: {e}") from e


def apply(zones, report, face_report, cfg=None):
    """Changes the input report and the face report in place; returns plain-words notes (also written to report["manual_override"])."""
    cfg = cfg or load()
    notes = []
    if zones is None:
        report["manual_override"] = []
        return notes
    text = report["burned_in_text"]
    if zones.watermark == "none":
        text.update(found=False, regions=[], no_caption_zones=[], unchecked_short_shots=[])
        text.pop("warning", None)
        report["warnings"] = [w for w in report["warnings"] if not w.startswith("text that stays in one place")]
        notes.append('zones.json: "watermark": "none": nothing is treated as a watermark')
    if zones.objects == "none":
        for s in face_report["shots"]:
            s["near_face"] = []
            face_report_mod.set_zones(s)
        notes.append('zones.json: "objects": "none": nothing is treated as an object at the face')
    end = report["duration"]
    for k in zones.keep_clear:
        start, stop = (k.start if k.start is not None else 0.0), (k.end if k.end is not None else end)
        who = f"{k.label or k.kind}"
        if k.kind in ("watermark", "other"):
            text["no_caption_zones"].append(dict(start=start, end=stop, box=k.box, source=f"manual: zones.json ({who})"))
            text["found"] = text["found"] or k.kind == "watermark"
        else:
            for s in face_report["shots"]:
                if s["start"] < stop and s["end"] > start:
                    s["near_face"].append(dict(label=k.label or "object", conf=None, box=k.box, relation=near_face.NEAR, uncertain=False, source="manual: zones.json", frames_seen="manual"))
                    face_report_mod.set_zones(s)
        notes.append(f"zones.json: keep clear {k.box} from {round(start, cfg['precision'])} to {round(stop, cfg['precision'])} s ({who}, {k.kind})")
    report["manual_override"] = notes
    return notes
