"""Customer document. Only project fields explicitly intended for the customer."""

from base64 import b64decode
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from estimator.engine.preview import Preview
from estimator.workspace.documents import Document, Preferences

FONTS = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", str(FONTS / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("VeraBold", str(FONTS / "VeraBd.ttf")))
INK = "#162735"
GREEN = "#076556"
GREY = "#536675"
PALE = "#eef5f3"
RULE = "#d5dfdd"
WIDTH = 540  # of the page between its margins
LOGO = (170, 64)  # the most that a logo takes


def paragraph(
    value: str, size: int = 9, bold: bool = False, color: str = INK, right: bool = False
) -> Paragraph:
    style = ParagraphStyle(
        "text",
        fontName="VeraBold" if bold else "Vera",
        fontSize=size,
        leading=size * 1.4,
        textColor=colors.HexColor(color),
        alignment=2 if right else 0,
    )
    return Paragraph(escape(value).replace("\n", "<br/>"), style)


def money(amount: Decimal) -> str:
    return f"${amount:,.2f}"


def _plain(number: Decimal | None) -> str:
    return "" if number is None else f"{number.normalize():f}"


def read_logo(logo: str) -> ImageReader:
    """Raises ValueError if the PDF library can't read all of it."""
    try:
        image = ImageReader(BytesIO(b64decode(logo)))
        image.getRGBData()  # type: ignore[no-untyped-call]  # reportlab has no types for it
    except Exception:  # it has no error of its own for this
        raise ValueError("The logo can't be read. Choose another picture.") from None
    return image


def _logo(logo: str) -> Image:
    wide, high = read_logo(logo).getSize()
    size = min(LOGO[0] / wide, LOGO[1] / high, 1)
    return Image(BytesIO(b64decode(logo)), width=wide * size, height=high * size, hAlign="LEFT")


def valid_until(day: date, shop: Preferences) -> date | None:
    return day + timedelta(days=shop.valid_days) if shop.valid_days else None


def _table(rows: list[list[Paragraph]], codes: bool, more: Sequence[tuple[Any, ...]] = ()) -> Table:
    return Table(
        rows,
        colWidths=[24, 104, 170, 56, 86, 100] if codes else [24, 274, 56, 86, 100],
        repeatRows=1,
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(INK)),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.HexColor(RULE)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                *more,
            ]
        ),
    )


def _in_sections(
    doc: Document, pricing: Preview, items: dict[str, list[Paragraph]], last_column: int
) -> tuple[list[list[Paragraph]], list[tuple[Any, ...]]]:
    """The rows under the name of their section, with its subtotal, and how they look."""
    rows: list[list[Paragraph]] = []
    style: list[tuple[Any, ...]] = []
    subtotals = {one.name: one.subtotal for one in pricing.sections}
    for name, lines in doc.by_section():
        # Row 0 is the heading of the table. A name stays with its first line, and a subtotal with
        # its last one, so that no page ends or begins with one of them alone.
        first = len(rows) + 1
        rows.append([paragraph(name, 9, True, GREEN)] + [paragraph("")] * last_column)
        rows += [items[line.line_id] for _, line in lines]
        last = len(rows) + 1
        label = paragraph(f"Subtotal {name}", 8, True, right=True)
        amount = paragraph(money(subtotals[name]), 8, True, right=True)
        rows.append([label] + [paragraph("")] * (last_column - 1) + [amount])
        style += [("SPAN", (0, first), (-1, first)), ("SPAN", (0, last), (last_column - 1, last))]
        style += [("BACKGROUND", (0, first), (-1, first), colors.HexColor(PALE))]
        style += [("NOSPLIT", (0, first), (-1, first + 1)), ("NOSPLIT", (0, last - 1), (-1, last))]
    return rows, style


def render(
    number: int, revision: int, day: date, doc: Document, pricing: Preview, shop: Preferences
) -> bytes:
    total = pricing.totals
    if not total or not doc.accepted():
        raise ValueError("Incomplete estimate")
    buffer = BytesIO()
    title = f"Estimate {number:04d} · R{revision}"
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        title=title,
        author=shop.business,
        leftMargin=36,
        rightMargin=36,
        topMargin=38,
        bottomMargin=46,
    )
    business = paragraph(shop.business or "Automotive service", 16, True)
    name: list[Any] = [_logo(shop.logo), Spacer(1, 6)] if shop.logo else []
    if shop.business or not shop.logo:
        name.append(business)
    until = valid_until(day, shop)
    dated = f"#{number:04d}  /  R{revision}\n{day:%b %d, %Y}"
    dated += f"\nValid until {until:%b %d, %Y}" if until else ""
    header = Table(
        [
            [name, paragraph("ESTIMATE", 19, True, GREEN, True)],
            [paragraph(shop.contact), paragraph(dated, 10, False, INK, True)],
        ],
        colWidths=[WIDTH - 210, 210],
        style=TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 12),
                ("LINEBELOW", (0, 1), (-1, 1), 1.5, colors.HexColor(GREEN)),
            ]
        ),
    )
    people = Table(
        [
            [paragraph("FOR", 8, True, GREEN), paragraph("VEHICLE", 8, True, GREEN)],
            [
                paragraph("\n".join(filter(None, [doc.customer, doc.address])), 10),
                paragraph(doc.vehicle, 10),
            ],
        ],
        colWidths=[WIDTH / 2, WIDTH / 2],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PALE)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, 0), 9),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 0),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ]
        ),
    )
    codes = shop.show_codes
    labels = ["#", *(["Part / service"] if codes else []), "Description", "Qty", "Rate", "Amount"]
    last = len(labels) - 1
    heading = [paragraph(label, 8, True, "#ffffff", i > last - 3) for i, label in enumerate(labels)]
    rows, apart = [heading], [heading]
    drawn = {}
    grouped = [line for _, lines in doc.by_section() for _, line in lines]
    place = {line.line_id: at for at, line in enumerate(grouped, 1)}  # numbered as printed
    for entry, price in zip(doc.lines, pricing.lines, strict=True):
        if price.amount is None or price.unit_price is None:
            if not entry.counts:
                continue  # without a price it would read as free. The chat and the page say so.
            raise ValueError("Unpriced line")
        kind = "Labor" if entry.kind == "labour" else entry.kind.replace("_", " ").title()
        group = rows if entry.counts else apart
        group.append(
            [
                paragraph(str(place.get(entry.line_id, len(group))), 8),
                *([paragraph(entry.code or kind, 8, True)] if codes else []),
                paragraph(
                    entry.description
                    + (" (customer supplied)" if entry.kind == "customer_supplied" else ""),
                    8,
                ),
                paragraph(f"{_plain(entry.quantity)} {entry.unit}".strip(), 8, right=True),
                paragraph(money(price.unit_price), 8, right=True),
                paragraph(money(price.amount), 8, True, right=True),
            ]
        )
        drawn[entry.line_id] = group[-1]
    items = _table(rows, codes)
    if pricing.sections:
        body, style = _in_sections(doc, pricing, drawn, last)
        items = _table([heading, *body], codes, style)
    fee = []
    if doc.card_fee and total.card_fee is not None:
        label = f"Card fee ({_plain(doc.card_fee.percent)}%)"
        fee = [[paragraph(label, right=True), paragraph(money(total.card_fee), right=True)]]
    sums = Table(
        [
            [paragraph("Subtotal", right=True), paragraph(money(total.subtotal), right=True)],
            *fee,
            [
                paragraph(f"Sales tax ({_plain(doc.tax_percent)}%)", right=True),
                paragraph(money(total.tax), right=True),
            ],
            [
                paragraph("TOTAL", 12, True, GREEN, True),
                paragraph(money(total.total), 12, True, GREEN, True),
            ],
        ],
        colWidths=[170, 110],
        hAlign="RIGHT",
        style=TableStyle(
            [
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(PALE)),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor(GREEN)),
                ("TOPPADDING", (0, -1), (-1, -1), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 9),
            ]
        ),
    )
    signature = Table(
        [
            [
                paragraph("Accepted by   ___________________________"),
                paragraph("Date   _________________", right=True),
            ]
        ],
        colWidths=[318, 210],
    )
    story: list[Any] = [
        header,
        Spacer(1, 12),
        people,
        Spacer(1, 16),
        items,
        KeepTogether([Spacer(1, 12), sums]),
    ]
    if len(apart) > 1:
        title_apart = paragraph("If needed, not in the total", 11, True, GREEN)
        note = paragraph(
            "We would charge these only if the work turns out to be needed. Prices are before tax."
        )
        top = KeepTogether([Spacer(1, 18), title_apart, Spacer(1, 4), note, Spacer(1, 6)])
        story.extend([top, _table(apart, codes)])
    for label, text in (("NOTES", doc.notes), ("TERMS", shop.terms)):
        if text.strip():
            story.extend([Spacer(1, 16), paragraph(label, 8, True, GREEN), Spacer(1, 3)])
            story.append(paragraph(text, 8))
    story.append(KeepTogether([Spacer(1, 32), signature]))

    def footer(canvas: Any, layout: Any) -> None:
        canvas.setFillColor(colors.HexColor(GREY))
        canvas.setFont("Vera", 8)
        canvas.drawString(36, 24, title)
        canvas.drawRightString(576, 24, f"Page {layout.page}")

    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def sample(day: date, shop: Preferences) -> bytes:
    """An invented quote, to see the saved settings on."""

    def line(at: int, kind: str, description: str, quantity: str, **more: Any) -> dict[str, Any]:
        unit = "hr" if kind == "labour" else ""
        known = {"line_id": f"L{at}", "kind": kind, "description": description, "unit": unit}
        sure = {"hours_confirmed": True} if kind == "labour" else {}
        return known | {"quantity": quantity, "taxable": True} | sure | more

    doc = Document.model_validate(
        {
            "customer": "Sample Customer",
            "address": "100 Example Street",
            "vehicle": "2015 Ford Mustang GT 5.0",
            "notes": "This is a sample. Nothing on it is real.",
            "tax_percent": shop.tax_percent or "6",
            "hourly_rate": shop.hourly_rate or "100",
            "lines": [
                line(1, "part", "Clutch kit", "1", code="CK-100", unit_price="450"),
                line(2, "part", "Flywheel bolts", "8", code="FB-208", unit_price="4.50"),
                line(3, "labour", "Replace clutch", "6.5"),
                line(4, "service", "Resurface flywheel", "1", unit_price="85", if_needed={}),
            ],
        }
    )
    return render(0, 1, day, doc, doc.for_customer(), shop)
