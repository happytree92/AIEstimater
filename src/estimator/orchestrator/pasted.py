"""Keep a pasted supplier cart away from the AI and out of `llm_calls` (ADR-0049). No I/O.

The route calls `hide` on every message before any request is built. `find` looks at the owner's
latest message only: what it returns goes to the cart reader, never to the AI.

A cart is recognised by its signs and not by reading it, so that a cut, edited or repeated copy
counts too. The signs are the supplier's own layout. Prices, a subtotal or a table alone are no
sign, because owners send invoices and part lists as well.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from estimator.orchestrator.chat import ChatMessage, text_of

# They stand in the owner's message, so they hold no digit that could pass for a price.
CART_NOTE = "[A parts cart was pasted here.]"
LINK_NOTE = "[parts cart link]"
SITE_NOTE = "[link to the parts supplier]"

NOTHING = " Nothing was added."
ATTACHED = "Remove the attached file and paste the text." + NOTHING
WHICH = "Which cart? Send one link." + NOTHING
NO_CART_LINK = "That isn't a cart link I can open. Paste the page's text." + NOTHING
LONG = "Send the link on its own, in a short message." + NOTHING
LINKS_OFF = "I can't open links here. Paste the page's text." + NOTHING
READ = (
    "I read the cart, and it adds up. I can't put a cart on a quote yet, so nothing was added. "
    "I read only the cart. Send anything else on its own."
)
NOT_READ = (
    "I read nothing in this message. Paste the cart alone, without other words. "
    "If it isn't a cart, write the prices in a sentence."
)
KEEPS = (
    "This chat keeps your paste. When the quote is done, delete the chat. "
    "The quote stays under Estimates."
)
MOST_WITH_A_LINK = 500  # characters

# --- signs of a cart ---

_AMOUNT = r"(?:[A-Z]{0,3}[$€£¥])\d[\d,]*\.\d\d(?!\d)"
_AMOUNTS = re.compile(rf"{_AMOUNT}(?: {_AMOUNT}| \d{{1,4}}| Remove(?:Remove)*)*")
_ANY_AMOUNT = re.compile(_AMOUNT)
_REMOVED = re.compile(rf"{_AMOUNT} ?(?:Remove){{1,4}}")
_PAGE = re.compile(
    r"checkoutform_maincart|cart-bottom-totals|raquantity\[|listingcontainer\["
    r"|listing-final-|ra-formatted-amount|mdl_cartlinenumber|listingtd\["
    r"|newpaycurrency_maincart|pay_later_note|class=.totals "
)
_HEADINGS = re.compile(r"\bPart Price (?:Core )?Quantity Total\b")
_SUBTOTAL = re.compile(rf"Subtotal:? {_AMOUNT}")
# An invoice goes on after its subtotal. The cart ends there.
_AFTER_SUBTOTAL = re.compile(
    r"\W*(?:(?:sales|grand|shop) )?"
    r"(?:tax|total|labou?r|balance|amount|fees?|suppl|shipping|discount)",
    re.IGNORECASE,
)
# The supplier's groups of parts. A heading in the cart is "Group : Part".
_GROUPS = (
    "Accessories|Belt Drive|Body|Brake & Wheel Hub|Cooling System|Drivetrain|Electrical|Engine"
    "|Exhaust & Emission|Fuel & Air|Heat & Air Conditioning|Ignition|Interior|Steering|Suspension"
    "|Tool|Transmission|Wheel|Wiper & Washer"
)
_GROUP = re.compile(rf"\[?(?:{_GROUPS})(?:[ &-][^:$]{{0,60}})? : [A-Z][^$]{{0,200}}")
_NEAR = 40  # lines between a heading and its amount: the fit notes can be long


def _cells(line: str) -> list[str]:
    return [cell for cell in map(str.strip, line.split("|")) if cell]


def is_cart(text: str) -> bool:
    """Whether the text holds a supplier's cart, or a piece of one with an amount."""
    if _PAGE.search(text):
        return True
    flat = " ".join(text.replace("<br>", " ").replace("|", " ").split())
    if not _ANY_AMOUNT.search(flat):
        return False
    if _HEADINGS.search(flat) or "RemoveRemove" in flat:
        return True
    started = -_NEAR  # the line of the last heading or part
    subtotal = False
    for at, raw in enumerate(text.splitlines()):
        line = " ".join(raw.split())
        if not line:
            continue
        cells = _cells(line) if line.startswith("|") else [line]
        if not cells:
            continue
        whole = " ".join(cells) if len(cells) < 9 and len(line) < 4000 else ""
        if whole == "Shopping Cart" or _REMOVED.fullmatch(whole):
            return True
        if subtotal and _AFTER_SUBTOTAL.match(whole):
            subtotal = False
        elif _SUBTOTAL.fullmatch(whole):
            subtotal = True
        # In a table the names and the amounts are cells of one row.
        ends = cells[0].split("<br>") if len(cells[0]) < 4000 else []
        info = any(end.strip().endswith(" Info") for end in ends)
        if info and len(cells) > 1 and _ANY_AMOUNT.search(whole):
            return True
        if len(cells) == 1 and (info or _GROUP.fullmatch(cells[0][:400])):
            started = at
        elif at - started <= _NEAR and _AMOUNTS.search(whole) and _ends_with_amounts(whole):
            return True
    return subtotal


def _ends_with_amounts(line: str) -> bool:
    """Whether a line is only amounts, or ends with the two that follow a part."""
    found = list(_AMOUNTS.finditer(line[:4000]))
    last = found[-1]
    return last.end() == len(line) and (last.start() == 0 or len(_ANY_AMOUNT.findall(last[0])) > 1)


# --- links ---

_BETWEEN = re.compile(r"""([\s()\[\]<>|"'`*]+)""")
_CART_LINK = re.compile(r"https://www\.rockauto\.com/en/cart/\?cartid=([0-9a-fA-F]{32})", re.ASCII)
_CART_ID = re.compile(r"(?<![0-9a-zA-Z])[0-9a-fA-F]{32}(?![0-9a-zA-Z])")
_REST_OF_ID = re.compile(r"[0-9a-fA-F]{6,32}[.,]?")
_ENDING = ".,;:!?"


def _is_cart_link(word: str) -> bool:
    word = word[:20_000].casefold()
    return "cartid=" in word or "cartid%3d" in word or ("rockauto." in word and "/cart" in word)


def _is_site_link(word: str) -> bool:
    return bool(re.search(r"rockauto\.[a-z.]{2,8}[:/?#%]\S", word[:20_000].casefold()))


def _without_links(text: str, *, site: bool = True) -> str:
    """The text with each address of the supplier replaced. The other words stay."""
    pieces = _BETWEEN.split(text)
    after_link = False  # a link can be broken over two lines
    for at in range(0, len(pieces), 2):
        word = pieces[at]
        if not word:
            continue
        body = word.rstrip(_ENDING)
        if _is_cart_link(word):
            pieces[at] = LINK_NOTE + word[len(body) :]
            after_link = not _CART_LINK.fullmatch(body)
            continue
        if after_link and _REST_OF_ID.fullmatch(word):
            pieces[at] = LINK_NOTE + word[len(body) :]
        elif site and _is_site_link(word):
            pieces[at] = SITE_NOTE + word[len(body) :]
        after_link = False
    return _CART_ID.sub(LINK_NOTE, "".join(pieces))


# --- what the AI gets ---

_OPEN, _CLOSE = "<chat_history>", "</chat_history>"


def _hidden(text: str) -> str:
    """One message of the owner, or one of the chat window's background requests."""
    if is_cart(text):
        begin, end = text.find(_OPEN), text.rfind(_CLOSE)
        if not 0 <= begin < end:
            return CART_NOTE
        # A request for a title, tags or replies. Which words belong to which turn can't be told.
        text = f"{text[:begin]}{_OPEN}\nUSER: {CART_NOTE}\n{text[end:]}"
        if is_cart(text):
            return CART_NOTE
    return _without_links(text)


def hide(messages: Sequence[ChatMessage]) -> list[ChatMessage]:
    """The chat without carts and cart links, in every turn. No message goes, so places stay."""
    hidden = []
    for message in messages:
        text = text_of(message.content)
        new = text
        if message.role == "user":
            new = _hidden(text)
        elif message.role == "assistant":
            # The quote in it is compared letter by letter with what the owner says yes to.
            new = _without_links(text, site=False)
        same = new == text
        hidden.append(message if same else message.model_copy(update={"content": new}))
    return hidden


# --- what the owner gets ---


@dataclass(frozen=True)
class Pasted:
    """A cart in the owner's latest message: its text, the page's HTML, or the ID in a link."""

    kind: Literal["text", "page", "link", "refused"]
    value: str  # for "refused" the message
    first: bool = True  # the first cart in this chat


def _links(text: str) -> list[str]:
    return [word.rstrip(_ENDING) for word in _BETWEEN.split(text)[::2] if _is_cart_link(word)]


def find(messages: Sequence[ChatMessage]) -> Pasted | None:
    """The cart to read now, if the owner's message is the last one and holds one."""
    turns = [(message.role, text_of(message.content)) for message in messages]
    turns = [turn for turn in turns if turn[1] and turn[0] in ("user", "assistant")]
    if not turns or turns[-1][0] != "user":
        return None
    text = turns[-1][1]
    found = _in(text)
    if found is None:
        return None
    # A file that the chat window sends again doesn't make the cart an older one.
    first = not any(role == "user" and (is_cart(old) or _links(old)) for role, old in turns[:-1])
    return Pasted(found[0], found[1], first)


def _in(text: str) -> tuple[Literal["text", "page", "link", "refused"], str] | None:
    # The chat window puts the text of an attached file, and of a search, into this element.
    from_file = "<source" in text
    if is_cart(text):
        if from_file:
            return "refused", ATTACHED
        return ("page" if _PAGE.search(text) else "text"), text
    links = _links(text)
    if not links or from_file:
        return None
    ids = [_CART_LINK.fullmatch(link) for link in links]
    known = {found[1].lower() for found in ids if found}
    if not all(ids):
        return "refused", NO_CART_LINK
    if len(known) > 1:
        return "refused", WHICH
    if len(text) > MOST_WITH_A_LINK:
        return "refused", LONG
    return "link", known.pop()


def reply(error: str | None, *, first: bool, links: bool) -> str:
    """The app's own answer to a pasted cart. `error` is None if the cart was read."""
    how = "Paste the link, or paste with" if links else "Paste with"
    advice = f"{how} Ctrl+Shift+V so that the quantities come along."
    said = [READ] if error is None else [error, NOT_READ]
    if error is not None or first:
        said.append(advice)
    if first:
        said.append(KEEPS)
    return "\n\n".join(said)
