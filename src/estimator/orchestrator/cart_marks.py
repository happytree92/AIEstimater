"""The marks of a supplier's cart and of its links in a text (ADR-0049). No I/O.

A cart is recognised by its marks and not by reading it, so that a cut, quoted or repeated copy
counts too. Only marks that the supplier's own page puts there count. Prices, a subtotal, a group of
parts or a table with the same headings are no mark, because owners write and send those as well. So
a piece without a mark isn't a cart here.
"""

import re
from collections.abc import Sequence

# They stand in the owner's message, so they hold no digit that could pass for a price.
LINK_NOTE = "[parts cart link]"
SITE_NOTE = "[link to the parts supplier]"

# --- marks of a cart ---

_AMOUNT = re.compile(r"(?<![\d.,])\d[\d,]*\.\d\d(?!\d)", re.ASCII)
PAGE = re.compile(
    r"checkoutform_maincart|cart-bottom-totals|raquantity\[|listingcontainer\["
    r"|listing-final-|ra-formatted-amount|mdl_cartlinenumber|listingtd\["
    r"|newpaycurrency_maincart|pay_later_note|class=.totals "
)
_SOURCE = re.compile(r"</?source\b[^<>]{0,1000}>")
_WRITTEN_BREAK = re.compile(r"<br>|\\[nrt]")
# Quote marks, bullets, numbers and heading signs that somebody put before a line.
_BEFORE = re.compile(r"(?:[>*+\-\u2022\u00b7#`|\"]+\s*|\d{1,3}[.)]\s+)+")
_REMOVED = re.compile(r"\S*\d\.\d\d (?:Remove){1,4}")
_ADVERT = re.compile(r"\bdo you also need (?:an?|some) [^?\n]{1,200} \?", re.IGNORECASE)
_TITLE = re.compile(r"\bshopping cart part\b[ -]+price\b", re.IGNORECASE)
_LETTERS = re.compile(r"[^\W\d_]")
_NO_BRAND = frozenset({"VIN", "ID", "RO", "PO", "SKU", "OEM", "NO", "INVOICE", "ORDER"})
_NEAR = 14  # words from the brand to "Info"


def is_cart(text: str) -> bool:
    """Whether the text holds a supplier's cart, or a piece of one with a mark of the page."""
    if PAGE.search(text):
        return True
    text = _SOURCE.sub("\n", text).replace("\\\n", "\n")
    lines = []
    for line in _WRITTEN_BREAK.sub("\n", text).replace("\\", "").splitlines():
        words = " ".join(line.split())
        start = _BEFORE.match(words)
        lines.append(words[start.end() :] if start else words)
    flat = " ".join(" ".join(lines).replace("|", " ").split())
    if "removeremove" in flat.casefold() or _TITLE.search(flat) or _names_a_part(flat):
        return True
    if any(map(_REMOVED.fullmatch, lines)):
        return True
    if not _AMOUNT.search(flat):
        return False
    titled = any(line.strip("|*` ") == "Shopping Cart" for line in lines)
    return titled or bool(_ADVERT.search(flat)) or _has_a_row(text)


def _names_a_part(flat: str) -> bool:
    """Whether "Info", the page's button, follows a brand in capitals and a part number."""
    words = flat.split()
    for at, word in enumerate(words):
        if word.strip("*") != "Info":
            continue
        before = words[max(0, at - _NEAR) : at]
        if any(map(_is_a_brand, before[: _last_number(before)])):
            return True
    return False


def _last_number(words: Sequence[str]) -> int:
    numbers = (at for at, word in enumerate(words) if any(map(str.isdigit, word[:100])))
    return max(numbers, default=0)


def _is_a_brand(word: str) -> bool:
    letters = len(_LETTERS.findall(word[:100]))
    return letters > 1 and word == word.upper() and word.strip(".,:*") not in _NO_BRAND


def _has_a_row(text: str) -> bool:
    """Whether a table's row names a part before "Info", in any case, and holds an amount."""
    for line in text.splitlines():
        if "|" not in line or not _AMOUNT.search(line):
            continue
        for piece in re.split(r"<br>|\|", line):
            words = piece.split()
            if len(words) > 2 and words[-1].casefold() == "info" and _last_number(words):
                return True
    return False


# --- links ---

BETWEEN = re.compile(r"""([\s()\[\]<>|"'`*]+)""")
CART_LINK = re.compile(r"https://www\.rockauto\.com/en/cart/\?cartid=([0-9a-fA-F]{32})", re.ASCII)
# On its own, with dashes, or with letters attached. A number of 32 digits is something else.
_CART_ID = re.compile(
    r"(?<![0-9a-f])(?=[0-9-]{0,35}[a-f])"
    r"(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![0-9a-f])",
    re.IGNORECASE,
)
_OTHER_LINK = re.compile(r"[a-z]{2,10}://|[\w-]{1,60}(?:\.[\w-]{1,60}){1,6}[/?]", re.IGNORECASE)
_REST_OF_ID = re.compile(r"[0-9a-fA-F]{6,32}[.,]?")
ENDING = ".,;:!?"


def is_cart_link(word: str) -> bool:
    word = word[:20_000].casefold()
    return "cartid=" in word or "cartid%3d" in word or ("rockauto." in word and "/cart" in word)


def _is_site_link(word: str) -> bool:
    return bool(re.search(r"rockauto\.[a-z.]{2,8}[:/?#%]\S", word[:20_000].casefold()))


def without_links(text: str, *, site: bool = True) -> str:
    """The text with each address of the supplier replaced. The other words stay."""
    pieces = BETWEEN.split(text)
    after_link = False  # a link can be broken over two lines
    for at in range(0, len(pieces), 2):
        word = pieces[at]
        if not word:
            continue
        body = word.rstrip(ENDING)
        if is_cart_link(word):
            pieces[at] = LINK_NOTE + word[len(body) :]
            after_link = not CART_LINK.fullmatch(body)
            continue
        if after_link and _REST_OF_ID.fullmatch(word):
            pieces[at] = LINK_NOTE + word[len(body) :]
        elif site and _is_site_link(word):
            pieces[at] = SITE_NOTE + word[len(body) :]
        elif not _OTHER_LINK.match(word):
            pieces[at] = _CART_ID.sub(LINK_NOTE, word)
        after_link = False
    return "".join(pieces)


def is_pasted(text: str) -> bool:
    """Whether a text for the AI holds a cart or a link to one. For places without a cart reader."""
    return is_cart(text) or without_links(text, site=False) != text
