"""Scene mode, decisions: the AI cuts the whole transcript into scenes, picks the words to emphasise and the words to zoom on.
It answers with word numbers only. The answer is checked, sent back once with a list of problems, and what is still wrong is repaired here."""
import json
import re
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from . import scene_library, scene_visuals
from .ai_director import call_api
from .rulebook import CLAUSE_END, SENTENCE_END, norm
from .schema import ROOT, WordSpan, read_json

KIT = ROOT / "scene_kit"
SPEAKER = "speaker_title"
WEAK = set("i i'm you you're he she it it's we they a an the and or but if is are was be been to of in on at for with that that's this then than so do does "
           "my your his her our their me as from by about when who who's what what's where how why because until has have had just like actually literally "
           "really very they've we've i've it'll we'll here there yeah unless ka yo hai hain ka ki ke ko se me mein aur to ye yeh wo woh".split())


class Emphasis(WordSpan):
    style: Literal["big", "serif", "pill"] = "big"


class Scene(BaseModel):
    template: str
    first: int = Field(ge=0)
    last: int = Field(ge=0)
    emphasis: list[Emphasis] = []
    quote: Optional[WordSpan] = None
    reason: str = ""


class Zoom(BaseModel):
    word: int = Field(ge=0)
    move: Literal["punch", "close_up", "pull_back", "push"]
    reason: str = ""


class Visual(BaseModel):
    word: int = Field(ge=0)
    icon: str = ""  # "number", a curated icon, or a library id; found from the concept when empty
    concept: str = ""
    score: Optional[float] = None
    reason: str = ""


class SceneCut(BaseModel):
    """The editable cut of one video (scenes.json)."""
    source: Literal["ai", "mock", "file", "rules"] = "ai"
    scenes: list[Scene] = Field(min_length=1)
    zooms: list[Zoom] = []
    visuals: Optional[list[Visual]] = None  # None: a cut made before visuals existed
    theme: Optional[str] = None
    warnings: list[str] = []


def templates():
    return {p.parent.name: read_json(p) for p in sorted((KIT / "templates").glob("*/manifest.json"))}


def seconds(scene, words):
    """From the first word to the start of the next scene's first word."""
    end = words[scene.last + 1].start if scene.last + 1 < len(words) else words[scene.last].end
    return end - words[scene.first].start


def parse(text):
    """Bad entries inside the lists are skipped one by one, so one slip does not lose the whole answer."""
    raw = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))
    notes, out = [], dict(scenes=[], zooms=[], visuals=[])
    for name, model in (("scenes", Scene), ("zooms", Zoom), ("visuals", Visual)):
        entries = raw.get(name) if isinstance(raw, dict) else None
        for i, entry in enumerate(entries if isinstance(entries, list) else []):
            if name == "scenes" and isinstance(entry, dict):
                good, listed = [], entry.get("emphasis")
                for e in listed if isinstance(listed, list) else []:
                    try:
                        good.append(Emphasis.model_validate(e))
                    except ValidationError:
                        notes.append(f"scene {i + 1}: invalid emphasis skipped")
                entry = {**entry, "emphasis": good}
                try:
                    entry["quote"] = WordSpan.model_validate(entry["quote"]) if entry.get("quote") else None
                except ValidationError:
                    notes.append(f"scene {i + 1}: invalid quote skipped")
                    entry["quote"] = None
            try:
                out[name].append(model.model_validate(entry))
            except ValidationError:
                notes.append(f"{name[:-1]} {i + 1} is invalid and was skipped")
    if not out["scenes"]:
        raise ValueError("no valid scenes in the answer")
    return SceneCut(**out, theme=raw["theme"] if isinstance(raw.get("theme"), str) else None), notes


def icon_ok(icon):
    return icon in scene_visuals.index() or (":" in icon and scene_library.known(icon))


def find_pictures(visuals, recent=()):
    """Fills in the picture for every visual that names only a concept. Returns (visuals with a picture, notes)."""
    out, notes, used = [], [], {v.icon for v in visuals if v.icon}
    for v in visuals:
        if v.icon == scene_visuals.NUMBER or icon_ok(v.icon):
            out.append(v)
            continue
        found = scene_library.search(v.concept or v.icon, used, recent)
        if not found:
            notes.append(f"no picture found for '{v.concept or v.icon}' on word {v.word}")
            continue
        used.add(found[0])
        out.append(v.model_copy(update=dict(icon=found[0], concept=v.concept or v.icon, score=found[1])))
    return out, notes


def problems(cut, words, kit):
    """Everything the AI should correct, in plain sentences."""
    out, n, at, run = [], len(words), 0, []
    for i, s in enumerate(cut.scenes, 1):
        who = f"scene {i} (words {s.first}-{s.last})"
        if s.template not in kit:
            out.append(f"{who}: unknown template {s.template!r}")
            continue
        if s.first != at or s.last < s.first or s.last >= n:
            out.append(f"{who}: must start at word {at} and end at or before word {n - 1}")
        at = max(at, s.last + 1)
        if s.last >= n or s.last < s.first:
            continue
        low, high = kit[s.template]["seconds"]
        length = seconds(s, words)
        if not low <= length <= high:
            out.append(f"{who}: lasts {length:.1f} s, {s.template} allows {low} to {high} s")
        if "quote" in kit[s.template].get("needs", ()):
            q = s.quote
            if not q or q.first < s.first or q.last != s.last or not 3 <= q.last - q.first + 1 <= 14:
                out.append(f"{who}: needs a quote of 3 to 14 words that ends at the scene's last word")
        if not s.emphasis:
            out.append(f"{who}: has no emphasis")
        for e in s.emphasis:
            if e.first < s.first or e.last > s.last or e.last - e.first > 2:
                out.append(f"{who}: emphasis {e.first}-{e.last} is outside the scene or longer than 3 words")
            elif e.style not in kit[s.template]["styles"]:
                out.append(f"{who}: style {e.style} is not available in {s.template}")
            elif all(norm(w.text) in WEAK for w in words[e.first:e.last + 1]):
                out.append(f"{who}: emphasis {e.first}-{e.last} is only filler words")
        run = run + [s.template] if kit[s.template]["fullscreen"] else []
        if len(run) == 3:
            out.append(f"{who}: third fullscreen scene in a row")
    if at < n:
        out.append(f"words {at}-{n - 1} are in no scene")
    if cut.scenes[0].template in kit and kit[cut.scenes[0].template]["fullscreen"]:
        out.append("the first scene must show the speaker")
    visible = [(s.first, s.last) for s in cut.scenes if s.template in kit and not kit[s.template]["fullscreen"]]
    for z in cut.zooms:
        if not any(a <= z.word <= b for a, b in visible):
            out.append(f"zoom on word {z.word} is not in a scene that shows the speaker")
    if not cut.zooms:
        out.append("there are no zooms")
    shown = set()
    for v in cut.visuals or []:
        s = next((s for s in cut.scenes if s.first <= v.word <= s.last), None)
        if v.icon != scene_visuals.NUMBER and not icon_ok(v.icon) and not scene_library.search(v.concept or v.icon):
            out.append(f"visual on word {v.word}: no picture found for {v.concept or v.icon!r}; use a simpler everyday noun or leave it out")
        elif v.icon == scene_visuals.NUMBER and not (v.word < n and scene_visuals.number(words[v.word].text)):
            out.append(f"visual on word {v.word}: number needs a word with digits")
        elif s and v.icon == scene_visuals.NUMBER and s.template != scene_visuals.SCENE:
            out.append(f"visual on word {v.word}: number works only in {scene_visuals.SCENE}")
        if s:
            shown.add(s.first)
    out += [f"scene {i} (words {s.first}-{s.last}): visual_scene needs an entry in visuals inside it" for i, s in enumerate(cut.scenes, 1) if s.template == scene_visuals.SCENE and s.first not in shown]
    if not cut.visuals and any(scene_visuals.suggest(s.first, s.last, words) for s in cut.scenes):
        out.append("there are no visuals")
    return out


def emphasise(scene, words):
    """A scene without usable emphasis gets its longest meaningful word."""
    options = [i for i in range(scene.first, scene.last + 1) if norm(words[i].text) not in WEAK] or [scene.last]
    i = max(options, key=lambda k: (len(norm(words[k].text)), k))
    return [Emphasis(first=i, last=i, style="serif")]


def trim(e, scene, words):
    """Emphasis inside its scene, at most 3 words, without filler at the edges ("the pain of" -> "pain"). None when nothing is left."""
    a, b = max(e.first, scene.first), min(e.last, scene.last)
    weak = lambda i: norm(words[i].text) in WEAK
    while a <= b and weak(b):
        b -= 1
    a = max(a, b - 2)
    while a <= b and weak(a):
        a += 1
    return e.model_copy(update=dict(first=a, last=b)) if a <= b else None


def blur_the_question(scenes, words, kit):
    """The answer has no blur moment: use the first question the speaker asks, if there is one."""
    if any(s.template == "blur_text" for s in scenes):
        return None
    low, high = kit["blur_text"]["seconds"]
    for s in scenes[1:]:
        if s.template == SPEAKER and low <= seconds(s, words) <= high and any("?" in words[i].text for i in range(s.first, s.last + 1)):
            s.template = "blur_text"
            return f"words {s.first}-{s.last}: no blur moment was chosen, so the question got it"


def divide(scene, words, kit):
    """A scene much longer than its template allows becomes two or more, cut at the sentence end or pause nearest the middle."""
    high = kit[scene.template]["seconds"][1]
    if scene.quote or seconds(scene, words) <= high + 1 or scene.last - scene.first < 5:
        return [scene]
    middle = (words[scene.first].start + words[scene.last].end) / 2

    def cost(i):
        stop = 0 if SENTENCE_END.search(words[i].text) else .6 if CLAUSE_END.search(words[i].text) or words[i + 1].start - words[i].end > .3 else 1.6
        return abs(words[i].end - middle) + stop
    k = min(range(scene.first + 1, scene.last - 1), key=cost)
    a, b = scene.model_copy(update=dict(last=k)), scene.model_copy(update=dict(first=k + 1))
    if kit[scene.template]["fullscreen"]:
        b.template = SPEAKER
    return divide(a, words, kit) + divide(b, words, kit)


def add_visuals(cut, scenes, words, kit, recent=()):
    """Checks the chosen pictures, fills gaps from the trigger words and turns some speaker scenes into full-screen cutaways. Changes scenes, returns (visuals, notes)."""
    big, num, notes, chosen, used = scene_visuals.SCENE, scene_visuals.NUMBER, [], {}, set()
    full = lambda i: 0 <= i < len(scenes) and kit[scenes[i].template]["fullscreen"]
    low, high = kit[big]["seconds"]

    def can_cut_away(i):
        return i > 0 and scenes[i].template == SPEAKER and low <= seconds(scenes[i], words) <= high and not full(i - 1) and not full(i + 1)

    found, more = find_pictures(sorted(cut.visuals or [], key=lambda v: v.word), recent)
    notes += more
    for v in found:
        i = next((i for i, s in enumerate(scenes) if s.first <= v.word <= s.last), None)
        ok = i is not None and (scene_visuals.number(words[v.word].text) if v.icon == num else icon_ok(v.icon) and v.icon not in used)
        if not ok or i in chosen or scenes[i].quote:
            notes.append(f"visual {v.icon} on word {v.word} skipped")
            continue
        if v.icon == num and scenes[i].template != big:
            if not can_cut_away(i):
                notes.append(f"number on word {v.word} skipped: no room for a full-screen scene here")
                continue
            scenes[i].template = big
        chosen[i] = v
        used.add(v.icon)
    few = not chosen
    for i, s in enumerate(scenes):
        found = scene_visuals.suggest(s.first, s.last, words, used - {num})
        if i in chosen or not found or s.quote or not (few and (i == 0 or i - 1 not in chosen) or s.template == big):
            continue
        if found[1] == num and s.template != big:
            if not can_cut_away(i):
                continue
            s.template = big
        chosen[i] = Visual(word=found[0], icon=found[1], reason="trigger word")
        used.add(found[1])
    # four speaker scenes in a row: the picture of one of them gets the whole screen
    run = 0
    for i in range(len(scenes)):
        run = 0 if full(i) else run + 1
        if run >= 3 and i in chosen and can_cut_away(i) and i + 1 < len(scenes):
            scenes[i].template, run = big, 0
    for i, s in enumerate(scenes):
        if s.template == big and i not in chosen:
            s.template = "fullscreen_text"
            notes.append(f"words {s.first}-{s.last}: no picture for visual_scene, so it became fullscreen_text")
    return list(chosen.values()), notes


def repair(cut, words, kit, recent=()):
    """Always returns a cut that covers every word once and obeys the limits."""
    n, scenes, notes = len(words), [], []
    for s in sorted((x for x in cut.scenes if x.first < n and x.last >= x.first), key=lambda x: x.first):
        s = s.model_copy(deep=True)
        s.last = min(s.last, n - 1)
        if s.template not in kit:
            notes.append(f"unknown template {s.template!r} became {SPEAKER}")
            s.template = SPEAKER
        s.first = max(s.first, scenes[-1].last + 1 if scenes else 0)
        if s.first <= s.last:
            scenes.append(s)
    if not scenes:
        scenes = [Scene(template=SPEAKER, first=0, last=n - 1)]
    needs_quote = lambda s: "quote" in kit[s.template].get("needs", ())
    # quoted scenes: the quote closes the scene, words after it belong to the next one
    for i, s in enumerate(scenes):
        if not needs_quote(s):
            s.quote = None
            continue
        q = s.quote
        if not q or q.first < s.first or q.last > s.last or not 3 <= q.last - q.first + 1 <= 14:
            notes.append(f"words {s.first}-{s.last}: no usable quote, so {s.template} became fullscreen_text")
            s.template, s.quote = "fullscreen_text", None
        else:
            s.last = q.last
    # no gaps
    whole = []
    for s in scenes:
        want = whole[-1].last + 1 if whole else 0
        if s.first > want:
            if whole and not needs_quote(whole[-1]) and s.first - want < 4:
                whole[-1].last = s.first - 1
            elif not needs_quote(s) and s.first - want < 4:
                s.first = want
            else:
                whole.append(Scene(template=SPEAKER, first=want, last=s.first - 1, reason="uncovered words"))
        whole.append(s)
    if whole[-1].last < n - 1:
        if needs_quote(whole[-1]):
            whole.append(Scene(template=SPEAKER, first=whole[-1].last + 1, last=n - 1, reason="uncovered words"))
        else:
            whole[-1].last = n - 1
    count = len(whole)
    whole = [part.model_copy(deep=True) for s in whole for part in divide(s, words, kit)]
    if len(whole) > count:
        notes.append(f"{len(whole) - count} scene(s) added because a scene was too long")
    # too short: join a neighbour
    i = 0
    while i < len(whole) and len(whole) > 1:
        s = whole[i]
        if seconds(s, words) >= 1.0:
            i += 1
            continue
        before, after = whole[i - 1] if i else None, whole[i + 1] if i + 1 < len(whole) else None
        if before and not needs_quote(before):
            before.last, before.emphasis = s.last, before.emphasis + s.emphasis
        elif after:
            after.first, after.emphasis = s.first, s.emphasis + after.emphasis
        else:
            i += 1
            continue
        notes.append(f"words {s.first}-{s.last}: too short for a scene, joined to its neighbour")
        whole.pop(i)
        i = max(0, i - 1)
    note = blur_the_question(whole, words, kit) if cut.source != "rules" else None
    if note:
        notes.append(note)
    visuals = None
    if cut.visuals is not None:
        visuals, more = add_visuals(cut, whole, words, kit, recent)
        notes += more
    run = 0
    for i, s in enumerate(whole):
        if i == 0 and kit[s.template]["fullscreen"]:
            s.template, s.quote = SPEAKER, None
            notes.append("the first scene now shows the speaker")
        run = run + 1 if kit[s.template]["fullscreen"] else 0
        if run == 3:
            s.template, s.quote, run = "blur_text", None, 0
            notes.append(f"words {s.first}-{s.last}: third fullscreen scene in a row became blur_text")
        styles, taken, good = kit[s.template]["styles"], set(), []
        for e in filter(None, (trim(e, s, words) for e in sorted(s.emphasis, key=lambda e: e.first))):
            span = set(range(e.first, e.last + 1))
            if span & taken or (s.quote and e.last >= s.quote.first):
                continue
            taken |= span
            good.append(e if e.style in styles else e.model_copy(update=dict(style="serif")))
        pills = [e for e in good if e.style == "pill"]
        for e in pills[:-1]:
            e.style = "serif"
        lead = s if not s.quote else Scene(template=s.template, first=s.first, last=s.quote.first - 1) if s.quote.first > s.first else None
        s.emphasis = good or (emphasise(lead, words) if lead else [])
    at = lambda word: next(s for s in whole if s.first <= word <= s.last)
    if visuals is not None:  # the rules above may have changed a template
        visuals = [v for v in visuals if v.icon != scene_visuals.NUMBER or at(v.word).template == scene_visuals.SCENE]
    zooms, last, close = [], -9.0, 0
    for z in sorted(cut.zooms, key=lambda z: z.word):
        scene = next((s for s in whole if s.first <= z.word <= s.last), None)
        if not scene or kit[scene.template]["fullscreen"] or words[z.word].start - last < .8:
            notes.append(f"zoom on word {z.word} skipped: speaker not visible or too close to another zoom")
            continue
        close += z.move == "close_up"
        zooms.append(z if z.move != "close_up" or close <= 2 else z.model_copy(update=dict(move="punch")))
        last = words[z.word].start
    return SceneCut(source=cut.source, theme=cut.theme, scenes=whole, zooms=zooms, visuals=visuals, warnings=cut.warnings + notes)


def by_rules(words, kit):
    """Without AI: one scene per sentence part, templates in rotation, the longest word is emphasised. A plain backup, it does not understand the text."""
    spans, start = [], 0
    for i, w in enumerate(words):
        length = w.end - words[start].start
        pause = i + 1 < len(words) and words[i + 1].start - w.end > .3
        if i == len(words) - 1 or (length >= 2 and (SENTENCE_END.search(w.text) or pause or CLAUSE_END.search(w.text))) or length >= 4.5:
            spans.append((start, i))
            start = i + 1
    order = [SPEAKER, "fullscreen_text", SPEAKER, "blur_text"]
    scenes = [Scene(template=order[i % 4], first=a, last=b, reason="rotation") for i, (a, b) in enumerate(spans)]
    zooms = [Zoom(word=emphasise(s, words)[0].first, move="punch") for s in scenes if s.template == SPEAKER]
    return repair(SceneCut(source="rules", scenes=scenes, zooms=zooms, visuals=[]), words, kit)


def request(words, shots, kit, picture=None):
    return json.dumps(dict(
        **(picture or {}),
        words=[[i, w.text, round(w.start, 2), round(w.end, 2)] for i, w in enumerate(words)],
        word_fields=["number", "text", "start second", "end second"],
        templates=[{k: v for k, v in m.items() if k != "band"} for m in kit.values()],
        camera_cuts_in_source=[round(s.start, 2) for s in shots.shots[1:]]), ensure_ascii=False)


def decide(words, shots, cfg=None, mock=None, call=call_api, picture=None, recent=()):
    """cfg=None: no AI. Never raises for an AI problem."""
    kit = templates()
    if mock:
        cut, notes = parse(Path(mock).read_text(encoding="utf-8-sig"))
        cut.source, cut.warnings = "mock", notes
        return repair(cut, words, kit, recent)
    if cfg is None:
        return by_rules(words, kit)
    guide, user = (KIT / "guide.md").read_text(encoding="utf-8"), request(words, shots, kit, picture)
    best, issues = None, []
    try:
        for attempt in range(2):
            extra = "" if best is None else ("\n\nYour previous answer:\n" + json.dumps(best.model_dump(include={"theme", "scenes", "zooms", "visuals"}), ensure_ascii=False)
                                              + "\n\nCorrect these problems and return the complete JSON again:\n- " + "\n- ".join(issues[:25]))
            cut, notes = parse(call(user + extra, cfg, system=guide))
            found = problems(cut, words, kit) + notes
            if best is None or len(found) < len(issues):
                best, issues = cut, found
            if not issues:
                break
    except (RuntimeError, ValueError, OSError, KeyError, IndexError, TypeError, AttributeError) as e:
        if best is None:
            cut = by_rules(words, kit)
            cut.warnings.insert(0, f"AI not used ({e}); simple rules made the scenes")
            return cut
        issues.append(f"second answer unusable ({e})")
    best.warnings = [f"AI: {x}" for x in issues]
    return repair(best, words, kit, recent)
