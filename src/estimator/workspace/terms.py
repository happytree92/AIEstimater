"""Small, local vocabulary for the names of parts and work, never for SKU or price matching.

A short name is here only if it means one thing in a shop. "Cooler" can be three parts.
"""

import re

# Collapse whole phrases first. Matching a single word such as "air" or "valve"
# on its own would link unrelated jobs. The display label also explains the match.
PHRASES = {
    "gearbox": ("gear box", "gearbox", "transmission", "tranny", "trans"),
    "camshaft": ("cam shaft", "camshaft", "cam"),
    "alternator": ("alternator", "alt"),
    "radiator": ("radiator", "rad"),
    "differential": ("differential", "diff"),
    "suspension": ("suspension", "susp"),
    "catalytic": ("catalytic converter", "cat converter", "catalytic", "cat"),
    "thermostat": ("thermostat", "t stat", "tstat", "stat"),
    "header": ("header", "long tube header", "long tube"),
    "carburetor": ("carburetor", "carb"),
    "turbo": ("turbocharger", "turbo"),
    "coilover": ("coil over", "coilover"),
    "driveshaft": ("drive shaft", "driveshaft"),
    "wastegate": ("waste gate", "wastegate"),
    "bov": ("blow off valve", "blowoff valve", "bov"),
    "lsd": ("limited slip differential", "limited slip diff", "lsd"),
    "maf": ("mass air flow sensor", "mass airflow sensor", "mass air flow", "mass airflow", "maf"),
    "fmic": ("front mount intercooler", "front mounted intercooler", "fmic"),
    "tps": ("throttle position sensor", "tps"),
    "cai": ("cold air intake", "cai"),
}
ALIASES = {
    variant: key
    for key, phrases in PHRASES.items()
    for phrase in phrases
    for variant in (phrase, phrase + ("es" if phrase.endswith("box") else "s"))
}
_PATTERN = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(
        re.escape(term).replace(r"\ ", r"[\s-]+") for term in sorted(ALIASES, key=len, reverse=True)
    )
    + r")(?![\w-])"
)


def vocabulary(text: str) -> str:
    """Map a search-only copy to comparable terms without editing the quoted wording."""
    return _PATTERN.sub(lambda match: ALIASES[re.sub(r"[\s-]+", " ", match[0])], text.casefold())
