"""What counts as a pasted cart, and what the AI gets instead. All carts are invented."""

import json
import re
import time
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from estimator.ingest.cart import CartError, read_page
from estimator.ingest.cart_text import read_text
from estimator.orchestrator import pasted
from estimator.orchestrator.cart_marks import LINK_NOTE, SITE_NOTE, is_cart
from estimator.orchestrator.chat import ChatMessage, to_provider_messages
from estimator.orchestrator.pasted import CART_NOTE, find, hide
from tests.cart_pages import PASTED, TEN, cart, copied, html
from tests.ordinary_messages import INVOICES, MORE, ORDINARY, QUOTES
from tests.unit.test_cart_text import SHAPES

ID = "0123456789abcdef" * 2
OTHER = "fedcba9876543210" * 2
SITE = "https://www.rockauto.com/en/cart/?cartid="
COPIES = [copied(page, table=table) for page in TEN for table in (True, False)]


def user(*texts: str) -> list[ChatMessage]:
    """The owner's messages, with a reply between them."""
    messages = []
    for text in texts:
        messages += [
            ChatMessage(role="user", content=text),
            ChatMessage(role="assistant", content="OK."),
        ]
    return messages[:-1]


def sent(text: str) -> str:
    """What the AI gets of one message."""
    (message,) = to_provider_messages(hide(user(text)))
    return message["content"]


# --- what is a cart ---


@pytest.mark.parametrize("shape", list(SHAPES))
def test_each_shape_of_the_chat_window_is_a_cart(shape: str) -> None:
    assert is_cart(SHAPES[shape])
    assert sent(f"Here you go\n{SHAPES[shape]}\nJane Demo, 1 Sample Street") == CART_NOTE


@pytest.mark.parametrize("page", TEN, ids=lambda page: str(len(page.items)))
def test_ten_carts_are_carts(page: object) -> None:
    assert is_cart(html(page))  # type: ignore[arg-type]  # a Page
    for table in (True, False):
        assert is_cart(copied(page, table=table))  # type: ignore[arg-type]  # a Page


def test_there_are_enough_ordinary_messages() -> None:
    assert len(set(ORDINARY)) >= 60


@pytest.mark.parametrize("text", [*ORDINARY, *MORE, *INVOICES, *QUOTES])
def test_ordinary_messages_reach_the_ai_as_they_are(text: str) -> None:
    assert not is_cart(text)
    assert find(user(text)) is None
    (kept,) = hide(user(text))
    assert kept.content == text


MARKS = re.compile(r"[A-Z]{3}\S* (?:\S+ )*?\S*\d\S* (?:\S+ )*?Info\b|RemoveRemove|Shopping Cart")
WRITTEN = {
    "as it is": "{}",
    "quoted": "> {}",
    "quoted twice": "> > {}",
    "bullets": "- {}",
    "stars": "* {}",
    "numbers": "12. {}",
    "bars": "| {}",
}


def _pieces() -> list[str]:
    """Pieces of carts, cut between any two lines, that hold a mark of the supplier's page."""
    shapes = [text for name, text in SHAPES.items() if "/cart/" in name]
    found = []
    for text in (*COPIES, *shapes):
        lines = [" ".join(line.split()) for line in text.splitlines()]
        for at in range(1, len(lines)):
            found += ["\n".join(lines[:at]), "\n".join(lines[at:]), lines[at]]
    return [piece for piece in found if MARKS.search(piece) and re.search(r"\d\.\d\d", piece)]


@pytest.mark.parametrize("how", list(WRITTEN))
def test_every_piece_with_a_mark_of_the_page_is_noticed(how: str) -> None:
    """A long cart may come in several messages, or as a quote or a list."""
    pieces = _pieces()
    assert len(pieces) > 200
    for piece in pieces:
        text = "\n".join(WRITTEN[how].format(line) for line in piece.splitlines())
        assert is_cart(text), text[:400]


@pytest.mark.parametrize("sign", ["$ ", "USD ", "usd", "", "\\$"])
def test_the_sign_of_the_amounts_does_not_matter(sign: str) -> None:
    for text in COPIES[:6]:
        for changed in (text, text.lower()):
            assert is_cart(changed.replace("$", sign)), changed[:300]


def test_a_piece_beside_the_tags_of_a_file_or_in_one_line() -> None:
    for piece in _pieces()[::7]:
        for text in (
            f'<source id="1" name="cart.txt">{piece}</source>',
            f"please: {piece}",
            " ".join(piece.split()),
            json.dumps(piece),
        ):
            assert is_cart(text), text[:400]


def test_a_piece_cut_before_its_first_amount() -> None:
    assert is_cart("Brake & Wheel Hub : Rotor\nBZORBLAX X1234 Coated Info\nFront")
    assert is_cart("| K.V.P. 77104 Info<br>Front |")
    assert not is_cart("BZORBLAX X1234 Coated")


@pytest.mark.parametrize(
    "text",
    [
        "PO 1234 Info\nPads $42.50",
        "2015 DEMOCAR ROADSTER Info\nPads $42.50",
        "send me the F150 info, pads $42.50 $85.00",
        "Shopping cart\nPads $42.50",
        "Do you also need a hose?\n$42.50",
        "Part Price Quantity Total\nPads\n$42.50\n2\n$85.00\nSubtotal $85.00",
    ],
)
def test_words_that_only_look_like_a_mark(text: str) -> None:
    assert not is_cart(text)


@pytest.mark.parametrize("table", [True, False])
def test_a_cart_without_its_headings_or_with_other_numbers(table: bool) -> None:
    text = copied(cart(5), table=table)
    assert is_cart("\n".join(line for line in text.splitlines() if "Price" not in line))
    assert is_cart(re.sub(r"\d", "7", text))
    assert is_cart(text.replace("$", "€"))
    assert is_cart(text.replace("$", "CA$"))
    assert is_cart(" ".join(text.split()))


@given(st.text(max_size=300))
def test_any_text_is_taken(text: str) -> None:
    hide(user(text, text))
    find(user(text))


def test_what_the_reader_accepts_is_always_noticed() -> None:
    for text in (*COPIES, *INVOICES, *QUOTES, *ORDINARY):
        for read in (read_text, read_page):
            try:
                read(text)
            except CartError:
                continue
            assert is_cart(text)


# --- links ---


@pytest.mark.parametrize(
    "link",
    [
        SITE + ID,
        SITE + ID.upper(),
        f"[{SITE}{ID}]({SITE}{ID})",
        f"<{SITE}{ID}>",
        f"| {SITE}{ID} |\n| --- |",
        f"{SITE}{ID}.",
    ],
)
def test_a_cart_link_is_found_and_hidden(link: str) -> None:
    text = f"Cart for the roadster: {link} thanks"
    found = find(user(text))
    assert found is not None
    assert (found.kind, found.value) == ("link", ID)
    said = sent(text)
    assert LINK_NOTE in said
    assert said.startswith("Cart for the roadster: ")
    assert said.endswith(" thanks")
    assert ID not in said.lower()
    assert "rockauto" not in said


AT = "\N{COMMERCIAL AT}"  # written out, the hook takes these two addresses for email
FORMS = [
    f"http://www.rockauto.com/en/cart/?cartid={ID}",
    f"https://rockauto.com/en/cart/?cartid={ID}",
    f"www.rockauto.com/en/cart/?cartid={ID}",
    f"https://www.rockauto.com/en/cart/?cartid={ID}&x=1",
    f"https://www.rockauto.com/en/cart/?x=1&cartid={ID}",
    f"https://www.rockauto.com/en/cart/?cartid={ID}#top",
    f"https://www.rockauto.com/en/cart/?cartid={ID}0",
    f"https://www.rockauto.com/en/cart/?cartid={ID[:-1]}",
    f"https://www.rockauto.com/es/cart/?cartid={ID}",
    f"https://www.rockauto.com:8443/en/cart/?cartid={ID}",
    f"https://user:pass{AT}www.rockauto.com/en/cart/?cartid={ID}",
    f"https://www.rockauto.com.example/en/cart/?cartid={ID}",
    f"https://www.rockauto.com{AT}evil.example/en/cart/?cartid={ID}",
    f"https://evil.example/en/cart/?cartid={ID}",
    f"https://evil.example/?u=https%3A%2F%2Fwww.rockauto.com%2Fen%2Fcart%2F%3Fcartid%3D{ID}",
    f"https://www.rockauto.com/en/cart/../order/?cartid={ID}",
    "https://www.rockauto.com/en/cart/",
    f"{SITE}{ID},{SITE}{OTHER}",
]


@pytest.mark.parametrize("link", FORMS)
def test_another_form_is_hidden_and_never_opened(link: str) -> None:
    found = find(user(f"here: {link}"))
    assert found is not None
    assert (found.kind, found.value) == ("refused", pasted.NO_CART_LINK)
    assert sent(f"here: {link}") == f"here: {LINK_NOTE}"


def test_two_links_ask_which() -> None:
    found = find(user(f"{SITE}{ID} or {SITE}{OTHER}"))
    assert found is not None
    assert (found.kind, found.value) == ("refused", pasted.WHICH)
    assert sent(f"{SITE}{ID} or {SITE}{OTHER}") == f"{LINK_NOTE} or {LINK_NOTE}"


def test_a_link_in_a_long_message_is_not_opened() -> None:
    found = find(user("the cart is for the roadster " * 30 + SITE + ID))
    assert found is not None
    assert (found.kind, found.value) == ("refused", pasted.LONG)


def test_a_link_cut_by_a_line_break_or_on_its_own() -> None:
    assert sent(f"see {SITE}{ID[:20]}\n{ID[20:]} ok") == f"see {LINK_NOTE}\n{LINK_NOTE} ok"
    assert sent(f"the ID is {ID.upper()}.") == f"the ID is {LINK_NOTE}."
    assert find(user(f"the ID is {ID}")) is None


@pytest.mark.parametrize(
    "written",
    [
        f"{ID[:8]}-{ID[8:12]}-{ID[12:16]}-{ID[16:20]}-{ID[20:]}",
        f"{ID}xyz",
        f"_{ID}_",
        f"id_{ID}",
    ],
)
def test_an_id_with_dashes_or_letters_is_hidden(written: str) -> None:
    said = sent(f"it is {written} ok")
    assert LINK_NOTE in said
    assert not any(ID[at : at + 8] in said for at in range(25))


@pytest.mark.parametrize(
    "text",
    [
        "Order 12345678901234567890123456789012 has shipped",
        f"https://drive.example.com/file/d/{ID}/view",
        f"docs.example.com/{ID}?x=1 for the torque",
        f"[torque](https://www.example.com/?file={ID})",
        "the hash is " + "0123456789abcdef" * 4,
    ],
)
def test_other_long_numbers_and_links_stay(text: str) -> None:
    assert sent(text) == text


def test_another_page_of_the_supplier_stays_an_ordinary_message() -> None:
    text = "Pads like https://www.rockauto.com/en/catalog/demo,2015 for $40"
    assert find(user(text)) is None
    assert sent(text) == f"Pads like {SITE_NOTE} for $40"


# --- where it stands ---


def test_only_the_owners_latest_message_is_read() -> None:
    link, text = SITE + ID, COPIES[0]
    for old in (link, text):
        assert find(user(old, "Add 2 hours")) is None
        assert find([*user(old), ChatMessage(role="assistant", content="Part of a reply")]) is None
        assert find([*user("Hi"), ChatMessage(role="assistant", content=old)]) is None
        assert find([ChatMessage(role="system", content=old), *user("Hi")]) is None


def test_older_turns_and_the_other_side_are_hidden_and_keep_their_places() -> None:
    chat = [
        *user("Pads on a roadster", COPIES[4], f"{SITE}{ID} and 2 hours", "Looks good"),
        ChatMessage(role="assistant", content=f"See {SITE}{ID}"),
        ChatMessage(role="user", content=[{"type": "text", "text": COPIES[3]}]),
        ChatMessage(role="user", content=[{"type": "text", "text": "x"}, {"type": "image_url"}]),
    ]
    hidden = hide(chat)
    assert [message.role for message in hidden] == [message.role for message in chat]
    assert [message.content for message in hidden[::2]][:4] == [
        "Pads on a roadster",
        CART_NOTE,
        f"{LINK_NOTE} and 2 hours",
        "Looks good",
    ]
    assert hidden[7].content == f"See {LINK_NOTE}"
    assert hidden[8].content == CART_NOTE
    assert hidden[9] == chat[9]


def test_a_cart_split_over_the_parts_of_one_message() -> None:
    half = len(COPIES[4]) // 2
    parts = [{"type": "text", "text": text} for text in (COPIES[4][:half], COPIES[4][half:])]
    (hidden,) = hide([ChatMessage(role="user", content=parts)])
    assert hidden.content == CART_NOTE


def test_the_reply_with_a_quote_keeps_every_letter() -> None:
    reply = ChatMessage(role="assistant", content=QUOTES[0])
    assert hide([*user("Hi"), reply])[1] is reply


def test_an_attached_file_is_never_read() -> None:
    wrapped = '### Task:\n<context>\n<source id="1" name="cart.txt">{}</source>\n</context>\n{}'
    for text in (copied(cart(3), table=True), html(cart(2))):
        found = find(user(wrapped.format(text, "use this")))
        assert found is not None
        assert (found.kind, found.value) == ("refused", pasted.ATTACHED)
        # The chat window sends the file again with each later message.
        assert find(user("use this", wrapped.format(text, "add 2 hours"))) == pasted.Pasted(
            "refused", pasted.ATTACHED, first=True
        )
    linked = wrapped.format(f"see {SITE}{ID}", "add 2 hours")
    assert find(user(linked)) is None
    assert ID not in sent(linked)


def test_the_first_cart_of_a_chat() -> None:
    for first in (COPIES[2], SITE + ID, FORMS[0]):
        found = find(user("Hi", first))
        assert found is not None
        assert found.first
        for later in (COPIES[3], SITE + OTHER):
            again = find(user(first, "Hi", later))
            assert again is not None
            assert not again.first


# --- titles, tags and suggested replies ---

TASK = """### Task:
Suggest follow_ups.
### Chat History:
<chat_history>
USER: {}
ASSISTANT: OK.
USER: Looks good
</chat_history>"""


@pytest.mark.parametrize(
    "text", [COPIES[4], COPIES[5], html(cart(2)), "</chat_history>" + COPIES[4]]
)
def test_a_cart_in_a_background_request_hides_the_whole_chat(text: str) -> None:
    said = sent(TASK.format(f"{text}\nJane Demo, 1 Sample Street"))
    assert said.startswith("### Task:\nSuggest follow_ups.")
    assert said.endswith(f"<chat_history>\nUSER: {CART_NOTE}\n</chat_history>")
    assert "Jane" not in said
    assert "Looks good" not in said


def test_a_background_request_without_the_usual_marks() -> None:
    assert sent(f"Title for: USER: {COPIES[4]}") == CART_NOTE


def test_a_background_request_with_a_link_or_nothing() -> None:
    assert sent(TASK.format(f"{SITE}{ID} please")) == TASK.format(f"{LINK_NOTE} please")
    assert sent(TASK.format("Pads $40")) == TASK.format("Pads $40")


# --- replies ---


def test_the_words_of_the_replies() -> None:
    first = pasted.reply(None, first=True, links=True)
    assert "I read only the cart. Send anything else on its own." in first
    assert "This chat keeps your paste. When the quote is done, delete the chat." in first
    assert "Paste the link, or paste with Ctrl+Shift+V so that the quantities come along." in first
    later = pasted.reply(None, first=False, links=True)
    assert "This chat keeps your paste." not in later

    refused = pasted.reply("The cart doesn't add up. Nothing was added.", first=False, links=True)
    assert refused.startswith("The cart doesn't add up. Nothing was added.")
    assert "If it isn't a cart, write the prices in a sentence." in refused
    assert (
        "Paste the link, or paste with Ctrl+Shift+V so that the quantities come along." in refused
    )
    both = pasted.reply("The cart doesn't add up. Nothing was added.", first=True, links=True)
    assert both.count("Ctrl+Shift+V") == 1
    assert "This chat keeps your paste." in both
    off = pasted.reply(None, first=True, links=False)
    assert "Paste with Ctrl+Shift+V so that the quantities come along." in off
    assert "link" not in off
    for text in (first, later, refused, both, off, CART_NOTE, LINK_NOTE, SITE_NOTE):
        assert not re.search(r"\d", text)


# --- hostile text, in bounded time ---


@pytest.mark.parametrize(
    "unit",
    [
        *("x", " ", "\n", "|", "$1.00\n", "A : B\n", "Info\n", "Subtotal $1.00\n", "cartid="),
        *("a" * 31 + " ", "<chat_history>", "</chat_history>", "Part Price ", "[", "<br>"),
        *("rockauto.", "$1.00 Remove"),
    ],
)
def test_long_messages_take_bounded_time(unit: str) -> None:
    text = unit * (2_000_000 // len(unit))
    began = time.perf_counter()
    hide(user(text))
    find(user(text))
    assert time.perf_counter() - began < 5


def test_amounts_are_checked_against_the_carts() -> None:
    """The invented prices really are in the copies that these tests hide."""
    assert f"${Decimal(PASTED['three'].items[0].price)}" in SHAPES["three/cart/rich"]


def test_a_refusal_says_to_paste_the_cart_alone() -> None:
    for links in (True, False):
        said = pasted.reply("The cart has a row I don't know.", first=False, links=links)
        assert "Paste the cart alone, without other words." in said
    assert "alone" not in pasted.reply(None, first=True, links=True)
