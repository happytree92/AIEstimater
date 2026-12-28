"""Which line the owner's words name, also by a short name or without commas. Invented messages.

The AI is tried with every line and kind. Where the words name one line, no other may take the
number, and where they say cost or sell, the other kind may not.
"""

import pytest

from estimator.tools.items import names, same_item
from estimator.tools.owner_words import RefusedError, clash, read, unused
from estimator.workspace.documents import Entry
from tests.unit.test_owner_words_shop import What, line

CAM, SPRINGS, OIL_PUMP, SWAP = "Camshaft", "Valve spring kit", "Oil pump", "Cam swap"
WHEEL, BOLTS = "Flywheel", "Flywheel bolts"
FRONT, REAR = "Front brake pads", "Rear brake pads"
ALT, RAD, TRANS, CAT = "Alternator", "Radiator", "Transmission mount", "Catalytic converter"


def quote(*parts: str, labor: tuple[str, ...] = ()) -> list[Entry]:
    return [line("part", name) for name in parts] + [line("labour", name, None) for name in labor]


CAM_JOB = quote(CAM, SPRINGS, OIL_PUMP, labor=(SWAP,))
KINDS: tuple[What, ...] = ("hours", "supplier_cost", "selling_price")


def takers(words: str, said: str, lines: list[Entry], question: str = "") -> set[str]:
    """The lines that may take this number, as any kind."""
    try:
        number = read(words, [said])
    except RefusedError:
        return set()
    return {
        target.description
        for target in lines
        for kind in KINDS
        if (kind == "hours") == (target.kind == "labour")
        if not clash(number, kind, target, [o for o in lines if o is not target], question)
    }


@pytest.mark.parametrize("labor", ["Cam swap", "Replace camshaft", "Cam install", "Camshaft"])
def test_the_work_is_no_better_match_for_a_part(labor: str) -> None:
    """The first price of the live cam conversation."""
    lines = quote(CAM, OIL_PUMP, labor=(labor,))
    assert takers("cam costs me 450", "cam costs me 450", lines) == {CAM}


@pytest.mark.parametrize(
    ("said", "words", "lines", "found"),
    [
        ("The flywheel is $300", "$300", quote(WHEEL, BOLTS), {WHEEL}),
        ("flywheel bolts are $30", "$30", quote(WHEEL, BOLTS), {BOLTS}),
        ("The flywheel is $300", "$300", quote(BOLTS, CAM), {BOLTS}),
        ("the front pads are 89", "89", quote(FRONT, REAR), {FRONT}),
        # Two lines fit as well, so the owner is asked.
        ("the brake pads are 89", "89", quote(FRONT, REAR), set()),
        ("gasket 45", "45", quote("Intake gasket set", "Exhaust gasket set"), set()),
        ("pads are 89 each", "89 each", quote(FRONT, REAR), {FRONT, REAR}),
        # Words that name no line are for the AI to place.
        ("the gizmo is 45", "45", quote(FRONT, CAM), {FRONT, CAM}),
        # Short names.
        ("alt is 212", "212", quote(ALT, RAD), {ALT}),
        ("rad 180", "180", quote(ALT, RAD), {RAD}),
        ("the tranny mount is 45", "45", quote(ALT, TRANS), {TRANS}),
        ("trans mount 45", "45", quote(ALT, TRANS), {TRANS}),
        ("cats are 900", "900", quote(CAT, ALT), {CAT}),
        ("diff fluid 38", "38", quote("Differential fluid", ALT), {"Differential fluid"}),
        ("stat 22", "22", quote("Thermostat", ALT), {"Thermostat"}),
        ("long tubes 640", "640", quote("Headers", ALT), {"Headers"}),
        ("headers are 640", "640", quote("Long tube headers", ALT), {"Long tube headers"}),
        ("cooler 210", "210", quote("Transmission cooler", "Intercooler"), set()),
        ("cooler 210", "210", quote("Intercooler", ALT), {"Intercooler"}),
    ],
)
def test_the_line_that_the_words_name(
    said: str, words: str, lines: list[Entry], found: set[str]
) -> None:
    assert takers(words, said, lines) == found


def test_the_question_says_which_of_two_lines() -> None:
    lines = quote(FRONT, REAR)
    asked = "Front pads are in. What do the rear brake pads cost you?"
    assert takers("89", "the pads are 89", lines, asked) == {REAR}


@pytest.mark.parametrize(
    ("said", "facts"),
    [
        ("cam 425 springs 310", {"425": CAM, "310": SPRINGS}),
        ("cam 425 springs 310 oil pump 95 9 hrs", {"425": CAM, "310": SPRINGS, "95": OIL_PUMP}),
        ("425 cam 310 springs", {"425": CAM, "310": SPRINGS}),
        ("cam 78 each springs 65 1.5 hrs", {"78": CAM, "65": SPRINGS, "1.5": SWAP}),
        ("cam 425 springs 310 9 hrs", {"425": CAM, "310": SPRINGS, "9": SWAP}),
        ("9 hrs cam 425 springs 310", {"425": CAM, "310": SPRINGS, "9": SWAP}),
        ("cam 425 and 9 hours and springs 310", {"425": CAM, "310": SPRINGS, "9": SWAP}),
    ],
)
def test_a_message_without_commas_gives_every_fact(said: str, facts: dict[str, str]) -> None:
    assert {number: takers(number, said, CAM_JOB) for number in facts} == {
        number: {name} for number, name in facts.items()
    }


PLUGS_JOB = quote("Spark plugs", "Serpentine belt", "Ignition coil", labor=("Replace belt",))


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("Belt is 20 plugs are 12 each", "20"),
        ("belt 20 plugs 12 each", "belt 20"),
        ("belt goes for 20 plugs 12 each", "20 plugs"),
        ("coil 85 belt 20 plugs 12 each", "20"),
        ("do the belt 4 plugs 12 each", "4 plugs"),
    ],
)
def test_a_price_or_how_many_is_asked_about(said: str, words: str) -> None:
    """No line takes it, and the one that has no price yet waits."""
    for target in PLUGS_JOB:
        for kind in KINDS:
            others = [other for other in PLUGS_JOB if other is not target]
            refusal = clash(read(words, [said]), kind, target, others)
            assert refusal is not None
            assert refusal.holds
    left = {one.value: one for one in unused(said, set(), PLUGS_JOB)}
    one = left[read(words, [said]).value]
    assert "Serpentine belt" in one.lines
    assert one.no_count


@pytest.mark.parametrize(
    "said",
    [
        "Belt 20, 4 plugs 12 each",
        "belt and 4 plugs",
        "swap the belt, 4 plugs 12 each",
        "4 plugs 12 each for the belt job",
        "for that belt job, 4 plugs at 12",
    ],
)
def test_how_many_after_a_price_or_a_comma(said: str) -> None:
    refusal = clash(read("4 plugs", [said]), "selling_price", PLUGS_JOB[0], PLUGS_JOB[1:])
    assert refusal is not None
    assert not refusal.holds
    assert all(one.value != 4 for one in unused(said, set(), PLUGS_JOB))


def test_a_number_for_a_part_is_no_time_for_other_work() -> None:
    lines = quote("Serpentine belt", labor=("Front brake job",))
    assert takers("9", "belt 9", lines) == {"Serpentine belt"}


def test_a_refusal_never_names_a_line_to_use_instead() -> None:
    """The AI would obey, and put the number there without a question."""
    for said, words in (("cam 425 springs 310", "425"), ("cam and springs 700", "700")):
        for target in CAM_JOB:
            for kind in KINDS:
                others = [other for other in CAM_JOB if other is not target]
                if refusal := clash(read(words, [said]), kind, target, others):
                    assert not any(other.description in refusal for other in others)


def test_short_names_are_the_same_item() -> None:
    assert same_item("Cam", "Camshaft")
    assert same_item("trans fluid", "Transmission fluid")
    assert names("alt") == names("Alternator")
    assert not same_item("cam bolts", "Camshaft")
