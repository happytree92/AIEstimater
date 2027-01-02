"""Draw the quote for the chat. Every amount comes from the pricing engine."""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from decimal import Decimal

from estimator.engine.preview import PricedLine, Totals
from estimator.tools.agreed import how_to_name
from estimator.tools.fit import FROM_A_JOB, NO_VEHICLE, called_lines, doubts, has_no_vehicle
from estimator.workspace.documents import YOU_WROTE, Document, Entry
from estimator.workspace.vehicle import Car, compare, differs

START = "### Quote #"
END = "_Saved as a draft. The app worked out every amount._"
AGREED = "_Accepted and saved. The app worked out every amount._"
_ENDS = f"(?:{re.escape(END)}|{re.escape(AGREED)})"
# A quote in the chat history holds prices, which the model must not see.
_WHOLE = re.compile(re.escape(START) + r"\d+.*?" + _ENDS, re.S)
_REST = re.compile(re.escape(START) + r"\d+.*\Z", re.S)
_TABLE = re.compile(re.escape(START) + r"\d+[^\n]*(?:\n[ \t]*(?:\|[^\n]*)?(?=\n|\Z))*")
SHOWN = "[The quote was shown here.]"
# The source of a line that waits for the owner's selling price. Their cost alone can't finish it.
# The quote says "needs your price" and leaves this out. 0.10.1 and 0.11.0 know only these marks.
WAITING = "Waiting for a selling price"
# The same after their cost, which may settle the line. No past price takes its place.
WAITING_FOR_COST = "Waiting for a price or cost"
PLUS_MARKUP = ", plus markup"  # how the source of a cost ends
FROM_THE_WEB = "part number from the web, check that it fits"
_MOST_UNUSED = 5
MOST_PARTS = 5
ALSO_HAD = "also had"
NO_LABOR = "**No labor on this quote.** Say how many hours to add, or say “parts only”."
NOTHING_SIMILAR = "**Nothing similar on record** to take the hours from."
# For past jobs that may be similar. Without their vehicle nothing is taken from them.
NO_VEHICLE_ENTERED = (
    "**Past jobs without a vehicle:** nothing is filled in from them. Enter it under Review "
    "invoice pairs, in the workspace."
)

APART = "**If needed, not in the total** (before tax)"

NEEDS = {
    "enter_price": "your price",
    "enter_markup": "a markup",
    "enter_hourly_rate": "a labor rate",
    "confirm_hours": "you to confirm the hours",
    "quantity": "a quantity",
    "hours": "the hours",
}


def hide_quotes(text: str, *, by_user: bool) -> str:
    """Take quotes out of an earlier message. A user's own words after one are kept."""
    text = _WHOLE.sub(SHOWN, text)
    return (_TABLE if by_user else _REST).sub(SHOWN, text)


def own_prose(reply: str) -> str:
    """What the AI itself wrote in an earlier reply, without what the app put there."""
    for note in (NOTHING_SIMILAR, NO_VEHICLE_ENTERED):
        reply = reply.replace(note, "")
    return hide_quotes(reply, by_user=False).replace(SHOWN, "")


def number_shown(reply: str) -> int | None:
    """The number of the quote that the app drew in a reply."""
    found = re.findall(re.escape(START) + r"(\d{1,18})\b", reply)
    return int(found[-1]) if found else None


def no_imitations(text: str) -> str:
    """Drop anything in the model's reply that could pass for the app's own quote."""
    text = _REST.sub("", _WHOLE.sub("", text)).replace(END, "").replace(AGREED, "")
    lines = [
        line
        for line in text.splitlines()
        if not re.match(r"\s*\|", line) and not re.match(r"\s*#+.*\bquote\b", line, re.I)
    ]
    return "\n".join(lines).strip()


def price(doc: Document) -> tuple[dict[str, PricedLine], Totals | None, Decimal]:
    """Priced lines by ID, the totals if every line is ready, and the subtotal so far."""
    priced, result = doc.priced(), doc.calculate()
    counted = [priced.get(line.line_id) for line in doc.counted()]
    subtotal = sum((one.amount for one in counted if one and one.amount is not None), Decimal(0))
    return priced, result.totals if result else None, subtotal


def missing(line: Entry, priced: PricedLine | None) -> list[str]:
    """What stops this line from being priced, in the order to ask for it."""
    if priced is None:
        return ["hours" if line.kind == "labour" else "quantity"]
    return list(priced.issues)


def money(value: Decimal | None) -> str:
    return "" if value is None else f"${value:,.2f}"


def cell(text: str) -> str:
    """Plain text for one table cell. Records can hold characters that Markdown acts on."""
    shown = re.sub(r"([\\`*_\[\]<>|#~!@])", r"\\\1", " ".join(text.split()))
    # The chat window would make a link of an address.
    return re.sub(r"(?i)((?<=www)\.|:(?=//))", r"\\\1", shown)


def _unsaid(car: Car | None, stated: Set[Decimal]) -> list[str]:
    """The year and engine size of the vehicle, if the user never wrote them."""
    if car is None:
        return []
    found = [f"the year ({car.year})"] if car.year and car.year not in stated else []
    sizes = [size for size in car.sizes() if Decimal(size) not in stated]
    return found + [f"the engine ({size})" for size in sizes]


def from_a_job(line: Entry) -> bool:
    """Whether the hours or the price on this line are suggested by a past job."""
    likely = line.suggested
    return likely is not None and (likely.unit_price is not None or line.kind == "labour")


def _other_vehicles(doc: Document) -> Iterator[str]:
    """What to check about lines whose past job was on another year, engine or model.

    Worked out each time the quote is drawn, so it follows a corrected vehicle.
    """
    ours = doc.car or Car()
    found: dict[str, list[str]] = {}  # the lines, by what differs on them
    for position, line in enumerate(doc.lines, 1):
        if line.needs_review(doc.vehicle) and (
            FROM_A_JOB in line.concern or NO_VEHICLE in line.concern
        ):
            continue  # the doubt about its fit says so
        notes: list[str] = []
        for car in line.suggested.cars if line.suggested and from_a_job(line) else ():
            said = [differs(ours, car)] if compare(ours, car) != "same" else []
            if compare(ours, car) == "other_year":
                # The engine may differ as well, and the year is said first.
                one, other = (each.model_copy(update={"year": None}) for each in (ours, car))
                said += [differs(one, other)] if compare(one, other) == "other_engine" else []
            notes += said
        if notes:
            found.setdefault("; ".join(dict.fromkeys(notes)), []).append(str(position))
    for note, lines in found.items():
        which = f"Line {lines[0]} is" if len(lines) == 1 else f"Lines {', '.join(lines)} are"
        yield f"**{which} suggested from a different vehicle:** {cell(note)}."


def _to_check(doc: Document) -> list[str]:
    """The doubts about the fit. A yes to the quote settles them, so it needs them on screen."""
    rows = []
    for reason, lines in doubts(doc):
        parts = ", ".join(f"{cell(line.description)} (line {at})" for at, line in lines)
        rows.append(f"**Check the fit** of {parts}. {cell(reason)}")
    return rows


def _was(line: Entry) -> str:
    """The words that hold a line, and the owner's own price or hours before them."""
    held = line.held
    if held is None or not held.words:
        return ""
    old, kept = "", held.kept
    if kept and line.kind == "labour":
        old = "" if kept.quantity is None else f"{kept.quantity.normalize():f} hr"
    elif kept and (not kept.source or kept.source.startswith(YOU_WROTE)):
        old = money(kept.unit_price)  # not the shop's price, or one from a past job
    words = f"you wrote \u201c{held.words}\u201d"
    return f"Was {old}, until {words}" if old else f"Because {words}"


def _source(line: Entry, *, rate: str) -> str:
    """Where the numbers on a line come from, with a mark on what nobody accepted yet."""
    likely = line.suggested
    picked = likely is not None and likely.quantity is not None and line.kind != "labour"
    if line.kind == "customer_supplied":
        source = "Customer supplies it"
    elif likely and from_a_job(line):
        source = f"Suggested from {likely.source}" if likely.source else "Suggested"
        agree = f"{likely.jobs} jobs agree" if likely.jobs > 1 else ""
        if notes := "; ".join(filter(None, [likely.differs, agree])):
            source += f" ({notes})"
    elif line.held:
        source = _was(line)
    elif line.source in (WAITING, WAITING_FOR_COST):
        source = ""  # saved by an earlier version
    elif line.source.endswith(PLUS_MARKUP) and line.markup_percent is not None:
        # So that a cost on the wrong line is easy to see.
        cost, markup = money(line.unit_cost), f"{line.markup_percent.normalize():f} % markup"
        source = f"{line.source.removesuffix(PLUS_MARKUP)}, your cost {cost}, plus {markup}"
        if line.kind == "service" and line.usual_markup:  # outside work often has its own
            source += ", the usual one"
    else:
        source = line.source or ("Shop labor rate" if rate and line.kind == "labour" else "")
    if line.unit_price is None and line.kind != "customer_supplied" and (own := line.markup_said):
        if line.unit_cost is None:
            source += f"{'; ' if source else ''}{own.percent.normalize():f} % markup on your cost"
        seen = own.words.casefold() in source.casefold()
        source += " for this line only" + ("" if seen else f": \u201c{own.words}\u201d")
    # The words for the price are often the same.
    if (mark := line.if_needed) and mark.words.casefold() not in source.casefold():
        said = f"only if needed: \u201c{mark.words}\u201d"
        source = f"{source}; {said}" if source else said.capitalize()
    if picked:  # no past job says how many, the model does
        source += "; quantity suggested" if source else "Quantity suggested"
    return source


def _with_web(line: Entry, source: str) -> str:
    """The source of the price, and that the part number itself came from a web page."""
    return "; ".join(filter(None, [source, FROM_THE_WEB if line.number_is_from_the_web else ""]))


def _drawn(number: int, doc: Document) -> list[str]:
    """The heading, the lines and the total. This is what a yes is about."""
    priced, totals, subtotal = price(doc)
    rows = [
        f"{START}{number} · {cell(doc.vehicle)}",
        "",
        "| | Item | Qty | Price | Amount | Price from |",
        "|---|---|---:|---:|---:|---|",
    ]
    waiting = []
    lines_apart = [(at, line) for at, line in enumerate(doc.lines, 1) if not line.counts]
    grouped = doc.by_section()
    in_total = [line for _, lines in grouped for line in lines]
    starts = {lines[0][0]: name for name, lines in grouped if name}
    result = doc.calculate() if starts else None
    subtotals = {each.name: money(each.subtotal) for each in result.sections} if result else {}
    for position, line in in_total + lines_apart:
        if section := starts.get(position):
            amount = f"**{subtotals[section]}**" if section in subtotals else ""
            rows.append(f"| | **{cell(section)}** | | | {amount} | |")
        if lines_apart and (position, line) == lines_apart[0]:
            rows.append(f"| | {APART} | | | | |")
        one = priced.get(line.line_id)
        needs = missing(line, one)
        name = cell(line.description) + (f" ({cell(line.code)})" if line.code else "")
        count = line.effective_quantity
        quantity = "" if count is None else f"{count.normalize():f}"
        rate = money(one.unit_price) if one else ""
        if line.kind == "labour":
            quantity = f"{quantity} hr" if quantity else ""
            rate = f"{rate}/hr" if rate else ""
        if needs:
            amount = "**needs " + " and ".join(NEEDS[need] for need in needs) + "**"
            waiting += [position] if line.counts else []
        else:
            amount = money(one.amount if one else None)
        source = cell(_with_web(line, _source(line, rate=rate)))
        rows.append(f"| {position} | {name} | {cell(quantity)} | {rate} | {amount} | {source} |")
    if not doc.lines:
        rows.append("| | Nothing added yet | | | | |")
    rows.append("")
    if totals:
        rows.append(f"Subtotal {money(totals.subtotal)}  ")
        if totals.card_fee is not None and doc.card_fee:
            rows.append(f"Card fee ({doc.card_fee.percent}%) {money(totals.card_fee)}  ")
        rows.append(f"Sales tax ({doc.tax_percent}%) {money(totals.tax)}  ")
        rows.append(f"**Total {money(totals.total)}**")
    elif doc.lines:
        lines = ", ".join(map(str, waiting))
        if waiting:
            rows.append(
                f"**Not finished:** line {lines} still needs an answer."
                if len(waiting) == 1
                else f"**Not finished:** lines {lines} still need answers."
            )
        if not in_total:
            rows.append(
                "**Not finished:** there is nothing in the total yet. Every line is only if needed."
            )
        if doc.tax_percent is None:
            rows.append("**Not finished:** the quote needs a sales tax rate.")
        rows.append(f"Priced so far {money(subtotal)}, before tax.")
    return rows


def _off_the_pdf(doc: Document) -> Iterator[str]:
    """The "if needed" lines that are left out of the PDF, because a blank reads as free."""
    priced = doc.priced()
    for line in doc.lines:
        if not line.counts and (needs := missing(line, priced.get(line.line_id))):
            still = " and ".join(NEEDS[need] for need in needs)
            yield f"**Not on the PDF yet:** {cell(line.description)}. It still needs {still}."


def _percent(value: Decimal | None) -> str:
    return "" if value is None else f"{value.normalize():f}%"


def _rate(doc: Document, which: str) -> str:
    """A rate as the app read it, to check beside the owner's words."""
    if which == "tax":
        return f"sales tax {_percent(doc.tax_percent)}"
    if which == "labor":
        return f"labor {money(doc.hourly_rate)} an hour"
    return f"markup {_percent(doc.markup_percent)}"


def _how_to_settle(doc: Document) -> str:
    """What the owner can write. Each of these is one that the app takes."""
    waiting = [line for line in doc.lines if line.needs_review(doc.vehicle)]
    unknown = [line for line in waiting if has_no_vehicle(line)]
    others = [line for line in waiting if line not in unknown]
    said = []
    if len(unknown) > 1:
        which = " for the ones without a vehicle" if others else ""
        said.append(f"If they fit, say “all parts fit”{which}.")
    elif unknown:
        others = waiting
    if others:
        lines, open_ones = called_lines(doc), {line.line_id for line in waiting}
        first = others[0]
        words = how_to_name(first.line_id, lines, open_ones, first.description)
        if len(others) == 1:
            also = f" For {cell(first.description)}," if said else " If it fits,"
            said.append(f"{also.strip()} say “{words}”.")
        else:
            each = f"Name each {'other ' if said else ''}part that fits, such as “{words}”"
            said.append(f"{each}." if said else f"{each}, or say “they all fit”.")
    return " ".join(said)


def _own_markups(doc: Document) -> Iterator[str]:
    """The lines that the markup of this quote doesn't change, because they have their own."""
    ours = doc.markup_percent
    for number, line in enumerate(doc.lines, 1):
        own = line.markup_percent
        if ours is None or own is None or own == ours or line.unit_cost is None:
            continue
        if line.unit_price is None:
            yield f"**Line {number} keeps its own markup of {_percent(own)}.**"


def block(
    number: int,
    doc: Document,
    stated: Set[Decimal] = frozenset(),
    unused: Sequence[str] = (),
    rates: Mapping[str, str] | None = None,
    past: tuple[str, Sequence[str]] | None = None,
    *,
    no_labor: bool = False,
    pdf: str = "",
) -> str:
    """`stated` holds the numbers the user wrote. Another year or engine size is pointed out.

    `unused` are the prices and times in their latest message that no line took.
    `rates` are their words for each rate that this reply has set. `past` is a similar past job,
    and what it had and this quote doesn't. `no_labor` means that it may have been forgotten.
    `pdf` is the link to the PDF of an accepted quote.
    """
    totals = price(doc)[1]
    rows, finished = _drawn(number, doc), totals is not None
    if doc.version:
        rows += ["", f"**Version:** {cell(doc.version)}"]
    if doc.budget is not None:
        room = totals.budget_left if totals else None
        over = room is not None and room < 0
        rest = "" if room is None else f" {money(abs(room))} {'over it' if over else 'left'}."
        rows += ["", f"**Budget {money(doc.budget)}.**{rest} This is not on the PDF."]
    for note in (checks := _to_check(doc)):
        rows += ["", note]
    if checks:
        rows += ["", _how_to_settle(doc)]
    if any(line.suggested for line in doc.counted()):
        amount = "total" if finished else "amount"
        rows += ["", f"This {amount} includes suggested values. Check the lines that say so."]
    elif any(line.suggested for line in doc.lines):
        rows += ["", "Some values are suggested. Check the lines that say so."]
    if rates:
        read = ", ".join(_rate(doc, which) for which in rates)
        said = ", ".join(f"\u201c{cell(words)}\u201d" for words in dict.fromkeys(rates.values()))
        rows += ["", f"**Rates for this quote only:** {read}. You wrote {said}."]
    rows += [row for note in _own_markups(doc) for row in ("", note)]
    for note in _other_vehicles(doc):
        rows += ["", note]
    if left := list(dict.fromkeys(unused)):
        more = f", and {len(left) - _MOST_UNUSED} more" if len(left) > _MOST_UNUSED else ""
        rows += [
            "",
            f"**Not used from your message:** {'; '.join(map(cell, left[:_MOST_UNUSED]))}{more}.",
        ]
    if past:
        job, parts = past
        more = f" and {len(parts) - MOST_PARTS} more" if len(parts) > MOST_PARTS else ""
        had = f"{cell(job)} {ALSO_HAD} {', '.join(map(cell, parts[:MOST_PARTS]))}{more}"
        rows += ["", f"**Not on this quote:** {had}. Say which to add, or \u201cno\u201d."]
    rows += [row for note in _off_the_pdf(doc) for row in ("", note)]
    if no_labor:
        rows += ["", NO_LABOR]
    elif finished and not doc.accepted():
        ask = "**Not accepted yet.** If it is right, say “looks good” to accept this quote."
        rows += ["", f"{ask} The PDF can only be made after that."]
    if finished and not doc.customer:
        rows += ["", "The PDF needs the customer's name. Write “customer:” and the name."]
    if unsaid := _unsaid(doc.car, stated):
        them = "them" if len(unsaid) > 1 else "it"
        rows += ["", f"**Check {' and '.join(unsaid)}.** You did not give {them}."]
    if finished and doc.accepted() and pdf:
        rows += ["", f"**[Open the PDF]({pdf})**", ""]
        rows += ["The link works for 24 hours, for everyone who has it."]
    if finished and doc.accepted():
        return "\n".join([*rows, "", AGREED])
    rows += ["", "Check that each part fits before you send this.", "", END]
    return "\n".join(rows)


def shows(
    reply: str, number: int, doc: Document, clean: Callable[[str], str] = lambda text: text
) -> bool:
    """Whether the app drew this very quote in the reply: the same lines, amounts, total and
    doubts about the fit. `clean` takes out the names that the reply has lost too."""

    def words(text: str) -> str:
        return f" {' '.join(re.findall(r'\w+', text))} "  # the chat window may change the spacing

    seen = words(reply)
    return all(
        words(clean(part)) in seen for part in ("\n".join(_drawn(number, doc)), *_to_check(doc))
    )
