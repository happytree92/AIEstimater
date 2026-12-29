"""Customer document. Only project fields explicitly intended for the customer."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from estimator.engine.preview import Preview
from estimator.workspace.documents import Document, Preferences

FONTS = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", str(FONTS / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("VeraBold", str(FONTS / "VeraBd.ttf")))
INK = "#162735"
GREEN = "#076556"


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


def _table(rows: list[list[Paragraph]], more: Sequence[tuple[Any, ...]] = ()) -> Table:
    return Table(
        rows,
        colWidths=[25, 101, 164, 54, 86, 98],
        repeatRows=1,
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(INK)),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f6f5")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                *more,
            ]
        ),
    )


def _in_sections(
    doc: Document, pricing: Preview, items: dict[str, list[Paragraph]]
) -> tuple[list[list[Paragraph]], list[tuple[Any, ...]]]:
    """The rows under the name of their section, with its subtotal, and how they look."""
    rows: list[list[Paragraph]] = []
    style: list[tuple[Any, ...]] = []
    subtotals = {one.name: one.subtotal for one in pricing.sections}
    for name, lines in doc.by_section():
        # Row 0 is the heading of the table. A name stays with its first line, and a subtotal with
        # its last one, so that no page ends or begins with one of them alone.
        first = len(rows) + 1
        rows.append([paragraph(name, 9, True, GREEN)] + [paragraph("")] * 5)
        rows += [items[line.line_id] for _, line in lines]
        last = len(rows) + 1
        label = paragraph(f"Subtotal {name}", 8, True, right=True)
        amount = paragraph(money(subtotals[name]), 8, True, right=True)
        rows.append([label] + [paragraph("")] * 4 + [amount])
        style += [("SPAN", (0, first), (-1, first)), ("SPAN", (0, last), (4, last))]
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
    header = Table(
        [
            [
                paragraph(shop.business or "Automotive service", 16, True),
                paragraph("ESTIMATE", 19, True, GREEN, True),
            ],
            [
                paragraph(shop.contact),
                paragraph(f"#{number:04d}  /  R{revision}\n{day:%b %d, %Y}", 10, False, INK, True),
            ],
            [paragraph("BILL TO", 8, True, GREEN), paragraph("VEHICLE", 8, True, GREEN)],
            [paragraph(doc.customer + "\n" + doc.address), paragraph(doc.vehicle)],
        ],
        colWidths=[300, 228],
        style=TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 2), (-1, 2), 15),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 14),
                ("LINEBELOW", (0, 1), (-1, 1), 1, colors.HexColor(GREEN)),
            ]
        ),
    )
    labels = ["#", "Product / service", "Description", "Qty", "Rate", "Amount"]
    heading = [paragraph(label, 8, True, "#ffffff", i > 2) for i, label in enumerate(labels)]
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
                paragraph(entry.code or kind, 8, True),
                paragraph(
                    entry.description
                    + (" (customer supplied)" if entry.kind == "customer_supplied" else ""),
                    8,
                ),
                paragraph(f"{entry.quantity} {entry.unit}".strip(), 8, right=True),
                paragraph(money(price.unit_price), 8, right=True),
                paragraph(money(price.amount), 8, True, right=True),
            ]
        )
        drawn[entry.line_id] = group[-1]
    items = _table(rows)
    if pricing.sections:
        body, style = _in_sections(doc, pricing, drawn)
        items = _table([heading, *body], style)
    fee = []
    if doc.card_fee and total.card_fee is not None:
        label = f"Card fee ({doc.card_fee.percent}%)"
        fee = [[paragraph(label, right=True), paragraph(money(total.card_fee), right=True)]]
    sums = Table(
        [
            [paragraph("Subtotal", right=True), paragraph(money(total.subtotal), right=True)],
            *fee,
            [
                paragraph(f"Sales tax ({doc.tax_percent}%)", right=True),
                paragraph(money(total.tax), right=True),
            ],
            [
                paragraph("TOTAL", 12, True, GREEN, True),
                paragraph(money(total.total), 12, True, GREEN, True),
            ],
        ],
        colWidths=[395, 133],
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
    story: list[Any] = [header, Spacer(1, 18), items, KeepTogether([Spacer(1, 12), sums])]
    if len(apart) > 1:
        title_apart = paragraph("If needed, not in the total", 11, True, GREEN)
        note = paragraph(
            "We would charge these only if the work turns out to be needed. Prices are before tax."
        )
        top = KeepTogether([Spacer(1, 18), title_apart, Spacer(1, 4), note, Spacer(1, 6)])
        story.extend([top, _table(apart)])
    if doc.notes:
        story.extend([Spacer(1, 18), paragraph(doc.notes)])
    story.append(KeepTogether([Spacer(1, 32), signature]))

    def footer(canvas: Any, layout: Any) -> None:
        canvas.setFillColor(colors.HexColor("#536675"))
        canvas.setFont("Vera", 8)
        canvas.drawString(48, 24, title)
        canvas.drawRightString(564, 24, f"Page {layout.page}")

    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
