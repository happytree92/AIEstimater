"""The tools the chat's model may call: what each one takes, and what the model is told of it.

None of them takes a price (ADR-0005). `quote.Toolbox` runs them.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from estimator.engine.preview import Kind, Record
from estimator.tools.private import unmarked
from estimator.tools.rate_words import Which
from estimator.workspace.documents import Short
from estimator.workspace.vehicle import Car

type Text = Annotated[str, Field(min_length=1, max_length=500)]
type Topic = Literal["parts", "fit", "forgotten"]  # of a web search
type LineId = Annotated[str, Field(min_length=1, max_length=64)]


class FindParts(Record):
    query: Annotated[str, Field(min_length=1, max_length=160)]


class FindPastJobs(Car):
    work: Text


class SetJob(Car):
    work: Annotated[str, Field(min_length=1, max_length=1200)]
    new_quote: bool

    @model_validator(mode="before")
    @classmethod
    def _without_customer(cls, data: object) -> object:
        """An AI that makes up a customer is ignored. The app finds the name (ADR-0051)."""
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if key != "customer"}
        return data


class NewLine(Record):
    kind: Kind
    description: Text
    quantity: Annotated[str, Field(max_length=16)]
    part_id: Short
    hours_words: Annotated[str, Field(max_length=200)]
    concern: Annotated[str, Field(max_length=300)] = ""
    if_needed: StrictBool = False
    section: Short = ""

    @field_validator("description", "section")
    @classmethod
    def _unmarked(cls, value: str) -> str:
        """A line may be printed, so "[name]" never stands in it."""
        return unmarked(value) or value


class AddLines(Record):
    lines: list[NewLine] = Field(min_length=1, max_length=40)


class ChangeLine(Record):
    line: LineId
    action: Literal["remove", "customer_supplies", "set_quantity", "if_needed", "include"]
    quantity: Annotated[str, Field(max_length=16)]


class SetSection(Record):
    lines: list[LineId] = Field(min_length=1, max_length=200)
    section: Short


class SetBudget(Record):
    words: Annotated[str, Field(min_length=1, max_length=200)]


class CopyQuote(Record):
    version: Annotated[str, Field(min_length=1, max_length=80)]


class SetPrice(Record):
    line: LineId
    words: Annotated[str, Field(min_length=1, max_length=4000)]
    meaning: Literal["supplier_cost", "selling_price", "cost_plus_markup"]


class SetHours(Record):
    line: LineId
    words: Annotated[str, Field(min_length=1, max_length=200)]


class SetRate(Record):
    which: Which
    line: Annotated[str, Field(max_length=64)] = ""  # only for a markup
    words: Annotated[str, Field(min_length=1, max_length=200)]


class SetCardPayment(Record):
    by_card: bool


class LeaveOut(Record):
    items: list[Text] = Field(max_length=40)
    words: Annotated[str, Field(min_length=1, max_length=4000)]


class OwnerWords(Record):
    """For the job lists. Code takes everything else from the message and the quote."""

    owner_words: Annotated[str, Field(min_length=1, max_length=4000)]


class LookUp(Record):
    topic: Topic


class LookInManuals(Record):
    words: Annotated[str, Field(min_length=2, max_length=160)]


class ShowQuote(Record):
    pass


class Accept(Record):
    lines: list[LineId] = Field(max_length=200)
    words: Annotated[str, Field(max_length=4000)]


def _text(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _tool(name: str, description: str, **properties: Any) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


_CAR = {
    "year": _text("Model year, such as 2015. Empty if unknown."),
    "make": _text("Make, such as Ford. Empty if unknown."),
    "model": _text("Model without the trim, such as Mustang or F-150. Empty if unknown."),
    "engine": _text("Engine and trim, such as GT 5.0L. Only what the user said, or empty."),
}
_LINE = _text("The line's ID, such as L2, from the latest quote result.")
_KINDS = ["part", "labour", "service", "material", "fee", "customer_supplied"]
_NEW_LINE = {
    "type": "object",
    "properties": {
        "kind": _text(
            "part, material (fluids and consumables), labour (hours at the shop rate), service "
            "(fixed-price work such as an alignment), fee, or customer_supplied.",
            enum=_KINDS,
        ),
        "description": _text("Short name of the part or work. No prices."),
        "quantity": _text("How many, such as 1 or 2.5. Empty for labor or if unknown."),
        "part_id": _text("The part_id from find_parts for exactly this part, else empty."),
        "hours_words": _text("Labor only: the user's exact words giving the hours, else empty."),
        "concern": _text(
            "What to check before this part goes on this vehicle, in a few words, else empty. The "
            "app shows it, and makes no PDF until the user says that the part fits."
        ),
        "if_needed": {
            "type": "boolean",
            "description": "True only if the user said that this work is only if needed, such as "
            "resurface the flywheel if it is worn. It then has a price and is not in the total.",
        },
        "section": _text(
            "The part of a big job that this line belongs to: the user's own name for it, or a "
            "plain one such as Short block. No numbers. Empty if the quote needs no sections."
        ),
    },
    "required": [
        "kind",
        "description",
        "quantity",
        "part_id",
        "hours_words",
        "concern",
        "if_needed",
        "section",
    ],
    "additionalProperties": False,
}
_WORDS = _text("The exact words in the user's latest message that say so.")
SCHEMAS: dict[str, dict[str, Any]] = {
    tool["name"]: tool
    for tool in (
        _tool(
            "find_parts",
            "Search the shop's parts list by part number or name. Use it before adding a part or "
            "material. The first results match best, but a shared word is not proof of fit.",
            query=_text("A part number, or one or two words such as clutch kit."),
        ),
        _tool(
            "find_past_jobs",
            "Find the shop's approved past jobs for similar work, with the items and hours that "
            "were billed and what was added after quoting. Use it once at the start of a quote. "
            "If same_vehicle is false, tell the user what differs.",
            work=_text("The work, such as replace clutch."),
            **_CAR,
        ),
        _tool(
            "set_job",
            "Start the quote for this chat, or correct its vehicle or work. Call it "
            "before adding lines. Give the whole vehicle each time.",
            **_CAR,
            work=_text("The work the user asked for, in a few words."),
            new_quote={
                "type": "boolean",
                "description": "True only to start a separate quote for a different job.",
            },
        ),
        _tool(
            "add_lines",
            "Add parts, materials, labor, services or fees. The app prices each line, and fills in "
            "likely hours and prices from past jobs for the same work.",
            lines={"type": "array", "items": _NEW_LINE, "description": "The lines to add."},
        ),
        _tool(
            "change_line",
            "Remove a line, mark that the customer supplies the part, or set a quantity. Or take a "
            "line out of the total because the user says that it is only if needed, and include it "
            "again when they say so.",
            line=_LINE,
            action=_text(
                "What to do.",
                enum=["remove", "customer_supplies", "set_quantity", "if_needed", "include"],
            ),
            quantity=_text("The new quantity for set_quantity, else empty."),
        ),
        _tool(
            "set_section",
            "Put lines under a section of the quote, or take them out of it. Each section has its "
            "own subtotal. No price changes.",
            lines={
                "type": "array",
                "items": {"type": "string"},
                "description": "The IDs of the lines, such as L2.",
            },
            section=_text(
                "The user's own name for the section, or a plain one such as Short block. No "
                "numbers of your own. Empty for no section."
            ),
        ),
        _tool(
            "set_price",
            "Use a price the user gave. You never pass the number: quote the user's exact words "
            "and the app reads it. Pass on every price, also a total for several, a discount or a "
            "change. If the app can't use one, it says what to ask and keeps the line open. If the "
            "user then keeps the old price, quote that, such as never mind or leave it.",
            line=_LINE,
            words=_text("The few exact words the user wrote around the one number."),
            meaning=_text(
                "supplier_cost if it is what the shop pays (the app adds the markup), or "
                "selling_price if it is what the customer pays. Ask if unclear. A price the user "
                "wants to charge stays when they also give their cost. Use cost_plus_markup only "
                "when they said to charge their cost plus markup instead of a price they gave.",
                enum=["supplier_cost", "selling_price", "cost_plus_markup"],
            ),
        ),
        _tool(
            "set_hours",
            "Set the total labor hours the user gave for this line. Quote the user's exact words "
            "and the app reads the number. If it can't use them, it says what to ask. If the user "
            "then keeps the old hours, quote that.",
            line=_LINE,
            words=_text("The few exact words the user wrote around the one number."),
        ),
        _tool(
            "set_rate",
            "Set the sales tax, the labor rate or the parts markup for this quote only, when the "
            "user gives it. Or set the markup of one line, such as outside work, if the user gave "
            "it for that line. Quote the user's exact words and the app reads the number. If it "
            "can't use them, ask for the rate.",
            which=_text(
                "tax, labor (what the shop charges an hour), or markup (on parts).",
                enum=["tax", "labor", "markup"],
            ),
            line=_text(
                "Only for a markup that the user gave for one line: its ID, such as L2. Also when "
                "they want the usual markup on it again. Empty for the whole quote."
            ),
            words=_text("The few exact words the user wrote around the one number."),
        ),
        _tool(
            "set_card_payment",
            "Add or remove the shop's card fee.",
            by_card={"type": "boolean", "description": "True if the customer pays by card."},
        ),
        _tool(
            "set_budget",
            "Note what the customer wants to spend, when the user says so. The app shows what is "
            "left. It is never a price of a line. Also when the user drops the budget.",
            words=_text("The few exact words around the one amount, with the word budget."),
        ),
        _tool(
            "copy_quote",
            "Start another version of this quote, when the user wants to compare two. It copies "
            "every line. Later changes go to the copy, and the quote before it stays as it is.",
            version=_text("A short name for the new version, such as Stock heads. No numbers."),
        ),
        _tool(
            "leave_out",
            "Call this when the user says no to parts in `past_job_also_had`. The app then stops "
            "naming them. It changes no line.",
            items={
                "type": "array",
                "items": {"type": "string"},
                "description": "Their names from `past_job_also_had`. Empty for all of them.",
            },
            words=_text("The exact words in the user's latest message that say no."),
        ),
        _tool(
            "look_up",
            "Look up on the web what the job on the current quote needs. The app writes the search "
            "from the quote's vehicle and work, so call set_job first. One search in a reply. The "
            "app shows the findings and their links below your reply.",
            topic=_text(
                "parts for what the job needs, fit for which parts fit this vehicle, or forgotten "
                "for what is often forgotten.",
                enum=["parts", "fit", "forgotten"],
            ),
        ),
        _tool(
            "look_in_manuals",
            "Look in the shop's own manuals for a fact about the vehicle on the quote, such as a "
            "torque, a capacity or a procedure. The app shows the pages to the user below your "
            "reply. You don't see what they say.",
            words=_text("The part and what to know, such as flywheel bolt torque."),
        ),
        _tool(
            "save_job_list",
            "Save the parts and work of this quote as one of the shop's own lists, such as when "
            "the user says save this as my cam list. Only when they say so. The app takes the "
            "name from their words, and shows what it saved below your reply.",
            owner_words=_WORDS,
        ),
        _tool(
            "use_job_list",
            "Add the lines of a saved list to this quote, such as when the user says use my cam "
            "list. Only when they say so. The app skips what is already there.",
            owner_words=_WORDS,
        ),
        _tool(
            "forget_job_list",
            "Set a saved list aside for good, such as when the user says forget my cam list. "
            "Only when they say so, and not to leave it out of one quote.",
            owner_words=_WORDS,
        ),
        _tool("show_quote", "Show the current quote again without changing it."),
        _tool(
            "accept",
            "Call this when the user says yes to the quote that your last reply showed, or to "
            "suggested values on it. A yes to another question of yours is not a yes to the quote. "
            "Without it there is no PDF. If they say that parts "
            "in `check_fit` fit, give the IDs of those lines.",
            lines={
                "type": "array",
                "items": {"type": "string"},
                "description": "Empty for the whole quote. Line IDs if they only accept those.",
            },
            words=_text("The exact words in the user's latest message that say yes."),
        ),
    )
}
