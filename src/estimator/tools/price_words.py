"""What words say about a number: a cost, a selling price, a change, or the vehicle (ADR-0042)."""

import re
from collections.abc import Set
from typing import Literal

type What = Literal["hours", "supplier_cost", "selling_price"]

# --- Changes --------------------------------------------------------------------------------

CHANGE = r"(?:discount|change|break|rebate|credit)"
PERCENT = re.compile(r" ?(?:%|(?:percent|pct)\b)")
_CHANGE = (
    r"\b(?:lower|raise|bump|drop|knock|cut|reduce|increase|decrease|trim|shave|deduct|subtract"
    r"|remove|add)"
)
_BARE = r"(?: (?:another|the|it|that|this|price|cost|labou?r|time|hours|by|about|up|down))*"
_CHANGED_BEFORE = re.compile(
    rf"\b(?:another|extra|additional|minus|less|more|from|plus) $|\+ $"
    rf"|(?:{_CHANGE}|\boff){_BARE} $"
    rf"|{_CHANGE}(?: \S+){{1,5}} (?:price|cost|by) $"
    r"|\bbreak of $"
    r"|\b(?:discount|rebate|save|credit|deposit)(?: is)?(?: (?!(?:to|is|now)\b)\w+){0,3} $"
)
# "Drop the price $20" changes it. "Drop links $20" and "drop the pan, 2 hours" don't.
_CHANGED_MONEY = re.compile(
    rf"\b(?:up|down|under|below|over|above)(?: by)? $|\bgive(?: (?:him|her|them))?(?: back)? $"
    rf"|(?:(?!\badd){_CHANGE} (?:the|it|that|this)|\b(?:bump(?! ?(?:stop|steer))|raise|reduce))\b"
    r"(?!.*(?: to| at| is|:|=) $)"
)
_CHANGED_PERCENT = re.compile(rf"{_CHANGE}\b|\b(?:give|gets?|went|goes|mark)\b")
_CHANGED_AFTER = re.compile(
    r" (?:too (?:high|low|much)|down(?! from)|back(?= (?:on|to|for|off)\b| ?$)"
    r"|more(?! or less)|less|extra|additional|minus|(?:(?:knocked|taken|shaved|cut) )?off|ago)\b"
    # A "break" is often a brake.
    r"| (?:price )?break\b(?! (?:pads?|rotors?|jobs?|lines?|fluid|shoes?|clean|cal|kit))"
    r"|(?!(?: with)? no\b| without\b)(?: \w+){0,3} (?:discount|rebate|credit|deposit)\b"
    r"|(?: \w+)? (?:cheaper\b|(?:lower|higher)\b(?! \w+ ?\w*$))"
    r"| (?:over|under|above|below|on top of)\b(?: \w+){0,4}"
    r" (?:costs?|pay|paid|invoice|wholesale|list|retail|book|quote|usual|said|that)\b"
)
HALF_PRICE = re.compile(r" (?:off|price)\b")
# "1.3 times cost" and "30 points over cost" say how much to add to a price, and are none.
_FACTOR_BEFORE = re.compile(
    r"(?:\b(?:times|multipl(?:y|ied) by|divided?(?: [a-z]+){0,3} by)|[*\u00d7]) ?$"
)
_TIMES_X = re.compile(r"\bx ?$")  # "belt x 45" is a price, "belt x 1.3" and "cost x 45" are none
_COST_OVER = re.compile(r"\bcosts? ?/ ?$")  # "cost / .7"
_MARKUP_IS = re.compile(r"\bmark(?:ed)? ?-?up(?: is| of| at)? $")  # "markup 1.4"
_COST_X = re.compile(r"\b(?:costs?|prices?|it|that|paid|pay) x ?$")
_FACTOR_AFTER = re.compile(
    r" ?(?:times\b|x\b(?! ?[$\d])|[*\u00d7]|multiplied\b|(?:percentage )?(?:points?|pts?)\b"
    r"|markup\b|multiplier\b|on (?:(?:my|our|the) )?costs?\b)"
)
_OF_COST = re.compile(r" (?:my|our|the) cost\b")  # "1.3 my cost", but "45 my cost" is one
_OVER_BEFORE = re.compile(r"\b(?:over|above|on top of) $")
_OVER_AFTER = re.compile(
    rf"(?:{PERCENT.pattern})? (?:over|above|on top)\b(?! (?:the counter|at)\b)"
)
OFF = re.compile(rf"(?:{PERCENT.pattern})? ?off\b")


def is_factor(head: str, tail: str, *, small: bool, count: bool = False) -> bool:
    """Whether the words right beside a number make it a factor or points.

    `small` is a number without a sign that is too little for most parts, such as 1.3.
    `count` is one that may say how many: "plugs x 4".
    """
    by = _TIMES_X.search(head) and (small or count or _COST_X.search(head))
    return bool(
        by
        or _FACTOR_BEFORE.search(head)
        or _FACTOR_AFTER.match(tail)
        or _COST_OVER.search(head)
        or (small and (_OF_COST.match(tail) or _MARKUP_IS.search(head)))
    )


def changes(head: str, tail: str, *, hours: bool) -> bool:
    """Whether the words before and after a number make it a change, and no price or time."""
    over = _OVER_BEFORE.search(head) or _OVER_AFTER.match(tail)
    if percent := PERCENT.match(tail):
        tail = tail[percent.end() :]
    return bool(
        (not hours and (over or _CHANGED_MONEY.search(head)))
        or head.endswith(" -")
        or (percent and _CHANGED_PERCENT.search(head))
        or _CHANGED_BEFORE.search(head)
        or _CHANGED_AFTER.match(tail)
    )


_TAKES_OFF = re.compile(r"\b(?:off|less|minus|discount|knock|cheaper)\b")
_WHOLE = re.compile(r"\b(?:total|altogether|all in|price)\b")
_ON_IT = re.compile(r"\b(?:off|on|from|below|under|old)\b")
_ASKS_WHOLE = re.compile(
    r"\b(?:whole|total|full|final|new) (?:price|time|number|hours)\b|\bhow many hours\b"
)
_YES = re.compile(r"\s*(?:yes|yep|yeah|yup|correct|right|exactly)[ .!]*")
# All of the answer. "Less than the price" and "what's the price now" pick nothing.
_PICKED = re.compile(
    r"\s*(?:(?:yes|yep|yeah|yup)[, ]+)?(?:(?:it'?s|it is|that'?s|that is|i mean|i meant) )?"
    r"(?:the )?(?:(?:new|whole|full|total|final) )?(?:price|time|hours|total)(?: now)?[ .!]*"
)
_EITHER = re.compile(r"\b(?:off|or|amount|change|discount|not?)\b|n't\b")


def takes_off(words: str) -> bool:
    """Whether a change surely makes it less."""
    return bool(_TAKES_OFF.search(words)) and not re.search(r"\b(?:add|more|plus|up)\b", words)


def says_whole(words: str, *, named: bool) -> bool:
    """Whether the words beside a number say that it is all of the price: "the kit is 420"."""
    return named or bool(_WHOLE.search(words))


def is_on_it(words: str) -> bool:
    """Whether a small number may still be a change: "thirty bucks on the kit"."""
    return bool(_ON_IT.search(words))


def _question(reply: str) -> str:
    """The last question in a reply, if the reply ends with it."""
    text = reply.replace("[The quote was shown here.]", "").casefold().strip()
    return re.split(r"[.!?\n]", text[:-1])[-1] if text.endswith("?") else ""


def asks_whole(reply: str) -> str:
    """The question, if the chat asked for the whole price or time and for nothing else."""
    question = _question(reply)
    whole = _ASKS_WHOLE.search(question) and not _EITHER.search(question)
    return question if whole else ""


def picks_whole(reply: str, answer: str) -> bool:
    """Whether "the new price" answers "Is that the new price or the amount off?".

    Or whether they say yes to "Is that the new price?".
    """
    question, answer = _question(reply), answer.casefold()
    if _YES.fullmatch(answer) and re.match(r"\s*(?:so |then )*(?:is|was) ", asks_whole(reply)):
        return True
    asked = _ASKS_WHOLE.search(question) and re.search(r"\bor\b", question)
    return bool(asked and _PICKED.fullmatch(answer.replace("\u2019", "'")))


# --- Costs and selling prices ------------------------------------------------------------------

_THEM = r"(?:cust(?:omers?)?|client|he|she|they|him|her|them)"
_TO_THEM = r"(?:to |the |my |a )*(?:cust(?:omer)?|client|him|her|them)\b"
_THEIRS = r"(?<!customer )(?<!customer's )(?<!his )(?<!her )"
_COSTS = re.compile(
    r"\b(?:costs?|costing|charg(?:e|es|ed|ing)|r[ua]ns?|running|bill(?:s|ed)?|sells?) (?:me|us)\b"
    rf"|{_THEIRS}\bcost(?:s|ing)?\b(?! {_TO_THEM})|\b(?:they|he|she|dealer) charged?\b"
    r"|\b(?:charges|supplier|vendor|dealer|wholesale|markup)\b"
)
_SELLS = re.compile(
    r"\b(?:sell|sells|selling|retails?|bill)\b(?! (?:me|us|was|is|came)\b)"
    r"|(?<!they )(?<!he )(?<!dealer )\bcharg(?:e|ed|ing)\b(?! (?:me|us)\b)"
    rf"|\b(?:cost|costs|price) {_TO_THEM}|\bcustomer(?:'s)? (?:cost|price)\b"
    rf"|\bto (?:the |my )?(?:cust(?:omer)?|client)\b|\b{_THEM} gets?\b"
)
# These speak of a selling price too, but not so clearly that they could contradict the AI.
_PRICE = re.compile(
    r"\bpric(?:e|es|ed|ing)\b|% ?off\b|\bdiscount|\bto (?:him|her|them)\b"
    r"|\b(?:he|she|customer|client)(?:'ll| can| could| will) (?:do|go)\b"
)
_PAYS = re.compile(r"\b(?:pay|pays|paying|paid)\b")
_THEY_PAY = re.compile(
    rf"{_PAYS.pattern} (?:me|us)\b|\b{_THEM} paid\b"
    rf"|\b{_THEM}(?: (?!i |we |me )\S+){{0,3}} pay(?:s|ing)?\b"
)
_MARKUP = re.compile(r"\bmark(?:ed)?(?: (?:it|that|them))?[ -]?up\b|\bcost plus\b(?! ?[$\d])")
MARKUP_SIZE = re.compile(rf"{PERCENT.pattern} (?:{_MARKUP.pattern})")
_NONE = re.compile(r"(?:\b(?:no|not|without|skip|forget)|n't)(?: \w+){0,3} $")


def kinds_in(words: str) -> set[What]:
    """The kinds of price that these words speak of."""
    found: set[What] = set()
    they_pay = _THEY_PAY.search(words)
    if _COSTS.search(words) or (_PAYS.search(words) and not they_pay):
        found.add("supplier_cost")
    if _SELLS.search(words) or they_pay:
        found.add("selling_price")
    return found


def called_by(own: str, zone: str) -> frozenset[What]:
    """What the words beside a number call it, or else those a little further away."""
    return frozenset(kinds_in(own) or kinds_in(zone))


def calls_it_price(own: str, kinds: Set[What]) -> bool:
    """Whether the owner's own words call it what the customer pays."""
    return "selling_price" in kinds or bool(_PRICE.search(own) and "supplier_cost" not in kinds)


def wants_markup(message: str) -> bool:
    """Whether the owner says to charge the cost plus the shop's markup."""
    text = message.casefold().replace("\u2019", "'")
    return any(not _NONE.search(text[: said.start()][-60:]) for said in _MARKUP.finditer(text))


# --- Questions about the vehicle ----------------------------------------------------------------

_ABOUT_CAR = re.compile(
    r"\b(?:engine|motor|year|miles|mileage|odometer|trans(?:mission)?|automatic|manual|speed|model"
    r"|trim|vin|lit(?:er|re)s?|cylinders?|size|vehicle|many)\b"
)
_ABOUT_QUOTE = re.compile(r"\b(?:hours?|labou?r|costs?|charge|prices?|pay|sell|quote)\b")


def is_about_the_car(question: str) -> bool:
    """Whether the chat asked about the vehicle, so that a bare "350" is no price."""
    *questions, _ = question.casefold().split("?")
    asked = " ".join(re.split(r"[.!;]", text)[-1] for text in questions)
    return bool(_ABOUT_CAR.search(asked)) and not _ABOUT_QUOTE.search(asked)
