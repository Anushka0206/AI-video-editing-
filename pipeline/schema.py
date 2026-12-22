"""Pydantic models for every JSON file the stages exchange, plus the config loaders."""
import json
import os
import re
from pathlib import Path
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("hook_title", "stat_card", "list_card", "keyword_text", "icon_pop", "transition")
Kind = Literal["hook_title", "stat_card", "list_card", "keyword_text", "icon_pop", "transition"]
Position = Literal["graphics", "free", "upper", "poster"]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- 1. input ----------
class Word(BaseModel):
    text: str
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)


class Timing(BaseModel):
    """Accepts {"words": [...]} or the older {"captions": [{"words": [...]}]}."""
    words: list[Word]

    @model_validator(mode="before")
    @classmethod
    def flatten(cls, raw):
        if isinstance(raw, dict) and "words" not in raw and "captions" in raw:
            raw = {"words": [w for c in raw["captions"] for w in c["words"]]}
        return raw

    @field_validator("words")
    @classmethod
    def tidy(cls, words):
        words = sorted((w for w in words if w.text.strip()), key=lambda w: w.start)
        if not words:
            raise ValueError("timing file has no words")
        for w in words:
            w.text = w.text.strip()
            w.end = max(w.end, w.start + 0.05)
        return words


# ---------- 2. analyse ----------
class FaceFrame(BaseModel):
    t: float
    boxes: list[Box] = []  # 0..1 of the source frame


class Faces(Strict):
    width: int
    height: int
    fps: int
    duration: float
    frames: list[FaceFrame]


class Shot(BaseModel):
    start: float
    end: float
    key_frame: Optional[str] = None


class Shots(Strict):
    shots: list[Shot] = Field(min_length=1)


# ---------- 3. decide ----------
class Dropped(BaseModel):
    what: str
    t: float
    reason: str


WordId = Annotated[int, Field(strict=True, ge=0)]
EventId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]


class WordSpan(Strict):
    first: WordId
    last: WordId  # inclusive

    @model_validator(mode="after")
    def ordered(self):
        if self.last < self.first:
            raise ValueError("word span is reversed")
        return self

    def contains(self, index):
        return self.first <= index <= self.last


class Candidate(Strict):
    idea: int = -1
    id: str
    kind: Kind
    start: float
    duration: float
    trigger: str
    context: str = ""
    data: dict = {}
    words: Optional[WordSpan] = None


class HookLine(Strict):
    index: int
    start: float
    text: str
    lines: list[str]
    words: Optional[WordSpan] = None


class Candidates(Strict):
    candidates: list[Candidate]
    hook_lines: list[HookLine]
    dropped: list[Dropped] = []
    warnings: list[str] = []
    transcript: list[Word] = Field(default_factory=list, exclude=True)


class Choice(BaseModel):
    phrase: str = ""
    id: str
    keep: bool = True
    reason: str = ""
    template: Optional[str] = None
    animation: Optional[str] = None
    position: Optional[Position] = None


class Choices(Strict):
    source: Literal["rulebook", "ai", "mock"] = "rulebook"
    hook_line: Optional[int] = None
    candidates: list[Choice] = []
    shot_moods: dict[int, Literal["serious", "neutral", "fun"]] = {}
    warnings: list[str] = []


class EditorialEvent(Strict):
    id: EventId
    reason: str = Field(default="", max_length=200)


class OverlayCue(EditorialEvent):
    kind: Literal["overlay"]
    candidate: str = Field(min_length=1, max_length=64)
    anchor_word: Optional[WordId] = None
    quote: Optional[WordSpan] = None
    template: Optional[str] = None
    animation: Optional[str] = None
    position: Optional[Position] = None


SCENE_PRESENTATION = {"comment_mockup": "inset", "mirror_illustration": "fullscreen"}


class SceneCue(EditorialEvent):
    kind: Literal["scene"]
    template: Literal["comment_mockup", "mirror_illustration"]
    window: WordSpan
    quote: WordSpan


class CameraCue(EditorialEvent):
    kind: Literal["camera"]
    word: WordId
    intensity: Literal["gentle", "strong"]


class CutCue(EditorialEvent):
    kind: Literal["cut"]
    shot: Annotated[int, Field(strict=True, gt=0)]
    preset: Literal["cut", "zoom_punch", "whip_blur", "flash"]


class SceneTransitionCue(EditorialEvent):
    kind: Literal["scene_transition"]
    scene: EventId
    edge: Literal["entry", "exit"]
    preset: Literal["wipe", "cut"]


Cue = Annotated[OverlayCue | SceneCue | CameraCue | CutCue | SceneTransitionCue, Field(discriminator="kind")]
CUE_ADAPTER = TypeAdapter(Cue)


class DirectorChoices(Choices):
    events: list[Cue] = Field(default_factory=list)
    decline_hook: bool = False


class EditorialDecision(Strict):
    event: Cue
    status: Literal["applied", "dropped", "pending"]
    reason: str
    start: Optional[float] = None
    end: Optional[float] = None
    peak: Optional[float] = None
    presentation: Optional[Literal["inset", "fullscreen"]] = None
    text: Optional[str] = None


class EditorialPlan(Strict):
    version: Literal[2] = 2
    seed: int
    duration: float
    fps: int
    source: Literal["rulebook", "ai", "mock"]
    render_plan: Literal["plan.json"] = "plan.json"
    decisions: list[EditorialDecision]
    warnings: list[str]


class Segment(Strict):
    """A piece of the video with one camera framing. cx, cy: 0..1 of the source frame."""
    start: float
    end: float
    push: float = 0
    punches: list[tuple[float,float]] = []
    zoom: float = Field(default=1.0, ge=1.0, le=2.0)
    cx: float
    cy: float
    transition: Optional[str] = None


class Item(Strict):
    id: str
    kind: Literal["hook_title", "stat_card", "list_card", "keyword_text", "icon_pop"]
    layer: Literal["back", "front"] = "front"  # back = behind the person; captions are always in front
    start: float = Field(ge=0)
    end: float
    box: tuple[int, int, int, int]
    scale: float = 1.0
    position: Position
    template: str
    animation: str
    data: dict


class CaptionWord(Strict):
    text: str
    start: float
    end: float


class Caption(Strict):
    box: list[int] = []
    start: float
    end: float
    words: list[CaptionWord]


class RenderScene(Strict):
    id: EventId
    template: Literal["comment_mockup", "mirror_illustration"]
    start_frame: WordId
    end_frame: WordId
    entry_frames: WordId = 0
    exit_frames: WordId = 0
    box: tuple[int, int, int, int]
    content_box: tuple[int, int, int, int]
    lines: list[list[CaptionWord]] = Field(min_length=1, max_length=3)
    font_px: float = Field(ge=1, allow_inf_nan=False)

    @property
    def fullscreen(self):
        return SCENE_PRESENTATION[self.template] == "fullscreen"


class Style(Strict):
    profile: str
    colour_set: str
    colours: dict[str, str]
    fonts: dict
    icon_source: str
    speed: float
    animation: str
    layout: Literal["left", "center", "right"]
    captions: str
    transition: str


class Plan(Strict):
    version: int = 1
    seed: int
    width: int
    height: int
    fps: int
    duration: float = Field(gt=0)
    style: Style
    segments: list[Segment] = Field(min_length=1)
    items: list[Item]
    captions: list[Caption]
    choices: Choices
    dropped: list[Dropped] = []
    warnings: list[str] = []
    scenes: list[RenderScene] = Field(default_factory=list)

    @model_validator(mode="after")
    def sane(self):
        for it in self.items:
            x0, y0, x1, y1 = it.box
            if not (0 <= x0 < x1 <= self.width and 0 <= y0 < y1 <= self.height):
                raise ValueError(f"{it.id}: box {it.box} is outside the frame")
            if not it.start < it.end <= self.duration + 1e-6:
                raise ValueError(f"{it.id}: bad time {it.start}-{it.end}")
        ordered = sorted(self.items, key=lambda i: i.start)
        for a, b in zip(ordered, ordered[1:]):
            if b.start < a.end:
                raise ValueError(f"{a.id} and {b.id} are on screen together")
        if self.scenes and self.version != 2:
            raise ValueError("a render plan with scenes requires version 2")
        end_frame, ids = 0, set()
        for scene in self.scenes:
            if scene.id in ids or not end_frame <= scene.start_frame < scene.end_frame <= round(self.duration * self.fps):
                raise ValueError(f"{scene.id}: repeated scene or invalid scene timing")
            ids.add(scene.id)
            end_frame = scene.end_frame
            if scene.entry_frames + scene.exit_frames >= scene.end_frame - scene.start_frame:
                raise ValueError(f"{scene.id}: transitions leave no scene hold")
            a, b, c, d = scene.box
            x, y, r, t = scene.content_box
            if not (0 <= a <= x < r <= c <= self.width and 0 <= b <= y < t <= d <= self.height):
                raise ValueError(f"{scene.id}: scene boxes are outside the frame")
            if scene.fullscreen != (scene.box == (0, 0, self.width, self.height)):
                raise ValueError(f"{scene.id}: scene box does not match its presentation")
            if any(not line for line in scene.lines):
                raise ValueError(f"{scene.id}: empty text line")
        return self


# ---------- 8. QC ----------
class QCReport(Strict):
    passed: bool
    failures: list[str]
    warnings: list[str]
    checks: dict
    human_review: str = "pending"


# ---------- config ----------
class ColourSet(Strict):
    bg1: str
    bg2: str
    accent: str
    text: str
    on_accent: str

    @field_validator("*")
    @classmethod
    def is_hex(cls, v):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError(f"{v!r} is not a #rrggbb colour")
        return v


class StyleProfile(Strict):
    name: str
    fonts: dict
    icon_source: Literal["tabler", "noto", "none"]
    speed: float = Field(gt=0.3, lt=3)
    colour_sets: dict[str, ColourSet] = Field(min_length=1)
    templates: dict[str, list[str]]
    animations: list[Literal["snappy", "bouncy", "smooth", "wipe"]] = Field(min_length=1)
    layouts: list[Literal["left", "center", "right"]] = Field(min_length=1)

    @model_validator(mode="after")
    def all_kinds(self):
        missing = {*KINDS, "captions"} - set(self.templates)
        if missing:
            raise ValueError(f"templates missing for {sorted(missing)}")
        for kind, names in self.templates.items():
            if not names and kind != "icon_pop":
                raise ValueError(f"{kind}: at least one template is needed")
        return self


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _plain(x):
    """json default: a numpy number or array (float32, int64, ...) becomes a Python number or list."""
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(f"Object of type {type(x).__name__} is not JSON serializable")


def write_json(path, model):
    if isinstance(model, BaseModel):
        exclude = {"scenes"} if isinstance(model, Plan) and model.version == 1 else None
        text = model.model_dump_json(indent=1, exclude=exclude)
    else:
        text = json.dumps(model, ensure_ascii=False, indent=1, default=_plain)
    Path(path).write_text(text, encoding="utf-8")


def load_ai():
    """ai.json with the settings of the chosen provider merged in."""
    cfg = read_json(ROOT / "config" / "ai.json")
    providers = cfg.pop("providers")
    if cfg["provider"] not in providers:
        raise ValueError(f"config/ai.json: provider {cfg['provider']!r} not found; available: {', '.join(providers)}")
    return {**cfg, **providers[cfg["provider"]]}


def load_env(path=ROOT / ".env"):
    """Read API keys from .env. A variable that is already set in Windows wins."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, eq, value = line.strip().partition("=")
        value = value.strip().strip("\"'")
        if eq and value and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value)


def load_rules():
    return read_json(ROOT / "config" / "rules.json")


def load_keywords():
    return read_json(ROOT / "config" / "keywords.json")


def list_styles():
    return sorted(p.stem for p in (ROOT / "config" / "style_profiles").glob("*.json"))


def load_style(name):
    if name not in list_styles():
        raise ValueError(f"style {name!r} not found; available: {', '.join(list_styles())}")
    return StyleProfile.model_validate(read_json(ROOT / "config" / "style_profiles" / f"{name}.json"))
