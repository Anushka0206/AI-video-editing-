import pytest


def stats(result):
    return [" ".join(x for x in (c.data["before"], c.data["number"] + c.data["suffix"], c.data["after"]) if x)
            for c in result.candidates if c.kind == "stat_card"]


@pytest.mark.parametrize("said, shown", [
    ("we saved 70% today", ["70%"]),
    ("seventy percent people quit", ["70%"]),
    ("seventy five percent people quit", ["75%"]),
    ("two hundred percent growth", ["200%"]),
    ("सत्तर प्रतिशत लोग", ["70%"]),
    ("usne 40 lakh kamaye", ["40 lakh"]),
    ("forty lakh rupees", ["40 lakh rupees"]),
    ("you save up to 40% here", ["up to 40%"]),
    ("it is not more than 70% here", ["not more than 70%"]),
    ("lagbhag 70% log", ["lagbhag 70%"]),
    ("70% se zyada log", ["70% se zyada"]),
    ("40 to 50 percent returns", ["40 to 50%"]),
    ("forty to fifty percent returns", ["40 to 50%"]),
    ("only ₹5,000 chahiye", ["only ₹5,000"]),
])
def test_numbers_keep_their_value_and_qualifiers(find, said, shown):
    assert stats(find(said)) == shown


@pytest.mark.parametrize("said", [
    "two people came", "one more thing", "in 2024 we started", "two point five percent interest", "saadhe teen lakh rupees",
    "5 and a half percent interest", "twenty thirty percent log", "my 1st car", "3 tips for you",
])
def test_numbers_that_would_mislead_get_no_card(find, said):
    assert stats(find(said)) == []


def test_low_confidence_number_is_dropped(find):
    r = find("we saved 70% today", confidence=0.5)
    assert stats(r) == [] and "confidence" in r.dropped[0].reason


def test_label_is_the_whole_clause_or_nothing(find):
    short = find("70% log nahi dekhte.").candidates
    long = find("70% log is video ko kabhi bhi poora nahi dekhte.").candidates
    label = lambda cs: next(c.data["label"] for c in cs if c.kind == "stat_card")
    assert label(find("meri gaadi 12 lakh ki thi.").candidates) == ""  # filler words say nothing on a card
    assert label(short) == "log nahi dekhte" and label(long) == ""


def test_start_is_before_the_word(find):
    c = next(c for c in find("we saved 70% today").candidates if c.kind == "stat_card")
    assert c.start == pytest.approx(1.8 - 0.1)


def test_hindi_and_english_icons(find):
    r = find("meri gaadi ka पैसा, aur गाड़ी")
    assert [c.data["icon"] for c in r.candidates if c.kind == "icon_pop"] == ["car", "money", "car"]


def test_list_needs_two_points(find):
    assert not [c for c in find("the first step is hard.").candidates if c.kind == "list_card"]
    cards = [c for c in find("Pehla paisa bachao. Doosra, invest karo.").candidates if c.kind == "list_card"]
    assert [(c.data["marker"], c.data["lines"]) for c in cards] == [("1", ["paisa bachao"]), ("2", ["invest karo"])]


def test_list_header(find):
    card = next(c for c in find("suno meri 3 tips abhi").candidates if c.kind == "list_card")
    assert card.data == dict(marker="3", lines=["tips"])


def test_hook_is_copied_from_the_script(find):
    text = "And if you feel stuck today, I do not feel comfortable with this, then the only place to go is to take action now."
    hooks = find(text).hook_lines
    assert hooks[0].text in text and len(hooks[0].lines) <= 2 and max(map(len, hooks[0].lines)) <= 24


def test_director_anchors_index_normalized_transcript(find):
    result = find("We can act today. | Now take action immediately.")
    assert [w.text for w in result.transcript][4:] == ["Now", "take", "action", "immediately."]
    action = next(c for c in result.candidates if c.kind == "icon_pop" and c.data["word"] == "action")
    assert action.words.contains(6) and not action.words.contains(3)
    hook = result.hook_lines[0]
    assert [w.text for w in result.transcript[hook.words.first:hook.words.last + 1]] == ["We", "can", "act", "today."]
