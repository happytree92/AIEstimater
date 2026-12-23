"""Check that the user's words about a number fit the line it is going on (ADR-0039).

`stated.py` proves that the user wrote a number. This proves what it was for. The model
picks the line, so "the flywheel costs me $300" must not price the clutch kit. If the words
name another line, or something the quote doesn't have, the app refuses and the user is asked.
A bare number always works, so a refusal never traps the user.
"""

import re
from collections.abc import Sequence
from itertools import pairwise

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
    *("i'd", "i'll", "it'll", "we'll", "whole", "entire", "complete", "everything", "do", "itself"),
    *("replace", "install", "fit", "swap", "remove", "change", "charging", "going", "today"),
    *("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"),
    *("thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"),
    *("twenty", "half", "quarter", "pair", "couple", "both", "dozen", "some", "any", "other"),
    *("which", "what", "how", "much", "many", "per", "quote", "quoted", "there", "then", "than"),
    *(
        "i'm",
        "we're",
        "shop's",
        "customer's",
        "client",
        "what's",
        "car",
        "truck",
        "vehicle",
        "van",
        "paying",
    ),
    *("let", "know", "tell", "send", "give", "show", "check", "print", "email", "hey", "hello"),
    *("own", "alone", "sorry", "nope", "oops", "correct"),
    # Hedges and everyday verbs.
    *("figure", "figured", "probably", "maybe", "guess", "reckon", "believe", "roughly", "approx"),
    *("approximately", "actually", "really", "basically", "usually", "normally", "sure", "fine"),
    *("good", "well", "like", "want", "want's", "wants", "looking", "looks", "seems", "comes"),
    *("came", "run", "runs", "ran", "ended", "works", "order", "ordered", "found", "listed"),
    *("been", "being", "had", "when", "where", "since", "because", "until", "after", "again"),
    # Says where a part came from, not which one it is.
    *("oem", "aftermarket", "genuine", "stock", "factory", "original", "used", "reman"),
}
# Doing the work. On a labour line these say nothing about which. On a part they mean that the
# number covers more than the part.
_WORK = {"replacement", "installation", "removal", "install", "job", "work", "labour", "labor"}
_VERBS = {"is", "are", "was", "were", "has", "have", "cost", "costs", "will", "need"}
_VERBS |= {"needs", "want", "wants", "should", "would"}
_SHORT_IS = {"here's", "it's", "that's", "there's", "they're"}
_OURS = {"me", "us", "we", "our", "my", "i", "i'm", "we're"}
_COST = {"cost", "costs", "costing", "pay", "pays", "paid", "paying", "charge", "charges"}
_PAY = {"pay", "pays", "paid", "paying"}
_CHARGE = {"charge", "charges"}
_POLITE = {"just", "please", "so", "ok", "okay", "yes", "and", "can", "you", "let's"}
_SOURCE = {"supplier", "vendor", "dealer", "wholesale"}
_SELL = {"sell", "sells", "selling", "retail"}
_CUSTOMER = {"customer", "customers", "client"}
_CUSTOMER_PAYS = re.compile(r"\b(?:customer|client)(?:'s)? (?:cost|costs|pays?|paid|price)\b")
_SHOP_PAYS = re.compile(r"\bshop(?:'s)? (?:cost|costs|pay|pays|paid|price)\b")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.casefold())


def _stem(word: str) -> str:
    word = word.removesuffix("'s")
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _item(word: str) -> bool:
    return len(word) > 2 and not word.isdigit() and word not in _NEUTRAL


def names(text: str) -> set[str]:
    """The words that identify an item, such as {"clutch", "kit"}."""
    return {_stem(word) for word in _words(text) if _item(word)}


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
    if line.kind == "labour" and found - _WORK:
        return found
    # "Replacement" alone does not say which job.
    return found - _WORK if line.kind == "labour" else found


def _other_item(text: str, line: Entry, known: set[str]) -> set[str]:
    """Words for an item that only shares a word with this line, such as a clutch cable.

    English names an item last: "flywheel bolts" are bolts, "LUK clutch kit" is a clutch kit.
    """
    ours = names(line.description)
    mine = _named(text, line)
    extra = names(text) - ours - known
    if not mine or not extra or _code(line.code) in mine:
        return set()
    if names(_head(line.description)) - mine:
        return extra  # each has its own word: "clutch cable" and "clutch kit"
    words = _words(text)
    after = {
        _stem(second)
        for first, second in pairwise(words)
        if _stem(first) in ours and _stem(second) in extra
    }
    # "The bolts for the flywheel cost me": the item comes before "for".
    lead, found, rest = text.partition("#")[0].partition(" for ")
    if found and names(lead) & extra and _named(rest, line):
        after |= names(lead) & extra
    return after


def _verb_at(words: list[str]) -> int | None:
    """Where a clause without a number has its verb. "Cost" in one is a noun: "dealer cost on"."""
    for index, word in enumerate(words):
        if word in _VERBS - {"cost", "costs"}:
            return index
        if word in _SHORT_IS and words[index + 1 : index + 2] not in (["with"], ["for"]):
            return index
    return None


def _complete(beside: str, line: Entry) -> bool:
    """Whether the number's clause stands alone: the item, then a verb, then the number.

    "The kit costs me $40" does. "10 hours for the clutch" and "kit: my cost is $40" don't.
    """
    lead = beside.partition("#")[0]
    words = re.findall(r"[a-z0-9]+(?:'[a-z]+)?|:", lead.casefold())
    ours = names(line.description)
    last = max((i for i, word in enumerate(words) if _stem(word) in ours), default=len(words))
    return bool({*words[last + 1 : last + 2]} & (_VERBS | {"runs", "takes"}))


def wrong_line(
    about: About, line: Entry, others: Sequence[Entry], vehicle: str, *, each: bool = False
) -> str | None:
    """Why these words don't belong to `line`, or None if they can.

    The closest text that names any line decides.
    """
    alike = [other for other in others if (other.kind == "labour") == (line.kind == "labour")]
    plain = not names(line.description)  # such as "Labour", which any words can fit
    split = "what each one costs, such as $40 each"
    if line.kind == "labour":
        split = "how to split them, such as 8 hours for the clutch and 2 hours for the brakes"
    shared = f"Those words name more than one line. Ask {split}."
    beside, car = about.beside, names(vehicle)
    known = set(car)
    # "The flywheel is here and the kit costs me $40" is two statements, if each stands alone.
    # In "10 hours for the clutch and brakes should do it" the number belongs to both.
    apart: set[str] = set()
    if _complete(beside, line):
        apart = {c for c in (*about.before, *about.after) if _verb_at(_words(c)) is not None}
    coupled = [clause for clause in about.coupled if clause not in apart]
    if line.kind not in ("part", "material"):
        known |= _WORK
    elif (_WORK - {"work"} - set(_words(line.description))) & set(
        _words(" ".join((beside, *coupled)))
    ):
        return (
            "That seems to include the work. Ask what this item costs on its own, and to reply "
            "with just the number."
        )
    together = [clause for clause in about.before if _verb_at(_words(clause)) is None]
    if each and together:
        beside = " ".join((*together, beside))  # "the seal and the bearing are $40 each"
        known |= {word for other in alike for word in names(other.description)}
    else:
        ours = names(line.description)
        # On labour, one job can cover several of the parts on the quote.
        parts = {w for o in others if o not in alike for w in names(o.description)}
        covered = known | (parts if line.kind == "labour" else set())
        for clause in (*about.before, *about.after):
            pair = names(clause) - known or names(clause) - car
            if clause in apart or not pair or pair <= ours:
                continue
            if any(pair & names(other.description) - ours for other in alike):
                return shared  # "the flywheel and the kit cost $900"
            if clause not in coupled or len(_words(clause)) > 5:
                continue
            if _named(clause, line):
                if _other_item(clause, line, known):  # "LUK clutch kit" is still the kit
                    return f"Those words also name something else. Ask {split}."
                continue
            here = beside if _words(beside) else " ".join(about.coupled)
            words = _words(clause)
            subject = names(" ".join(words[: _verb_at(words)]))  # "exhaust" in "exhaust should do"
            if _named(here, line) and subject - covered - ours:
                return f"Those words also name something that is not on this line. Ask {split}."
    for distance, text in enumerate((beside, about.sentence, about.message)):
        mine = _named(text, line)
        # Right beside the number any line's name counts. Further away, only rivals for it.
        near = not (mine or distance or plain)
        for other in (*alike, *(o for o in others if near and o not in alike)):
            theirs = _named(text, other, rival=True)
            if not theirs or theirs < mine:
                continue
            if not mine or theirs > mine:
                return f"Those words are about {other.description}. Use that line, or ask."
            if theirs != mine:
                if each and together and not distance:
                    continue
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
            return (
                "Those words fit more than one line. Ask which one they mean, and to reply with "
                "just the number for it."
            )
        if not distance and not plain:
            unknown = names(text) - names(vehicle)
            if unknown := _other_item(text, line, known) if mine else unknown:
                return (
                    f"The user was talking about “{' '.join(sorted(unknown))}”, which may not be "
                    "this line. Ask for this line's number, and to reply with just the number."
                )
        if mine:
            return None
    return None


def _kinds(text: str, *, answer: bool = False) -> set[str]:
    """Whether words describe what the shop pays, what the customer pays, or it is unclear."""
    spoken = _words(text)
    words = set(spoken)
    paying = words & _COST
    if (words & _CUSTOMER and words & _PAY) or _CUSTOMER_PAYS.search(text.casefold()):
        return {"selling_price"}  # "the customer pays"
    if words & {"me", "us"} and paying:
        return {"supplier_cost"}  # "costs me", "they charge us"
    if words & _CUSTOMER and paying:
        return {"selling_price"}  # "the cost to the customer"
    if words & _SOURCE:
        # "The dealer charges $300" is a cost. "Dealer retail is $300" could be either.
        return {"unclear"} if "retail" in words else {"supplier_cost"}
    if (words & _OURS and paying - _CHARGE) or _SHOP_PAYS.search(text.casefold()):
        return {"supplier_cost"}  # "we pay", "my cost", "what the shop pays"
    if words & _SELL:
        return {"selling_price"}
    if words & _CHARGE:
        # "Charge $40" and "we charge $40", but "they charge $40" could be a sublet cost.
        lead = set(spoken[: min(spoken.index(word) for word in words & _CHARGE)])
        ours = bool(lead & {"we", "i", "i'd", "i'll", "we'll"}) or lead <= _POLITE
        return {"selling_price"} if ours else {"unclear"}
    if paying:
        # "The alignment costs $120" could be either. As an answer, "cost" is clear.
        return {"supplier_cost" if answer else "unclear"}
    return set()


def _answer(replies: Sequence[str]) -> set[str]:
    """The user's latest short answer about which price they meant, such as "my cost"."""
    for reply in reversed(replies):
        words = _words(reply)
        asked = "?" in reply or "how" in words
        denied = "not" in words or any(word.endswith("n't") for word in words)
        if asked or denied or names(reply) or any(c.isdigit() for c in reply):
            continue  # not an answer, such as "the customer is paying by card"
        found = _kinds(reply, answer=True)
        if len(found) == 1 and "unclear" not in found:
            return found
    return set()


def says_selling(about: About) -> bool:
    """Whether the words say that the customer pays this, as in "sell it at $450"."""
    return next((k for t in (about.beside, about.sentence) if (k := _kinds(t))), set()) == {
        "selling_price"
    }


def wrong_meaning(about: About, meaning: str) -> str | None:
    """Why "my cost" can't be used as a selling price, or the reverse."""
    ask = (
        "Ask whether that is what the shop pays or what the customer pays, and to write it again "
        "with the number, such as “my cost is $40” or “sell it at $40”."
    )
    for text in (about.beside, about.sentence):
        found = _kinds(text)
        if not found:
            continue
        if "unclear" in found:
            found = _answer(about.replies) or found
        return None if found == {meaning} else f"The user's words don't say it is that. {ask}"
    return None
