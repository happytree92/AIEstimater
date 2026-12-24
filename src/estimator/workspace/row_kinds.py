"""Guess what an invoice row is when a past job is imported. The owner corrects it.

A wrong "hours" is the worst guess, because it turns a price into hours on the next quote.
So a row is labor only when its wording clearly says so, and an unclear row stays "unknown".
"""

import re
from functools import lru_cache

# The last word says what a thing is: an oil filter is a filter, waste oil disposal is a fee.
LAST_WORD = {
    kind: re.compile(rf"(?:^| )(?:{words})s?$")
    for kind, words in {
        "fee": (
            "fee|surcharge|freight|shipping|postage|delivery|disposal|recycling|handling"
            r"|[\d.]+ ?% charge|card charge"
        ),
        "service": (
            "alignment|calibration|tun(?:e|ing)(?: credits)?|unlock|resurfac(?:e|ing)"
            "|machin(?:ing|e work|e shop)|boring|honing|balancing|inspection|flush|reflash"
            "|(?:re)?programming|coating|powder ?coat|tow(?:ing)?(?: service)?"
            "|detail(?:ing|(?!s))"  # a full detail is cleaning, "Job details" is a heading
        ),
        "material": (
            "oil|fluid|coolant|antifreeze|atf|grease|lubricant|lube|sealant|sealer|silicone"
            "|adhesive|epoxy|primer|paint|refrigerant|freon|cleaner|degreaser|additive|solvent"
            "|dex-?cool|brake clean|fuel|rag|suppl(?:y|ies)|consumable"
        ),
        "part": (
            "kit|part|hardware|bolt|nut|screw|stud|washer|clip|clamp|fitting|adapter|spacer"
            "|sleeve|insert|bracket|mount|hook|cover|cap|pan|plate|shield|housing|hose|line|pipe"
            "|tube|tank|reservoir|filter|element|gasket|seal|o-ring|ring|bearing|bushing|belt"
            "|pulley|tensioner|chain|gear|sprocket|pump|motor|starter|alternator|generator"
            "|batter(?:y|ies)|coil|plug|injector|sensor|switch(?:es)?|relay|fuse|solenoid|module"
            "|harness(?:es)?|wire|connector|bulb|headlight|taillight|lamp|mirror"
            "|wiper|blade|pad|rotor|drum|shoe|caliper|cylinder|booster|flywheel|disc|disk|cable"
            "|shaft|driveshaft|camshaft|crankshaft|cam|piston|rod|lifter|pushrod|rocker|valve"
            "|spring|head|manifold|header|muffler|converter|turbo|turbocharger|supercharger"
            "|intercooler|radiator|cooler|thermostat|compressor|condenser|evaporator|fan|heater"
            "|shock|strut|arm|joint|link|knuckle|hub|axle|rack|rim|tire|shifter|knob|pedal"
        ),
        # They name work, a flat price or a correction. None says what the amount was for.
        "unknown": (
            "job|package|special|allowance|repair|replacement|removal|installation|install"
            "|rebuild|change|diagnos(?:tic|is)|diag|charge|deposit|credit|discount|refund"
            "|warranty|[^ ]+ service"
        ),
    }.items()
}
# They follow the thing they describe. So do sizes and grades, which all hold a digit.
DESCRIBES = re.compile(
    r"front|rear|left|right|upper|lower|inner|outer|both|sides?|ends?|wheels?|two|four|pair|set"
    r"|pack|each|new|used|oem|assembly|assy|synthetic|full|dot|quarts?|qts?|gallons?|gal"
    r"|bottles?|cans?|.*\d.*"
)
DONE = r"(?:e?d)?\b(?! (?:kit|valve)s?\b)"
WORK = re.compile(
    r"(?:r ?(?:&|/|and) ?r|remove|replace|install|repair|rebuild|change|swap|fit|refit|adjust"
    r"|check|clean|inspect|diagnose|troubleshoot)" + DONE
)
OUTSIDE_WORK = re.compile(
    r"(?:resurface|bore|hone|align|calibrate|flush|(?:re)?program|outsource"
    r"|(?:(?:tire|wheel)s? )?mount (?:and|&) balance)" + DONE
)
RATE = (  # the shop's price for an hour, as an item name
    r"(?:(?:mechanic|technician|tech)(?:['\u2019]?s)?[ -]+(?:(?:hourly[ -]+)?rate|labou?r)"
    r"|(?:shop|labou?r|hourly)[ -]+(?:hourly[ -]+)?rate)\b|hourly\W*$"
)
LABOR = re.compile(
    rf"(?:\S+ )?labou?r\b|.* labou?r$|(?:shop )?(?:hours|hrs)$|(?:\S+ )?lbr\b|(?:{RATE})$"
)
# Labor in the wording, and yet the quantity is not hours that the shop worked.
NOT_HOURS = re.compile(
    r"(?:labou?r|lbr|rate)[ -](?:day|saver|saving|fee|charge|warranty|guarantee|total|cost)s?\b"
    r"|\b(?:charge|fee)s?$|\b(?:price|deposit|prepaid|balance due|included|minimum)\b|\nparts?$"
    r"|\$|\d\d\.00\b|\d{3}\.\d\d\b|\d total\b|\boutside shop\b"  # money, but not 3.73 gears
    r"|\bx ?\d+\b|\bqty\b|\bper (?:tire|wheel|axle|job)\b|\b(?:storage|rental)\b"
    r"|\b(?:tire rotation|rotate tires|mount\w* (?:and|&) balanc\w*)\b|\bflat *(?:[,.;)\n]|$)"
    r"|\b(?:flat|fixed|set|menu)(?: \w+)?[ -]?(?:rate|price|fee|charge|cost)|lump sum"
    r"|(?:[&+/]|\b(?:and|with|plus|no|free|incl\w*\.?)) *(?:shop )?(?:labou?r|lbr)"
    r"|(?:labou?r|lbr|rate) *(?:[&+/,]|w/|and|with|plus) *(?:parts?|materials?|supplies)\b"
    r"|\b(?:tires?|balanc(?:e|ing)|mount(?:ing)?|machine shop|outside|total) (?:labou?r|lbr)"
    r"|\b(?:labou?r|lbr|rate|parts?|materials?) incl\b|\bincludes (?:parts|materials?)\b"
    r"|\b(?:special|discount(?:ed)?|payment|refund|credit|sub-?let|subcontract\w*|outsourc\w*)\b"
)


_NAMES = re.compile(r":|\s[-\u2013\u2014]+\s")
# What follows only describes it: "Clutch kit with release bearing".
_DETAILS = re.compile(r"[,;(]|\.(?:\s|$)|\b(?:with|for|to|of|on|by|from|in|as|at)\b")
_CODE = re.compile(r"(?=.*\d)\S+")
_DIGITS = re.compile(r"\d+")
_A_RATE = re.compile(RATE)


def named(text: str) -> tuple[str, ...]:
    """What the wording names, in order. "Labor:Brakes" and "Brakes - labor" hold two names."""
    # Only that there is a number matters, not which one. Thousands of part numbers look alike then.
    text = _DIGITS.sub("0", text)
    return _known_names(text) if len(text) <= 200 else tuple(_names(text))


@lru_cache(maxsize=4096)  # thousands of past rows have the same few names
def _known_names(text: str) -> tuple[str, ...]:
    return tuple(_names(text))


def _names(text: str) -> list[str]:
    kinds = []
    for part in _NAMES.split(text):
        name = _DETAILS.split(part, maxsplit=1)[0].strip()
        if LABOR.match(name):
            kinds.append("hours")
        elif WORK.match(name):
            kinds.append("unknown")
        elif OUTSIDE_WORK.match(name):
            kinds.append("service")
        elif "fuel wheel" in name:  # a make of wheel
            kinds.append("part")
        elif name not in ("part", "parts"):  # a heading for any part, oil included
            words = name.split()
            while words and DESCRIBES.fullmatch(words[-1]):
                words.pop()
            name = " ".join(words)
            kinds += [kind for kind, last in LAST_WORD.items() if last.search(name)][:1]
    return kinds


def guess_kind(item: str, description: str) -> str:
    """One of the kinds in `history.Categories`. The item name counts before the description."""
    item, description = (" ".join(text.casefold().split()) for text in (item, description))
    wording = f"{item}\n{description}"
    code = _CODE.fullmatch(item)
    if (not item or code) and (rate := _A_RATE.match(description)):
        item, description = rate[0], description[rate.end() :].lstrip(" -.,:")  # in one column
    if "credits" in (item or description):  # bought for a tune, or money given back
        bought = re.search(r"\btun(?:e|ing)\b", wording) and "refund" not in wording
        return "service" if bought else "unknown"
    heading = named(item)
    kinds = [*heading, *named(description)]
    if "hours" in kinds:
        flat = NOT_HOURS.search(f"{wording}\n{item}\n{description}")
        # "Labor:Spark plugs" may count the plugs. "Labor" for a water pump is ordinary, and
        # "Labor" for towing or supplies is one price, unless a rate is for work named first.
        work = re.search(RATE, item) and re.match(rf"{WORK.pattern}|wire\b", description)
        one_price = {"fee"} if work else {"fee", "service", "material"}
        mixed = not {"hours", "unknown"}.issuperset(heading) or one_price.intersection(kinds)
        return "unknown" if flat or mixed or kinds[0] != "hours" else "hours"
    if kinds:
        return kinds[0]
    # A catalogue code or the heading "Parts", with a description that says no more.
    return "part" if code or item in ("part", "parts") else "unknown"
