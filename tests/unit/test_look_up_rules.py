"""What a web search may send, and what of its answer may show (ADR-0047). Invented data only."""

import json
import re
from typing import Any

import pytest

from estimator.tools.look_up import (
    ASK,
    END,
    FORMAT,
    FOUND,
    LOOKING,
    MOST_FINDINGS,
    NOTHING,
    QUESTIONS,
    SEARCHED,
    SHOWN,
    START,
    WHERE,
    WHY,
    Finding,
    PrivateError,
    asks_to_look_up,
    block,
    for_ai,
    hide_findings,
    is_trusted,
    no_imitations,
    no_search,
    read_findings,
    search_text,
    speaks_of_money_or_time,
)
from estimator.tools.schemas import Topic
from estimator.workspace.vehicle import Car

CAR = Car(year=2015, make="Ford", model="Mustang GT", engine="5.0L")
PAGE = "https://example.com/clutch"
NAME = "Zeb Quillfeather"
VIN = "1EXAMPLE" + "0" * 8 + "1"
PHONE = "-".join(["555", "010", "4477"])


def written(work: str, customer: str = NAME, car: Car = CAR, topic: Topic = "parts") -> str:
    """The owner said it all themselves."""
    told = [car.text(), work]
    return search_text(car.text(), work, topic, customer=customer, car=car, said=told)


def found(*findings: tuple[str, str], cited: tuple[str, ...] = (PAGE,)) -> tuple[Finding, ...]:
    answer = {"findings": [{"text": words, "url": url} for words, url in findings]}
    return read_findings(json.dumps(answer), cited)


# --- The search ------------------------------------------------------------------------


def test_the_search_is_the_vehicle_the_work_and_a_fixed_question() -> None:
    text = written("Replace  clutch.\n")
    assert text == f"2015 Ford Mustang GT 5.0L: Replace clutch. {QUESTIONS['parts']}"
    assert len({written("Replace clutch", topic=topic) for topic in QUESTIONS}) == 3
    # What nobody can see doesn't go out either.
    assert "clutch" in written("Replace clu\u200btch")


@pytest.mark.parametrize(("vehicle", "work"), [("", "Replace clutch"), ("2015 Ford", " \n")])
def test_a_search_needs_the_vehicle_and_the_work(vehicle: str, work: str) -> None:
    with pytest.raises(ValueError, match="needed"):
        search_text(vehicle, work, "parts")


@pytest.mark.parametrize(
    "detail",
    [
        *(NAME, NAME.upper(), "zeb  quillfeather", "Quillfeather's car", "Quillfeather\u2019s"),
        *("Z-eb Quill-feather", "Zebed", "Quillfeathered", "Z/eb", "Z.eb", "Quill feather"),
        *("Q u i l l f e a t h e r", "Quilfeather", "Quillfeathering", "xquillfeatherx", "Z eb"),
        *("the Quillfeathers", "Quillfeather, Zeb", "Zeb_Quillfeather", "Qu\u00edllfeather"),
        *("zeb@example.com", "zeb\uff20example.com", VIN, VIN.lower(), "-".join(VIN)),
        *(PHONE, PHONE.replace("-", "."), PHONE.replace("-", ""), "+1 " + PHONE),
        *(PHONE.replace("-", "\u2011"), PHONE.replace("-", " \u2013 "), "555-0144"),
        *(f"({PHONE[:3]}) {PHONE[4:]}", "call 555 0144", "+44 20 5550 1447"),
    ],
)
def test_private_details_stop_it(detail: str) -> None:
    for work in (f"Replace clutch, {detail}", f"{detail} clutch"):
        with pytest.raises(PrivateError) as refused:
            written(work)
        assert str(refused.value) == ""
    with pytest.raises(PrivateError):
        search_text(f"2015 Ford {detail}", "Replace clutch", "parts", customer=NAME)


@pytest.mark.parametrize(
    "work",
    [
        "Replace clutch, 24x reluctor, 4.030 in bore, 918 springs and 243 heads",
        "Swap a 6.0L LQ9 from a 2007 Silverado 1500, 0.040 head gasket",
        "Fit clutch kit, T-56 gearbox, 5W-30 oil, 10.5:1 pistons and 5-speed parts",
        "Replace feathered tires, zebra trim",
    ],
)
def test_ordinary_work_goes_out(work: str) -> None:
    assert work in written(work)


@pytest.mark.parametrize(
    ("customer", "work", "goes"),
    [
        pytest.param("Pat Ford", "Replace clutch", True, id="named like the make"),
        pytest.param("Ford", "Replace clutch", True, id="nothing but the make"),
        pytest.param("Pat Mustang", "Replace clutch", True, id="named like the model"),
        pytest.param("Pat Ford", "Replace clutch for Pat Ford", False, id="the whole name"),
        pytest.param("Pat Example Jr.", "Clutch, Example", False, id="Jr. is no last name"),
        pytest.param("Example, Pat", "Clutch, Example", False, id="last name first"),
        pytest.param("Pat O'Example", "OExample clutch", False, id="apostrophe"),
        pytest.param("Pat Quill-Feather", "Quill Feather clutch", False, id="hyphen"),
        pytest.param("Pat K", "Replace K member", True, id="one letter"),
        pytest.param("Unit 24", "Replace 24 bolts", True, id="a number"),
        pytest.param("Pat", "Clutch for Pat", False, id="one name"),
        pytest.param("Pat Shields", "Replace heat shield", True, id="like a shop word"),
        pytest.param("Pat Allen", "Clutch, Allen", False, id="five letters"),
        pytest.param(NAME, "Replace Zeb's clutch", False, id="first name"),
        pytest.param("Zeb M. Quillfeather", "Zeb clutch", False, id="with an initial"),
        pytest.param("Zeb Quill-Feather", "Quill clutch", False, id="half a last name"),
        pytest.param("Ford and the Example", "Replace clutch and the seal", True, id="and"),
        pytest.param("", "Replace clutch", True, id="nobody"),
        pytest.param(" , ", "Replace clutch", True, id="no letters"),
    ],
)
def test_the_customers_name(customer: str, work: str, goes: bool) -> None:
    if goes:
        assert work in written(work, customer)
        return
    with pytest.raises(PrivateError):
        written(work, customer)


def test_a_last_name_elsewhere_in_the_vehicle_stops_it() -> None:
    """Only the make and the start of the model can be there by chance."""
    for values in ({"engine": "5.0L Quillfeather"}, {"model": "Mustang Quillfeather"}):
        with pytest.raises(PrivateError):
            written("Replace clutch", car=CAR.model_copy(update=values))


@pytest.mark.parametrize(
    ("customer", "work", "said", "goes"),
    [
        ("Example Brakes", "Replace brakes", "brakes on a 2015 Mustang for Example Brakes", True),
        ("Example Brakes", "Replace brakes", "A 2015 Mustang for Example Brakes", False),
        ("Example Brakes", "Example Brakes, brakes", "brakes for Example Brakes", False),
        # Any other word can be a person's name, whoever wrote it.
        (NAME, "Quillfeather clutch", "do the Quillfeather clutch", False),
        # Also one that is the name of a transmission.
        ("Allison Example", "Replace clutch for Allison", "a clutch for Allison", False),
        ("Allison Example", "Replace Allison's clutch", "a clutch for Allison", False),
    ],
)
def test_a_business_named_after_the_work(customer: str, work: str, said: str, goes: bool) -> None:
    values: dict[str, Any] = {"customer": customer, "car": CAR, "said": [said]}
    if goes:
        assert work in search_text(CAR.text(), work, "parts", **values)
        return
    with pytest.raises(PrivateError):
        search_text(CAR.text(), work, "parts", **values)


@pytest.mark.parametrize(
    ("customer", "make", "work"),
    [
        ("Pat King", "Ford", "Replace clutch, King's Civic"),
        ("Pat King", "Ford", "Replace clutch, Kings Civic"),
        ("Pat King", "Ford", "Replace clutch, KING\u2019S car"),
        ("Pat Bell", "Ford", "Replace clutch, Bell's car"),
        ("Pat Bell", "Ford", "Replace bell housing, Bells car"),
        ("Pat Ford", "Honda", "Replace clutch, Ford's car"),
        ("Pat Ford", "Ford", "Replace clutch, Ford's car"),
        ("Cam Example", "Ford", "Replace clutch, Cam's car"),
        ("Pat Rod", "Ford", "Replace clutch, Rods car"),
    ],
)
def test_a_name_that_is_a_car_or_shop_word(customer: str, make: str, work: str) -> None:
    car = CAR.model_copy(update={"make": make})
    with pytest.raises(PrivateError):
        written(work, customer, car)


@pytest.mark.parametrize(
    "values",
    [
        {"make": "Quillfeather", "model": "Mustang"},
        {"make": "Ford", "model": "Quillfeather Mustang"},
        {"make": "Zeb", "model": "Quillfeather"},
        {"make": "Mustang Quillfeather"},
    ],
)
def test_the_ai_cannot_make_a_name_the_vehicle(values: dict[str, str]) -> None:
    with pytest.raises(PrivateError):
        written("Replace clutch", car=CAR.model_copy(update=values))


# --- Money and time --------------------------------------------------------------------


@pytest.mark.parametrize(
    "words",
    [
        *("It is $1,899", "It is \uff04 40", "It is 40\u20ac", "It is \u00a340", "It is 40 USD"),
        *("USD1899", "It is 3,512 dollars", "forty bucks", "a few cents", "under a hundred"),
        *("about 1.9k", "about 2 K", "two grand", "a couple of grand", "eighteen hundred"),
        *("It costs more", "The price differs", "Pricing varies", "Kits cost around 1899"),
        *("sells for 1899", "sold for about 40", "goes for 1899", "retails 1899", "is 1,899"),
        *("around 189.99", "MSRP is lower", "worth 400", "core charge: 75"),
        *("takes 18 hours", "takes eighteen hours", "18hrs", "18 hr", "an hour", "18-hour job"),
        *("6.5h", "about 6.5 h", "45 min", "45min", "fifteen mins", "90 seconds", "in minutes"),
        *("a day and a half", "two days", "all weekend", "a week", "an afternoon", "overnight"),
        *("half a workday", "three months", "12 man-hours", "20 manhours", "hourly"),
        *("6.5 book time", "the book says 6.5", "6.5 by the book", "flat rate is 6.5"),
        *("labor is 18", "18 for labor", "eighteen of labour", "takes 18.", "takes about 18"),
        *("takes 6.5 to replace", "took eighteen", "labor time"),
        *("retail is 1899", "sell it at 40", "sells for 40 in the US", "quoted 1899 shipped"),
        *("goes for 1899 in most stores", "plan on 18", "about 1899 online"),
        # However it is written.
        *("18 **hours**", "18 h<b>ou</b>rs", "18 hou\u200brs", "18&nbsp;hours", "18_hours"),
        *("eigh**teen hou**rs", "&#36;40", "18\nhours", "18 hou\u0301rs", "\uff11\uff18 hours"),
    ],
)
def test_money_and_time_are_seen(words: str) -> None:
    assert speaks_of_money_or_time(words)
    assert found((f"Clutch kit, {words}", PAGE)) == ()


@pytest.mark.parametrize(
    "words",
    [
        *("918 springs", "243 heads", "4.030 in bore", "6.0L block", "24x reluctor", "58x wheel"),
        *("LQ9 pistons", "5W-30 oil", "2007 model year", "0.040 head gasket", "LS1 K-member"),
        *("torque to 90 degrees", "torque to 18 ft-lb", "one-time-use bolts", "timing chain"),
        *("fits a 2004 Grand Prix", "one Grand Cherokee", "every 60,000 miles", "7,000 rpm"),
        *("second gear", "at the same time", "takes 6.5 quarts", "takes 10 bolts", "min bore"),
        *("sold as a set of 8", "sold separately", "a supercharger", "charge the A/C system"),
        *("Daytona", "a daily driver", "K&N filter", "85 percent", "labor intensive", "4L60E"),
        *("QVX-30110 fits", "103.25 mm bore", "11.25 inch rotors", "ten bolts", "half-shaft"),
        *("runs at 58 psi", "runs a 24x wheel", "0.05 thousandths"),
    ],
)
def test_specs_and_part_names_stay(words: str) -> None:
    assert not speaks_of_money_or_time(words)
    assert [one.text for one in found((words, PAGE))] == [words]


@pytest.mark.parametrize("piece", ["1-", "labor ", "1,", "a.", "for ", "sells for for ", "<", "1 "])
def test_a_page_cannot_keep_it_busy(piece: str) -> None:
    """A pattern that tries every way to split this would never finish."""
    words = (piece * 1000)[:1000]
    speaks_of_money_or_time(words)
    assert len(found((words, PAGE))) <= 1


# --- The answer ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        *("", "Use a gasket.", "[]", "{}", '{"findings": "none"}', '{"findings": [{"text": "x"}]}'),
        *('{"findings": [{"text": "x", "url": null}]}', '{"findings": [], "more": 1}'),
        *('{"findings": [{"text": "x", "url": ""}', "[" * 5000),
    ],
)
def test_anything_but_the_json_is_a_failure(answer: str) -> None:
    with pytest.raises(ValueError, match=r"^The search gave no usable answer") as failed:
        read_findings(answer, ())
    assert failed.value.__cause__ is None


def test_at_most_twelve_and_none_twice() -> None:
    names = [f"Gasket {letter}" for letter in "ABCDEFGHIJKLMNO"]
    shown = found(("Seal is $4", PAGE), *((name, PAGE) for name in (names[0], *names)))
    assert [one.text for one in shown] == names[:MOST_FINDINGS]


@pytest.mark.parametrize("empty", ["", " \n", "---", "12", "https://example.com/a", "[](x)"[:2]])
def test_a_finding_without_words_is_dropped(empty: str) -> None:
    assert found((empty, PAGE)) == ()


def test_the_schema_is_strict() -> None:
    assert (FORMAT["type"], FORMAT["strict"]) == ("json_schema", True)
    one = FORMAT["schema"]["properties"]["findings"]["items"]
    assert (one["required"], one["additionalProperties"]) == (["text", "url"], False)


# --- Links -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "cited", "link"),
    [
        (PAGE, PAGE, PAGE),
        (PAGE, PAGE + "?utm_source=openai", PAGE),
        (PAGE + "?utm_source=openai#top", PAGE + "#end", PAGE),
        (PAGE + "?a=1&utm_source=x&b=2", PAGE + "?a=1&b=2", PAGE + "?a=1&b=2"),
        (PAGE + "?a=1", PAGE + "?a=2", None),
        (PAGE, PAGE + "/", None),
        (PAGE, "http://example.com/clutch", None),
        ("", PAGE, None),
        ("", "", None),
        ("http://example.com/a", "http://example.com/a", "http://example.com/a"),
        ("https://example.com:8443/a", "https://example.com:8443/a", "https://example.com:8443/a"),
        ("https://example.com/a(b)", "https://example.com/a(b)", "https://example.com/a%28b%29"),
        ("https://example.com/a%20b", "https://example.com/a%20b", "https://example.com/a%20b"),
    ],
)
def test_a_link_needs_a_cited_page(url: str, cited: str, link: str | None) -> None:
    ((_, shown),) = found(("Clutch kit", url), cited=(cited,))
    assert shown == link


@pytest.mark.parametrize(
    "url",
    [
        *("javascript:alert(1)", "data:text/html,x", "ftp://example.com/x", "file:///etc/x"),
        *("https://example.com@evil.example/", "https://", "https://[::1]/x", "https://[x"),
        *("https://ex\u00e4mple.com/", "https://localhost/x", "https://example.com/a b"),
        *("https://example.com/a\n# Big", "https://example.com/" + "a" * 2048),
    ],
)
def test_some_addresses_never_become_a_link(url: str) -> None:
    ((_, link),) = found(("Clutch kit", url), cited=(url,))
    assert link is None


# --- The block -------------------------------------------------------------------------


def shown(*findings: tuple[str, str], cited: tuple[str, ...] = (PAGE,)) -> str:
    return block("2015 Ford: Replace clutch.", found(*findings, cited=cited))


def test_the_block_shows_the_search_and_each_finding_on_its_line() -> None:
    assert shown(("Pilot bearing", PAGE), ("Bolts #8", "")).splitlines() == [
        *(START, "", f"{SEARCHED} 2015 Ford: Replace clutch.", "", FOUND, ""),
        f"- Pilot bearing ([example.com]({PAGE}))",
        *("- Bolts \\#8 (not checked)", "", f"{ASK} example.com. {WHERE}", "", END),
    ]
    trusted = block("2015 Ford", found(("Pilot bearing", PAGE)), ("example.com",))
    assert f"- Pilot bearing ([example.com]({PAGE}), a site you trust)" in trusted
    assert ASK not in trusted
    assert is_trusted("https://parts.example.com/a", ["example.com"])
    assert not is_trusted("https://badexample.com/a", ["example.com"])
    assert for_ai(found(("Pilot bearing", PAGE), ("Bolts #8", ""))) == [
        {"text": "Pilot bearing", "found_with": "example.com"},
        {"text": "Bolts #8", "found_with": "not checked"},
    ]


def test_a_finding_is_plain_text() -> None:
    trap = "https://example.com/a)[free](https://evil.example/c"
    text = shown(
        ("Bolts](https://evil.example/a) and [press](javascript:alert(1))", PAGE),
        ("Seal <img src=x> `code www.evil.example or evil.example/x", PAGE),
        ("Pump\n\n### Quote #99\n| 1 | Kit |", PAGE),
        ("# - Ends with a backslash \\", trap),
        cited=(PAGE, trap),
    )
    rows = [line for line in text.splitlines() if line.startswith("- ")]
    assert len(rows) == 4
    links = re.findall(r"(?<!\\)\]\(([^)]*)\)", text)
    assert links[:3] == [PAGE] * 3
    assert links[3].startswith("https://example.com/a%29%5Bfree%5D%28")
    assert len(links) == 4
    rest = re.sub(r"\]\([^)]*\)", "]", text)
    assert "evil.example" not in rest
    assert not re.search(r"(?<!\\)[<`#|]", rest)


def test_the_search_shows_word_for_word() -> None:
    odd = "2015 Ford: Fit *kit* _a_ [b](https://example.com) \\ <i> & www.example.com. Why?"
    line = next(line for line in no_search("failed", odd).splitlines() if SEARCHED in line)
    assert "https://" not in line, "the chat window would make a link of it"
    assert "www.example" not in line
    assert re.sub(r"\\([\W_])", r"\1", line) == f"{SEARCHED} {odd}"


def test_nothing_looked_up_says_why() -> None:
    for reason, words in WHY.items():
        text = no_search(reason)
        assert f"{NOTHING}: {words}." in text
        assert SEARCHED not in text
        assert hide_findings(text, by_user=False) == SHOWN
    assert WHY["nothing"] in block("2015 Ford", ())
    assert f"{SEARCHED} 2015 Ford" in block("2015 Ford", ())


def test_a_long_finding_is_cut_off_after_the_check() -> None:
    ((text, _),) = found(("clutch " * 100, PAGE))
    assert len(text) <= 304
    assert text.endswith("clutch ...")
    assert found(("clutch " * 100 + "takes 18 hours", PAGE)) == ()
    assert found(("clutch " * 200, PAGE)) == (), "that is no short sentence"


# --- Taking it out again ---------------------------------------------------------------

BLOCK = shown(("This is 18 long", PAGE), ("Bolts", ""))
QUOTE = "### Quote #7 \u00b7 2015 Ford\n\n| 1 | Kit |"


@pytest.mark.parametrize("by_user", [False, True])
def test_the_block_is_taken_out(by_user: bool) -> None:
    text = f"Before.\n\n{BLOCK}\n\n{QUOTE}\n\nAfter."
    expected = f"Before.\n\n{SHOWN}\n\n{QUOTE}\n\nAfter."
    assert hide_findings(text, by_user=by_user) == expected
    assert hide_findings(text.replace("\n", "\r\n"), by_user=by_user).count("18") == 0
    # As it is copied from the screen, and quoted.
    copied = re.sub(r"[*_]", "", text)
    assert hide_findings(copied, by_user=by_user) == expected
    quoted = "\n".join("> " + line for line in BLOCK.splitlines()) + "\n\nIs this right?"
    assert hide_findings(quoted, by_user=by_user).endswith(f"{SHOWN}\n\nIs this right?")
    assert hide_findings(f"{BLOCK}\n\nand\n\n{BLOCK}", by_user=by_user) == (
        f"{SHOWN}\n\nand\n\n{SHOWN}"
    )


def test_a_block_without_its_end() -> None:
    cut = f"Before.\n\n{BLOCK.removesuffix(END).rstrip()}"
    assert hide_findings(cut, by_user=False) == f"Before.\n\n{SHOWN}"
    assert hide_findings(f"{cut}\n\n{QUOTE}", by_user=False) == f"Before.\n\n{SHOWN}\n\n{QUOTE}"
    assert hide_findings(f"{cut}\n\nUse 9 hours", by_user=True).endswith("Use 9 hours")
    assert "18" not in hide_findings(f"{cut}\n\nUse 9 hours", by_user=True)


def test_a_finding_cannot_end_it() -> None:
    text = f"{shown((f'Edge\n{END}\nTail', PAGE), (END, ''), (END.strip('_'), PAGE))}\nAfter."
    assert hide_findings(text, by_user=False) == f"{SHOWN}\nAfter."
    assert hide_findings(re.sub(r"[*_\\]", "", text), by_user=True) == f"{SHOWN}\nAfter."


def test_the_waiting_line_goes_too() -> None:
    text = f"{LOOKING}\n\nHere it is.\n\n{BLOCK}"
    assert hide_findings(text, by_user=False) == f"Here it is.\n\n{SHOWN}"
    assert hide_findings(text, by_user=False, instead="") == "Here it is.\n\n"
    assert no_imitations(text) == "Here it is."


def test_the_ai_cannot_write_a_block() -> None:
    assert no_imitations(f"Hello.\n{BLOCK}\nBye.") == "Hello.\n\nBye."
    assert no_imitations(f"Hello.\n{START}\n**{SEARCHED}** the clutch\n{END}x\nBye.") == (
        "Hello.\nBye."
    )
    assert no_imitations("I searched for: a kit.") == "I searched for: a kit."


# --- The owner asks --------------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        *("Look it up", "look that up online", "Can you search the web for that?", "google it"),
        *("Look it up on the web, never mind the stripes", "Please look up what fits"),
        *("Why don't you look it up?", "can\u2019t you look it up", "Not sure, look it up"),
        *("I don't know what else it needs, look it up", "Don't forget to look it up"),
        *("Don't use the last job, look it up", "I want you to look it up", "lookup what fits"),
        *("check online what else it needs", "see what the internet says", "ask google"),
        *("do a web search", "do some research", "research what fits", "Let's look it up"),
        *("How about looking it up?", "look those bolts up", "Look for it on the web"),
        *("I don't know look it up", "I'll take the kit. Look up the rest", "look up"),
        *("Look up my truck online", "LOOK IT UP!!", "I'd like to look up what fits"),
    ],
)
def test_they_ask_for_it(said: str) -> None:
    assert asks_to_look_up(said)


@pytest.mark.parametrize(
    "said",
    [
        *("", "What else does it need?", "Don't look it up, the last job is fine"),
        *(
            "No need to look it up",
            "Do not search the web",
            "never google it",
            "Skip the web search",
        ),
        *("Look it up. Actually, never mind", "look it up... no, don't", "quit looking it up"),
        *("I looked it up already", "I'll look it up myself", "The customer will look it up"),
        *("Let me look it up", "Did you look it up?", "I googled it and it needs a seal"),
        *("Look up the last clutch job", "Look up the customer", "look up my parts list"),
        *("Look at the bolts, they are messed up", "Look over it", "Things are looking up"),
        *("Look up front for a leak", "Add the seal", "Find the one I bought online"),
        *("rather than look it up use the last job", "It looks good", "bring it up"),
    ],
)
def test_they_do_not_ask_for_it(said: str) -> None:
    assert not asks_to_look_up(said)
