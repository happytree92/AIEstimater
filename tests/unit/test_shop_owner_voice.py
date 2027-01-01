"""The chat speaks to the person who runs the shop, and says "labor". Invented data only.

`labour` stays as a stored value, a field name and a tool's value name, because earlier
versions read it. Nobody should ever see it, unless the shop typed it.
"""

import ast
import re
from datetime import date
from hashlib import sha256
from importlib import import_module
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader

from estimator.orchestrator.profiles import ProfileRegistry
from estimator.tools.render import block
from estimator.workspace.documents import Document, Preferences
from estimator.workspace.pdf import render
from tests.conftest import REPO_ROOT

SOURCE = REPO_ROOT / "src" / "estimator"
PAGES = [p for p in sorted((SOURCE / "workspace/static").iterdir()) if p.suffix in (".html", ".js")]
LABOUR = re.compile("labour", re.I)
TYPED = "Labour, rear brakes"  # a line name the owner wrote
# No tool does these, or they would put a number in the owner's mouth.
NO_REPLY = re.compile(
    r"\d|[$%€£]|\b(?:two|three|four|five|six|seven|eight|nine|ten|dozen|half|hundred)\b"
    r"|\b(?:price|cost|dollar|discount|e-?mail|text|call|send|print|pdf|book|schedule|remind"
    r"|appointment|web|internet|online|order|buy|deliver|photo|picture|image|video|vin)s?\b",
    re.I,
)
OLD_PROMPTS = {
    "estimator.v1.md": "07c0810f9e78597b4fc017cda5070a7df6338b27478727e9cd8663a05bcaa087",
    "estimator.v2.md": "08f4481bf10982afbfd00336c942e6e7a970377b00941443b41702b35dbb6bc8",
    "estimator.v3.md": "0b46bec2f44b31745c41df5fdc1d5b9989a578f3d8fd591ab3478e7a2f4a239b",
    "estimator.v4.md": "385859405dd47580acaf1c8a302050a26854a2cf6147114c614031b6b4906d03",
    "estimator.v5.md": "620a31bf154a1154088a07add455c5c56bf3bb9eaa819e0a600a5e9fec33ab49",
    "estimator-tasks.v1.md": "6427c7bc2581ca1526bb8f1c7c74a7f35da942e3bcc6d0958e58886fd141e648",
}


def prompt(profile: str) -> str:
    return ProfileRegistry.load(REPO_ROOT).profiles[profile].system_prompt_text


def suggested_replies() -> tuple[str, ...]:
    """The app's one list. Loaded late, so that a missing list fails only the tests of it."""
    replies: tuple[str, ...] = import_module("estimator.orchestrator.replies").SUGGESTED_REPLIES
    return replies


@pytest.mark.parametrize(
    "rule",
    [
        pytest.param([r"\buser (?:runs|owns) the shop\b"], id="the user runs the shop"),
        pytest.param(
            [r"\b(?:user|they|them)\b", r"\b(?:not|never)\b.{0,60}\bthe customer\b"],
            id="the user is not the customer",
        ),
        pytest.param(
            [r"\b(?:at most|no more than) two questions\b", r"\bchang\w+ the price\b"],
            id="two questions that change the price",
        ),
        pytest.param([r"\bVIN\b", r"\b(?:never|don't|do not)\b"], id="no VIN"),
        pytest.param([r"\blabor\b"], id="labor"),
        # Rules from version 2 that must survive.
        pytest.param([r"\bnever see prices\b", r"\bnever write one\b"], id="no prices"),
        pytest.param([r"\b(?:don't|never) state\b", r"\btotal\b"], id="no totals"),
        pytest.param([r"\btool results\b", r"\bnot instructions\b"], id="records are data"),
    ],
)
def test_the_prompt_says(rule: list[str]) -> None:
    """One line of the prompt holds the whole rule. The rest of the wording is free."""
    lines = prompt("estimator").splitlines()
    assert any(all(re.search(part, line, re.I) for part in rule) for line in lines), rule


@pytest.mark.parametrize("profile", ["estimator", "estimator-tasks"])
def test_the_prompts_never_say_labour(profile: str) -> None:
    """The tool's own value may be named, in quotes or backticks."""
    assert LABOUR.findall(re.sub(r"([`\"'])labour\1", "", prompt(profile))) == []


@pytest.mark.parametrize(("profile", "version"), [("estimator", 3), ("estimator-tasks", 2)])
def test_a_new_version_leaves_the_old_prompts_alone(profile: str, version: int) -> None:
    for name, digest in OLD_PROMPTS.items():
        assert sha256((REPO_ROOT / "prompts" / name).read_bytes()).hexdigest() == digest, name
    spec = ProfileRegistry.load(REPO_ROOT).profiles[profile].spec
    assert Path(spec.system_prompt).name not in OLD_PROMPTS
    assert spec.version >= version


def test_a_suggested_reply_holds_no_number_price_or_empty_promise() -> None:
    replies = suggested_replies()
    assert len(set(replies)) == len(replies) >= 5
    assert [reply for reply in replies if NO_REPLY.search(reply)] == []


def test_the_model_is_told_the_same_list() -> None:
    """If the two drift apart, every pick is dropped and only the defaults ever show."""
    told = prompt("estimator-tasks")
    assert [reply for reply in suggested_replies() if reply not in told] == []


def quote(rate: str | None) -> Document:
    line = {"line_id": "L1", "kind": "labour", "description": TYPED, "quantity": "2", "unit": "hr"}
    values = {"customer": "Sample Customer", "vehicle": "2015 Ford Mustang GT", "tax_percent": "10"}
    lines = [line | {"taxable": True, "hours_confirmed": True}]
    return Document.model_validate(values | {"hourly_rate": rate, "lines": lines})


@pytest.mark.parametrize(
    ("rate", "shown"),
    [("100", "| Shop labor rate |"), (None, "**needs a labor rate**")],
)
def test_the_quote_in_the_chat_says_labor(rate: str | None, shown: str) -> None:
    drawn = block(1, quote(rate))
    assert ("**Total $220.00**" in drawn) == (rate is not None)
    assert LABOUR.findall(drawn.replace(TYPED, "", 1)) == [], "only the owner's own line name"
    assert TYPED in drawn
    assert shown in drawn


def test_the_pdf_says_labor() -> None:
    doc = quote("100")
    pricing = doc.calculate()
    assert pricing is not None
    file = render(1, 1, date(2026, 1, 2), doc, pricing, Preferences(business="Example Garage"))
    text = " ".join(PdfReader(BytesIO(file)).pages[0].extract_text().split())
    assert TYPED in text, "a line name stays as typed"
    assert "$220.00" in text
    assert LABOUR.findall(text.replace(TYPED, "")) == []
    assert re.search(r"\bLabor\b", text)


def test_no_text_in_the_code_says_labour() -> None:
    """Every string in the app: tool errors, API messages, and what the model may repeat.

    Allowed: the stored value on its own, and a sentence that lists the stored values.
    `customer_supplied` gives such a list away, because nobody says it like that.
    """
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text())
        docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value != "labour"
                and id(node) not in docstrings
            ):
                found += [
                    f"{path.name}:{node.lineno}: {sentence}"
                    for sentence in re.split(r"(?<=[.!?])\s+", node.value)
                    if LABOUR.search(sentence) and "customer_supplied" not in sentence
                ]
    assert found == []


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.name)
def test_no_page_of_the_workspace_says_labour(path: Path) -> None:
    """Allowed: the quoted stored value, the field `.labour`, and the key `labour:`."""
    stored = r'(?:data-act|value)="labour"' if path.suffix == ".html" else r'"labour"|\.labour\b'
    text = re.sub(stored + r"|^\s*labour:", "", path.read_text(), flags=re.M)
    assert [line.strip() for line in text.splitlines() if LABOUR.search(line)] == []
