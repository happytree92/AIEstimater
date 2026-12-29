"""Keep a pasted supplier cart away from the AI and out of `llm_calls` (ADR-0049). No I/O.

The route calls `hide` on every message before any request is built. `find` looks at the owner's
latest message only: what it returns goes to the cart reader, never to the AI.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from estimator.orchestrator.cart_marks import (
    BETWEEN,
    CART_LINK,
    ENDING,
    PAGE,
    is_cart,
    is_cart_link,
    without_links,
)
from estimator.orchestrator.chat import ChatMessage, text_of

# It stands in the owner's message, so it holds no digit that could pass for a price.
CART_NOTE = "[A parts cart was pasted here.]"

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
    return without_links(text)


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
            new = without_links(text, site=False)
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
    return [word.rstrip(ENDING) for word in BETWEEN.split(text)[::2] if is_cart_link(word)]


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
        return ("page" if PAGE.search(text) else "text"), text
    links = _links(text)
    if not links or from_file:
        return None
    ids = [CART_LINK.fullmatch(link) for link in links]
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
