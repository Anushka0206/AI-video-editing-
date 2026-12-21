"""Stage 3a: the rule book finds every possible graphic in the script -> candidates.json. All text is copied from the spoken words."""
import re
import unicodedata

from .schema import Candidate, Candidates, Dropped, HookLine, WordSpan

SENTENCE_END = re.compile(r"[.?!।…][\"'”’)]*$")
CLAUSE_END = re.compile(r"[,;:.?!।…—–][\"'”’)]*$")
NUMERIC = re.compile(r"[₹$€£]?\d[\d,]*(?:\.\d+)?(?:[-–]\d[\d,]*(?:\.\d+)?)?(?:%|[kKxXLMB]|cr|Cr|\+)?")
EDGE = " \t\"'“”‘’()[]{},;:.?!।…—–"


def clean(text):
    return text.strip(EDGE)


def norm(text):
    return unicodedata.normalize("NFC", clean(text)).lower()


def wrap(text, max_chars, max_lines):
    """Balanced line break, or None when the text is too long. Words are never cut or removed."""
    if len(text) <= max_chars:
        return [text]
    words = text.split()
    if max_lines >= 2:
        options = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
        options = [o for o in options if max(map(len, o)) <= max_chars]
        if options:
            return list(min(options, key=lambda o: abs(len(o[0]) - len(o[1]))))
    return None


class RuleBook:
    def __init__(self, timing, shots, rules, keywords, duration):
        self.words = [w for w in timing.words if w.start < duration]
        self.n = [norm(w.text) for w in self.words]
        self.shots, self.rules, self.kw = shots, rules, keywords
        # compare everything in the same Unicode form (Hindi nukta letters have two)
        self.numbers = {norm(k): v for k, v in keywords["number_words"].items()}
        self.ordinals = {norm(k): v for k, v in keywords["ordinals"].items()}
        self.sets = {k: {norm(x) for x in keywords[k]} for k in ("percent_words", "scale_words", "unit_words", "range_connectors", "list_nouns", "weak_label_words")}
        self.phrases = {k: sorted(([norm(p) for p in x.split()] for x in keywords[k]), key=len, reverse=True)
                        for k in ("qualifiers_before", "qualifiers_after", "unsafe_number_before", "unsafe_number_after")}
        self.out, self.dropped, self.warnings = [], [], []
        self.sentences = self._split(SENTENCE_END)
        self.clauses = self._split(CLAUSE_END)

    # ---------- helpers ----------
    def _split(self, end_re):
        groups, cur = [], []
        for i, w in enumerate(self.words):
            cur.append(i)
            if i == len(self.words) - 1 or end_re.search(w.text) or self.words[i + 1].start - w.end > self.rules["text"]["sentence_pause_s"]:
                groups.append(cur)
                cur = []
        return groups

    def text(self, idx):
        return clean(" ".join(self.words[i].text for i in idx))

    def group_of(self, groups, i):
        return next(g for g in groups if g[0] <= i <= g[-1])

    def ends_clause(self, i):
        return bool(CLAUSE_END.search(self.words[i].text))

    def drop(self, what, i, reason):
        self.dropped.append(Dropped(what=what, t=round(self.words[i].start, 2), reason=reason))

    def add(self, kind, i, trigger, data):
        start = max(0.0, self.words[i].start - self.rules["density"]["lead_s"])
        group = self.group_of(self.clauses if kind in ("keyword_text", "icon_pop") else self.sentences, i)
        self.out.append(Candidate(id=f"{kind}_{sum(c.kind == kind for c in self.out) + 1}", kind=kind, start=round(start, 3),
                                  duration=self.rules["graphics"][kind]["duration"], trigger=trigger,
                                  context=self.text(self.group_of(self.sentences, i)), data=data,
                                  words=WordSpan(first=group[0], last=group[-1])))

    def phrase_at(self, name, i):
        """Length of the phrase that starts at word i."""
        return next((len(p) for p in self.phrases[name] if self.n[i:i + len(p)] == p), 0)

    def phrase_before(self, name, i):
        """Length of the phrase that ends just before word i."""
        return next((len(p) for p in self.phrases[name] if i >= len(p) and self.n[i - len(p):i] == p), 0)

    # ---------- hook ----------
    def hook_lines(self):
        cfg, lines = self.rules["text"], []
        for s in self.sentences:
            options = [s] + sorted((c for c in self.clauses if s[0] <= c[0] and c[-1] <= s[-1]), key=len, reverse=True)
            for idx in options:  # whole sentence, else its longest clause that fits
                text = self.text(idx)
                broken = wrap(text, cfg["max_chars_per_line"], cfg["max_lines"])
                if broken and len(idx) >= cfg["hook_min_words"]:
                    lines.append(HookLine(index=len(lines), start=round(self.words[idx[0]].start, 3), text=text, lines=broken,
                                          words=WordSpan(first=idx[0], last=idx[-1])))
                    break
        return lines

    # ---------- numbers ----------
    def read_number(self, i):
        """Number at word i -> (display text, words used, written in digits?) or None."""
        raw = clean(self.words[i].text)
        if NUMERIC.fullmatch(raw):
            return raw, 1, True
        total, j = None, i
        while j < len(self.n) and self.n[j] in self.numbers:
            v = self.numbers[self.n[j]]
            if total is None:
                total = v
            elif v == 100 and total < 10:
                total *= 100
            elif total % 10 == 0 and total % 100 != 10 and v < 10:
                total += v
            else:
                break
            j += 1
        return (str(total), j - i, False) if total is not None else None

    def find_numbers(self):
        i = 0
        while i < len(self.words):
            got = self.read_number(i)
            i = self._number(i, *got) if got else i + 1

    def _number(self, i, number, used, digits):
        """Handle the number at word i and return the next word to look at."""
        j, sets = i + used, self.sets
        joined = lambda k: k < len(self.n) and not self.ends_clause(k - 1)
        if joined(j) and self.n[j] in sets["list_nouns"]:
            return j  # "3 tips" belongs to the list rule
        if joined(j) and self.n[j] in sets["range_connectors"] and joined(j + 1):
            second = self.read_number(j + 1)  # "40 to 50 percent" stays a range
            if second:
                number, j, digits = f"{number} {clean(self.words[j].text)} {second[0]}", j + 1 + second[1], digits and second[2]
        suffix, strong = "", bool(re.search(r"[₹$€£%]", number))
        if joined(j) and self.n[j] in sets["percent_words"]:
            suffix, strong, j = "%", True, j + 1
        elif "%" not in number:
            while joined(j) and self.n[j] in sets["scale_words"]:
                suffix, strong, j = f"{suffix} {clean(self.words[j].text)}", True, j + 1
            if joined(j) and self.n[j] in sets["unit_words"]:
                suffix, j = f"{suffix} {clean(self.words[j].text)}", j + 1
        if not digits and not strong:
            return i + used  # "one", "two people": normal speech, not a statistic
        said = self.text(range(i, j))
        previous = self.n[i - 1] if i else ""
        if (self.phrase_before("unsafe_number_before", i) or self.phrase_at("unsafe_number_after", j) or self.phrase_at("unsafe_number_after", i + used)
                or self.numbers.get(previous, 0) >= 10 or (i and not self.ends_clause(i - 1) and NUMERIC.fullmatch(previous))):
            self.drop(f'stat_card "{said}"', i, "part of a longer spoken number, the value would be wrong")
            return j
        if digits and not suffix and re.fullmatch(r"(19|20)\d\d", number):
            self.drop(f'stat_card "{said}"', i, "looks like a year")
            return j
        # collect every qualifier, so "not more than 70%" never becomes "more than 70%"
        a, b = i, j
        while a and not self.ends_clause(a - 1) and self.phrase_before("qualifiers_before", a):
            a -= self.phrase_before("qualifiers_before", a)
        while joined(b) and self.phrase_at("qualifiers_after", b):
            b += self.phrase_at("qualifiers_after", b)
        limit = self.rules["text"]["min_word_confidence"]
        low = lambda ks: any(self.words[k].confidence is not None and self.words[k].confidence < limit for k in ks)
        if low(range(a, b)):
            self.drop(f'stat_card "{said}"', i, f"word confidence is below {limit}")
            return j
        # label: the rest of the clause, only if it fits completely (a cut sentence can change the meaning)
        rest = [k for k in self.group_of(self.clauses, i) if k >= b]
        label = self.text(rest)
        if len(label) > self.rules["text"]["max_chars_per_line"] or low(rest) or all(self.n[k] in sets["weak_label_words"] for k in rest):
            label = ""
        plain = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(%?)", number)
        self.add("stat_card", a, f'number: "{self.text(range(a, b))}"', dict(
            before=self.text(range(a, i)), number=number, suffix=suffix, after=self.text(range(j, b)), label=label,
            count_to=int(plain[1]) if plain and "." not in plain[1] and len(plain[1]) <= 6 else None,
            percent=float(plain[1]) if plain and (plain[2] or suffix == "%") and float(plain[1]) <= 100 else None))
        return b

    # ---------- lists ----------
    def find_lists(self):
        cfg = self.rules["text"]
        for i in range(len(self.n)):
            got = self.read_number(i)
            noun = i + got[1] if got else 0
            if got and noun < len(self.n) and self.n[noun] in self.sets["list_nouns"] and (i == 0 or not self.read_number(i - 1)):
                self.add("list_card", i, f'list: "{self.text(range(i, noun + 1))}"', dict(marker=got[0], lines=[clean(self.words[noun].text)]))
        hits = [(i, self.ordinals[t]) for i, t in enumerate(self.n) if t in self.ordinals]
        if len({v for _, v in hits}) < cfg["list_min_items"]:
            for i, _ in hits:
                self.drop(f'list_card "{clean(self.words[i].text)}"', i, "only one list word in the script, so it is not a list")
            return
        for k, (i, value) in enumerate(hits):
            stop = hits[k + 1][0] if k + 1 < len(hits) else len(self.n)
            point = [j for j in self.group_of(self.sentences, i) if i < j < stop]
            if not point and i + 1 < stop:  # "Pehla. Paisa bachao": the point is the next sentence
                point = [j for j in self.group_of(self.sentences, i + 1) if j < stop]
            lines = wrap(self.text(point), cfg["max_chars_per_line"], cfg["max_lines"]) if point else None
            if lines:
                self.add("list_card", i, f'list word: "{clean(self.words[i].text)}"', dict(marker=str(value), lines=lines))
            else:
                self.drop(f'list_card "{clean(self.words[i].text)}"', i, "list text is empty or too long for a card")

    # ---------- icons and cuts ----------
    def find_icons(self):
        table = {norm(w): name for name, words in self.kw["icons"].items() for w in words}
        for i, t in enumerate(self.n):
            if t in table:
                word = clean(self.words[i].text)
                self.add("icon_pop", i, f'keyword: "{word}"', dict(icon=table[t], word=word))

    def find_cuts(self):
        for k, s in enumerate(self.shots.shots[1:], 1):
            self.out.append(Candidate(id=f"transition_{k}", kind="transition", start=s.start, trigger="shot change",
                                      duration=self.rules["graphics"]["transition"]["duration"], data=dict(shot=k)))

    def run(self):
        if all(w.confidence is None for w in self.words):
            self.warnings.append("timing.json has no word confidence, so the confidence rule could not be applied")
        hooks = self.hook_lines()
        if hooks:
            self.out.append(Candidate(id="hook_title_1", kind="hook_title", start=self.rules["density"]["no_graphics_first_s"], trigger="first sentence",
                                      duration=self.rules["graphics"]["hook_title"]["duration"], context=hooks[0].text))
        else:
            self.warnings.append("no sentence is short enough for a hook title")
        self.find_numbers()
        self.find_lists()
        self.find_icons()
        self.find_cuts()
        for j,g in enumerate(self.clauses):
            if len(g)>=3 and not any(NUMERIC.fullmatch(self.n[i]) for i in g):
                self.add("keyword_text",g[0],"idea emphasis",dict(text=self.text(g)))
        for c in self.out:
            t=hooks[0].start if c.kind=="hook_title" else c.start+self.rules["density"]["lead_s"]
            c.idea=next((j for j,g in enumerate(self.clauses) if self.words[g[-1]].end>=t-.01),-1)
            if c.kind=="icon_pop" and c.idea>=0:
                c.data["text"]=self.text(self.clauses[c.idea])
        if not hooks and self.clauses:
            g=self.clauses[0]
            if len(g)>=2 and not any(NUMERIC.fullmatch(self.n[i]) for i in g):
                hooks.append(HookLine(index=0,start=self.words[g[0]].start,text=self.text(g),lines=[],
                                      words=WordSpan(first=g[0], last=g[-1])))
                self.out.append(Candidate(id="hook_title_1",kind="hook_title",idea=0,start=self.rules["density"]["no_graphics_first_s"],duration=self.rules["graphics"]["hook_title"]["duration"],trigger="opening",context=self.text(g)))
        self.out.sort(key=lambda c: c.start)
        return Candidates(candidates=self.out, hook_lines=hooks, dropped=self.dropped, warnings=self.warnings,
                          transcript=self.words)


def find_candidates(timing, shots, rules, keywords, duration):
    return RuleBook(timing, shots, rules, keywords, duration).run()
