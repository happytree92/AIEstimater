"""Guess what an invoice row is when a past job is imported. The owner corrects it.

A wrong "hours" is the worst guess, because it turns a price into hours on the next quote.
So a row is labor only when its wording clearly says so, and an unclear row stays "unknown".
"""

import re

# The last word says what a thing is: an oil filter is a filter, waste oil disposal is a fee.
LAST_WORD = {
    kind: re.compile(rf"(?:^| )(?:{words})s?$")
    for kind, words in {
        "fee": "fee|surcharge|freight|shipping|postage|delivery|disposal|recycling|handling",
        "service": (
            "alignment|calibration|tun(?:e|ing)|resurfac(?:e|ing)|machin(?:ing|e work|e shop)"
            "|boring|honing|balancing|inspection|flush|(?:re)?programming|reflash"
            "|(?:powder )?coating|tow(?:ing)?(?: service)?"
        ),
        "material": (
            "oil|fluid|coolant|antifreeze|atf|grease|lubricant|lube|sealant|sealer|silicone"
            "|adhesive|epoxy|primer|paint|refrigerant|freon|cleaner|degreaser|additive|solvent"
            "|rag|suppl(?:y|ies)|consumable"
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
OUTSIDE_WORK = re.compile(r"(?:resurface|bore|hone|align|calibrate|flush|(?:re)?program)" + DONE)
LABOR = re.compile(
    r"(?:\S+ )?labou?r\b|.* labou?r$|(?:shop )?(?:hours|hrs)$|(?:\S+ )?lbr\b|hourly(?: rate)?$"
)
# Labor in the wording, and yet the quantity is not hours that the shop worked.
NOT_HOURS = re.compile(
    r"(?:labou?r|lbr)[ -](?:day|saver|saving)\b"
    r"|\b(?:charge|fee)s?\s*$|\b(?:price|deposit)\b|\bx ?\d+\b|\n\s*parts?\s*$"
    r"|\b(?:tire rotation|rotate tires|mount (?:and|&) balance)\b"
    r"|\b(?:flat|fixed|set|menu)[ -]?(?:rate|price|fee|charge|cost)|\bflat *(?:[,.;)\n]|$)|lump sum"
    r"|(?:[&+/]|\b(?:and|with|plus|no|free|incl\w*\.?)) *(?:shop )?(?:labou?r|lbr)"
    r"|(?:labou?r|lbr) *(?:[&+/,]|and) *(?:parts?|materials?|supplies)\b"
    r"|(?:labou?r|lbr) (?:included|incl\b|fee|charge|warranty|guarantee|total|cost|price|deposit)"
    r"|\b(?:tires?|balanc(?:e|ing)|mount(?:ing)?|machine shop|outside|total) (?:labou?r|lbr)"
    r"|\b(?:parts?|materials?) incl(?:uded|\b)|\bincludes (?:parts|materials?)\b|\$|\bspecial\b"
    r"|\b(?:discount|refund|credit|sub-?let|subcontract\w*)\b"
)


def named(text: str) -> list[str]:
    """What the wording names, in order. "Labor:Brakes" and "Brakes - labor" hold two names."""
    kinds = []
    for part in re.split(r":|\s[-\u2013\u2014]+\s", text.casefold()):
        # What follows only describes it: "Clutch kit with release bearing".
        name = re.split(r"[,;(]|\.(?:\s|$)|\b(?:with|for|to|of|on|by|from|in|as|at)\b", part)[0]
        words = name.split()
        name = " ".join(words)
        if LABOR.match(name):
            kinds.append("hours")
        elif WORK.match(name):
            kinds.append("unknown")
        elif OUTSIDE_WORK.match(name):
            kinds.append("service")
        elif name not in ("part", "parts"):  # a heading for any part, oil included
            while words and DESCRIBES.fullmatch(words[-1]):
                words.pop()
            name = " ".join(words)
            kinds += [kind for kind, last in LAST_WORD.items() if last.search(name)][:1]
    return kinds


def guess_kind(item: str, description: str) -> str:
    """One of the kinds in `history.Categories`. The item name counts before the description."""
    item = item.strip()
    heading = named(item)
    kinds = [*heading, *named(description)]
    if "hours" in kinds:
        flat = NOT_HOURS.search(f"{item}\n{description}".casefold())
        # "Labor:Spark plugs" may count the plugs. "Labor" for a water pump is ordinary, and
        # "Labor" for towing or supplies is one price.
        mixed = not {"hours", "unknown"}.issuperset(heading) or {"fee", "service", "material"} & {
            *kinds
        }
        return "unknown" if flat or mixed or kinds[0] != "hours" else "hours"
    if kinds:
        return kinds[0]
    # A catalogue code or the heading "Parts", with a description that says no more.
    return "part" if re.fullmatch(r"(?=.*\d)\S+|parts?", item, re.I) else "unknown"
