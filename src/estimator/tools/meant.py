"""Check that the user's words about a number fit the line it is going on (ADR-0039).

`stated.py` proves that the user wrote a number. This proves what it was for. The model
picks the line, so "the flywheel costs me $300" must not price the clutch kit. If the words
name another line, or something the quote doesn't have, the app refuses and the user is asked.
"""

import re
from collections.abc import Sequence

from estimator.tools.stated import About
from estimator.workspace.documents import Entry

# Words that say nothing about which item is meant.
_NEUTRAL = {
    *("the", "that", "that's", "this", "they", "they're", "them", "these", "those", "it's", "its"),
    *("are", "was", "were", "for", "our", "your", "his", "her", "their", "you", "she", "and"),
    *("one", "each", "apiece", "cost", "costs", "costing", "price", "prices", "priced", "pay"),
    *("pays", "paid", "charge", "charges", "sell", "sells", "selling", "sale", "buy", "bought"),
    *("get", "gets", "got", "use", "using", "put", "set", "make", "let's", "lets", "say", "call"),
    *("about", "around", "please", "thanks", "thank", "okay", "yes", "yep", "yeah", "just", "with"),
    *("can", "will", "would", "should", "could", "does", "did", "have", "has", "need", "needs"),
    *("think", "take", "takes", "part", "parts", "item", "line", "job", "work", "labour", "labor"),
    *("time", "hour", "hours", "hrs", "dollar", "dollars", "bucks", "cad", "usd", "tax", "plus"),
    *("shop", "supplier", "vendor", "dealer", "wholesale", "retail", "list", "customer", "from"),
    *("now", "but", "also", "here", "new", "total", "same", "book", "rate", "all", "not", "out"),
    *("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"),
    *("thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"),
    *("twenty", "half", "quarter"),
    *("i'd", "i'll", "it'll", "we'll", "whole", "entire", "complete", "everything", "do"),
    *("replace", "install", "fit", "swap", "remove", "change"),
    *("which", "what", "how", "much", "many", "per", "quote", "charging", "going", "today"),
}
_VERBS = {"is", "are", "was", "were", "has", "have", "cost", "costs"}
_COST = {"cost", "costs", "costing", "wholesale", "supplier", "vendor", "buy", "bought"}
_PAY = {"pay", "pays", "paid", "paying"}
_SELL = {"sell", "sells", "selling", "charge", "charges", "charging", "retail"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.casefold())


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def names(text: str) -> set[str]:
    """The words that identify an item, such as {"clutch", "kit"}."""
    return {
        _stem(word)
        for word in _words(text)
        if len(word) > 2 and not word.isdigit() and word not in _NEUTRAL
    }


def _code(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def same_item(description: str, *record: str) -> bool:
    """Whether a name shares a word or a part number with the shop's record of the item."""
    codes = {_code(text) for text in record if len(_code(text)) > 3}
    return bool(names(description) & names(" ".join(record))) or any(
        code in _code(description) for code in codes
    )


def _waiting(line: Entry) -> bool:
    if line.kind == "labour":
        return not line.hours_confirmed
    return line.unit_price is None and line.unit_cost is None


def _head(description: str) -> str:
    """ "Clutch kit with release bearing" is a clutch kit, not a rival for the bearing."""
    return re.split(r"\b(?:with|includes|including|for)\b", description, flags=re.I)[0]


def _named(text: str, line: Entry, *, rival: bool = False) -> set[str]:
    found = names(text) & names(_head(line.description) if rival else line.description)
    if len(_code(line.code)) > 3 and _code(line.code) in _code(text):
        found |= names(line.description) | {_code(line.code)}
    return found


def wrong_line(
    about: About, line: Entry, others: Sequence[Entry], vehicle: str, *, each: bool = False
) -> str | None:
    """Why these words don't belong to `line`, or None if they can.

    The closest text that names any line decides.
    """
    alike = [other for other in others if (other.kind == "labour") == (line.kind == "labour")]
    plain = not names(line.description)  # such as "Labour", which any words can fit
    split = "how to split the hours" if line.kind == "labour" else "what each one costs"
    shared = f"Those words name more than one line. Ask {split}."
    pair = names(about.paired)
    if pair and not each and not pair <= names(line.description) | names(vehicle):
        # "The flywheel and the kit cost $900", but not "the flywheel is here and the kit ..."
        alone = not _VERBS & set(_words(about.paired))
        if alone and any(pair <= names(other.description) for other in alike):
            return shared
    for distance, text in enumerate((about.beside, about.sentence, about.message)):
        mine = _named(text, line)
        # Right beside the number any line's name counts. Further away, only rivals for it.
        near = not (mine or distance or plain)
        rivals = [*alike, *(o for o in others if near and o not in alike)]
        for other in rivals:
            theirs = _named(text, other, rival=True)
            if not theirs or theirs < mine:
                continue
            if not mine or theirs > mine:
                return f"Those words are about {other.description}. Use that line, or ask."
            if theirs != mine:
                if each:
                    continue  # "the seal and the bearing are $40 each"
                return shared
            # "The kit" fits both kits. A full name, or the only one still waiting, settles it.
            full = mine >= names(line.description)
            other_full = theirs >= names(_head(other.description))
            if full != other_full:
                if other_full:
                    return f"Those words are about {other.description}. Use that line, or ask."
                continue
            if _waiting(line) and not _waiting(other):
                continue
            return "Those words fit more than one line. Ask which one they mean."
        if mine:
            return None
        if not distance and not plain and (unknown := names(text) - names(vehicle)):
            return (
                f"The user was talking about “{' '.join(sorted(unknown))}”, which does not match "
                "this line. Ask them for this line's number by name."
            )
    return None


def wrong_meaning(about: About, meaning: str) -> str | None:
    """Why "my cost" can't be used as a selling price, or the reverse."""
    for text in (about.beside, about.sentence):
        words = set(_words(text))
        sells = bool(words & _SELL) or ("customer" in words and bool(words & _PAY))
        costs = bool(words & _COST) or (bool(words & _PAY) and "customer" not in words)
        if sells and costs:
            return "Those words mention both cost and selling price. Ask which one it is."
        if costs and meaning == "selling_price":
            return (
                "The user called that a cost. Use supplier_cost, or ask them to write the "
                "selling price."
            )
        if sells and meaning == "supplier_cost":
            return (
                "The user called that a selling price. Use selling_price, or ask them to write "
                "what the shop pays."
            )
        if sells or costs:
            return None
    return None
