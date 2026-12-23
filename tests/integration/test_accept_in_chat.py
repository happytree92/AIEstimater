"""A yes counts only for the quote that the last reply showed (ADR-0044). Invented data only.

`test_suggested_quotes.py` covers what accepting does. Here the owner says yes to something
else, or to a quote that is not the one on record. A scripted model calls `accept` each time.
"""

import asyncio
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from estimator.db.models import Estimate
from estimator.orchestrator.llm import ProviderError, ProviderErrorKind
from estimator.tools.quote import Toolbox
from estimator.tools.render import SHOWN, START
from estimator.workspace.documents import Document, Preferences
from estimator.workspace.pdf import render
from tests.conftest import auth_headers
from tests.integration import test_suggested_quotes as suggested
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_suggested_quotes import accept, is_open, refused, tell

shop = suggested.shop
quote = suggested.quote


def refuses_yes(quote: Quote) -> str:
    """The model takes the owner's "Yes" for one to the quote. The reply that the app gives."""
    before = quote.saved()
    answer, reply = tell(quote, "Yes", accept("Yes"))
    assert "has not seen the quote" in answer["error"]
    assert quote.saved() == before
    assert "accept" in refused(quote).casefold()
    return reply


@pytest.mark.parametrize(
    "question",
    [
        "That is 11 hours. Should I note that the customer waits?",
        f"{SHOWN} Should I note that the customer waits?",  # the model repeats its own history
        f"Should I look for a flywheel too? {START}1 has none.",
    ],
)
def test_a_yes_to_another_question_accepts_nothing(quote: Quote, question: str) -> None:
    quote.shop.say("How long does it take?", question)
    reply = refuses_yes(quote)
    assert START in reply, "the quote is shown again"
    answer, _ = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer, "so now a yes is about the quote"
    assert not is_open(quote)


def test_a_yes_in_an_older_branch_of_the_chat_accepts_nothing(quote: Quote) -> None:
    """The owner went back to an earlier reply. The quote on record costs more by now."""
    earlier = list(quote.shop.history)
    tell(quote, "They pay by card", ("set_card_payment", {"by_card": True}))
    quote.shop.history = earlier
    assert "Card fee" in refuses_yes(quote)


def test_an_edit_that_the_table_does_not_show_counts_too(quote: Quote) -> None:
    """The chat has not drawn the quote since, whatever the workspace changed."""
    opened = quote.send("GET", quote.path)
    opened["document"]["notes"] = "Parts are not included"
    quote.send("PUT", quote.path, editable(opened))
    refuses_yes(quote)


def test_only_the_latest_message_can_say_yes(quote: Quote) -> None:
    """Two messages in a row reach the model as one."""
    quote.shop.history.append({"role": "user", "content": "Looks good"})
    answer, _ = tell(quote, "Wait, that is a lot of hours", accept("Looks good"))
    assert "did not write" in answer["error"]
    assert is_open(quote)


def test_a_reply_that_failed_changes_nothing_about_what_is_on_screen(quote: Quote) -> None:
    down = ProviderError(ProviderErrorKind.UNAVAILABLE, "down")
    quote.shop.script.steps = [down]
    asked = [*quote.shop.history, {"role": "user", "content": "Yes"}]
    body = {"model": "estimator", "messages": asked}
    headers = auth_headers() | {"X-OpenWebUI-Chat-Id": "chat-1"}
    failed = quote.shop.client.post("/v1/chat/completions", json=body, headers=headers)
    assert failed.status_code == 502
    quote.shop.history = [*asked, {"role": "assistant", "content": ""}]
    answer, _ = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer
    assert not is_open(quote)


def test_one_message_can_accept_lines_one_by_one(quote: Quote) -> None:
    words = "Hours are fine, bearing too"
    calls = [accept("Hours are fine", "L3"), accept("bearing too", "L2")]
    answer, _ = tell(quote, words, *calls)
    assert "error" not in answer
    lines = quote.saved()["document"]["lines"]
    assert not any("suggested" in line for line in lines)
    assert is_open(quote), "the whole quote needs its own yes"


def test_a_yes_never_counts_for_a_reply_that_came_after_it(quote: Quote) -> None:
    """ "Continue response" sends the newest quote behind words that were about an older one."""
    newest = dict(quote.shop.history[-1])
    asked = [*quote.shop.history, {"role": "user", "content": "Looks good"}, newest]
    quote.shop.script.steps = [[accept("Looks good")], "Accepted."]
    headers = auth_headers() | {"X-OpenWebUI-Chat-Id": "chat-1"}
    body = {"model": "estimator", "messages": asked}
    sent = quote.shop.client.post("/v1/chat/completions", json=body, headers=headers)
    assert sent.status_code == 200
    assert is_open(quote)


def test_a_yes_does_not_cover_what_another_reply_changes_meanwhile(quote: Quote) -> None:
    """Two replies at once in one chat. The first accepts a line, and then the whole quote."""
    with quote.database() as db:
        chat = db.scalar(select(Estimate.chat_ref).where(Estimate.id == quote.number))
    shown = quote.shop.history[-1]["content"]

    async def play() -> tuple[str, bool]:
        engine = create_async_engine(quote.shop.database)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        first, second = (
            Toolbox(sessions, chat, [said], (shown, said))
            for said in ("The hours are fine", "make it 5 kits")
        )
        await first.run("accept", {"lines": ["L3"], "words": "The hours are fine"})
        more = {"line": "L1", "action": "set_quantity", "quantity": "5"}
        assert (await second.run("change_line", more))[1] is False
        await second.quote_block()
        first._answer = "Looks good"
        try:
            return await first.run("accept", {"lines": [], "words": "Looks good"})
        finally:
            await engine.dispose()

    answer, failed = asyncio.run(play())
    assert failed, answer
    assert "has not seen" in answer
    assert is_open(quote)


def test_the_chat_window_may_change_the_spacing(quote: Quote) -> None:
    last = quote.shop.history[-1]
    last["content"] = last["content"].replace("  \n", "\n").replace("| ", "|")
    answer, _ = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer


def test_showing_a_quote_does_not_count_as_a_change(quote: Quote) -> None:
    def modified() -> object:
        return quote.send("GET", quote.path)["modified"]

    before = modified()
    quote.show()
    assert modified() == before, "the list of quotes is sorted by this"


def test_the_local_assistant_says_which_lines_are_only_suggested(quote: Quote) -> None:
    """It asks for a check, not for a price or hours that are there."""
    question = {"generation": quote.saved()["generation"], "message": "Replace clutch"}
    checks = quote.send("POST", quote.path + "/conversation", question)["checks"]
    lines = [check for check in checks if check.startswith("Line ")]
    assert [check.partition(" — ")[2] for check in lines] == ["check the suggested value"] * 2


def test_the_pdf_itself_refuses_a_quote_that_nobody_accepted(quote: Quote) -> None:
    """Even code that forgets the gate can't draw one."""
    doc = Document.model_validate(quote.saved()["document"])
    for waiting in (doc, doc.model_copy(update={"needs_acceptance": False})):
        pricing = waiting.calculate()
        assert pricing is not None
        assert pricing.totals is not None
        with pytest.raises(ValueError, match="Incomplete estimate"):
            render(1, 1, date(2026, 1, 2), waiting, pricing, Preferences())
