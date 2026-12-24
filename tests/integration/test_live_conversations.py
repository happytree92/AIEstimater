"""The five small live conversations, without an AI (docs/project/live-conversations.md).

A scripted model plays a sensible assistant, and the owner answers in plain words. The records
are invented. With a real AI the same first lines must end at the same totals.
"""

from tests.integration import test_similar_jobs as similar
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import (
    CAMRY,
    F150,
    MUSTANG,
    PARTS,
    Garage,
    below,
    job,
    labor,
    look,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, row

shop = similar.shop

OUTBACK = {"year": "2010", "make": "Subaru", "model": "Outback", "engine": ""}


def listed(name: str, number: str, quantity: str = "1", kind: str = "part") -> dict[str, str]:
    """A line for something that the assistant found in the parts list."""
    return new(kind, name, quantity, part_id=PARTS[number])


def price(line: str, words: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "supplier_cost"}


def hours(line: str, words: str) -> Call:
    return "set_hours", {"line": line, "words": words}


def finish(shop: Garage, words: str, total: str) -> None:
    """The owner's yes. After it, only the customer's name is missing for the PDF."""
    reply = tell(shop, words, [accept(words)])
    assert f"**Total {total}**" in reply
    assert "uggested" not in reply
    assert "needs_acceptance" not in newest(shop).saved()["document"]


def test_the_five_small_live_conversations(shop: Garage) -> None:
    clutch(shop)
    brakes(shop)
    pump(shop)
    plugs(shop)
    alternator(shop)


def clutch(shop: Garage) -> None:
    """680.00 + 23.00 + 17.00 + 11 x 120.00 = 2040.00. Sales tax is 122.40."""
    lines = add(
        listed("Clutch kit", "QVX-30110"),
        new("part", "Pilot bearing"),
        listed("Brake and clutch fluid", "RBX-204", kind="material"),
        labor("Replace clutch"),
    )
    steps = [look(MUSTANG, "Clutch")], [job(MUSTANG, "Clutch"), lines]
    reply = start(shop, "Need a clutch in a 2015 Mustang GT", *steps)
    assert "**Total $2,162.40**" in reply
    assert "| 11 hr |" in row(reply, 4)
    finish(shop, "yeah use that", "$2,162.40")


def brakes(shop: Garage) -> None:
    """89.00 + 2 x 74.00 + 18.00 + 2.5 x 120.00 = 555.00. Sales tax is 33.30.

    The live owner answers "same parts as the 2014 one, 2.5 hours" and "yes they fit". The app
    refuses those until change 2.6, so here they are "2.5 hours" and "looks good".
    """
    work = "Front pads and rotors"
    lines = add(
        listed("Front brake pads", "BPD-410"),
        listed("Front brake rotor", "RTR-552", "2"),
        listed("Front brake hardware kit", "HDK-19"),
        labor("Replace front pads and rotors"),
    )
    steps = [look(F150, work)], [job(F150, work), lines]
    reply = start(shop, "2016 F-150, front pads and rotors", *steps)
    assert "**Total $588.30**" in reply
    assert "2014, not 2016" in below(reply)
    reply = tell(shop, "2.5 hours", [hours("L4", "2.5 hours")])
    assert "| 2.5 hr | $120.00/hr | $300.00 | You wrote" in row(reply, 4)
    finish(shop, "looks good", "$588.30")


def pump(shop: Garage) -> None:
    """142.00 + 2 x 19.00 + 46.00 + 4 x 120.00 = 706.00. Sales tax is 42.36.

    The live owner answers "it's the 2.5, use what we used last time". Until change 2.6 that is
    no yes to the quote, so the yes comes in its own message.
    """
    lines = add(
        listed("Water pump", "WPM-233"),
        listed("Engine coolant", "CLT-GAL", "2", kind="material"),
        listed("Drive belt", "SBT-88"),
        labor("Replace water pump"),
    )
    steps = [look(CAMRY, "Water pump")], [job(CAMRY, "Water pump"), lines]
    reply = start(shop, "Water pump on a 2012 Camry", *steps)
    assert "**Total $748.36**" in reply
    known = job(CAMRY | {"engine": "2.5L"}, "Water pump")
    reply = tell(shop, "it's the 2.5", [known])
    assert "**Total $748.36**" in reply
    assert ", not " not in below(reply)
    finish(shop, "looks good", "$748.36")


def plugs(shop: Garage) -> None:
    """4 x 12.00 x 1.25 + 120.00 = 180.00. Sales tax is 10.80.

    The past head gasket job has a row for plugs, and its 22 hours are not for this.
    """
    lines = add(listed("Spark plug", "SPK-62", "4"), labor("Replace spark plugs"))
    steps = [look(MUSTANG, "Spark plugs")], [job(MUSTANG, "Spark plugs"), lines]
    reply = start(shop, "4 spark plugs for a 2015 Mustang GT", *steps)
    assert "| 4 | $6.40 | $25.60 | Parts list |" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)

    seen: list[dict[str, str]] = []
    ask = noting(seen, "Is that for one plug or for all four?")
    said = "the plugs are $48, 1 hour"
    reply = shop.say(said, [hours("L2", "1 hour"), price("L1", "$48")], ask, chat=shop.name)
    assert "each" in seen[0]["error"], "the app refuses it until the owner says for how many"
    assert "for all four?" in reply
    assert "$48.00" not in reply
    assert "| 1 hr | $120.00/hr | $120.00 |" in row(reply, 2)

    reply = tell(shop, "$12 each, my cost", [price("L1", "$12 each, my cost")])
    assert "| 4 | $15.00 | $60.00 | You wrote" in row(reply, 1), "it beats the parts list"
    finish(shop, "looks good", "$190.80")


def alternator(shop: Garage) -> None:
    """180.00 x 1.25 + 1.5 x 120.00 = 405.00. Sales tax is 24.30."""
    seen: list[dict[str, list[str]]] = []
    work = "Replace alternator"
    ask = noting(seen, "Which year is it?")
    shop.history.clear()
    shop.say("Alternator on an Outback", [look(OUTBACK, work)], ask, chat="alternator")
    assert seen == [{"jobs": []}], "so the assistant can say that nothing similar is on record"

    lines = add(new("part", "Alternator"), labor(work))
    reply = start(shop, "Alternator on a 2010 Outback", [job(OUTBACK, work), lines])
    assert "**needs your price**" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)
    assert "uggested" not in reply
    tell(shop, "the alternator costs me $180", [price("L1", "the alternator costs me $180")])
    reply = tell(shop, "1.5 hours", [hours("L2", "1.5 hours")])
    assert "$225.00" in row(reply, 1)
    finish(shop, "looks good", "$429.30")
