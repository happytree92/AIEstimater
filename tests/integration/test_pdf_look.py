"""The looks of the customer's PDF, set in Administration (milestone 4). Invented data only."""

import struct
import zlib
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import pytest
from pypdf import PdfReader

from tests.integration import test_similar_jobs as similar
from tests.integration.test_outside_work import begin
from tests.integration.test_similar_jobs import Garage, newest, tell
from tests.integration.test_suggested_quotes import accept, export
from tests.integration.test_workspace import API

shop = similar.shop


def png(wide: int = 60, high: int = 20, *, whole: bool = True) -> str:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    size = struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)
    rows = zlib.compress((b"\0" + b"\x07\x65\x56" * wide) * high)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size)
    data += chunk(b"IDAT", rows if whole else b"nothing") + chunk(b"IEND", b"")
    return b64encode(data).decode()


def save(shop: Garage, **values: Any) -> Any:
    settings = shop.client.get(API + "/start").json()["settings"]
    return shop.client.put(API + "/settings", json=settings | values)


def sample(shop: Garage) -> str:
    answer = shop.client.get(API + "/settings/sample")
    assert answer.headers["content-type"] == "application/pdf"
    return text_of(answer.content)


def text_of(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


def test_without_settings_there_is_no_logo_no_terms_and_part_numbers(shop: Garage) -> None:
    text = sample(shop)
    assert "CK-100" in text
    assert "TERMS" not in text
    assert "Valid until" not in text


def test_the_settings_reach_the_customers_pdf(shop: Garage) -> None:
    done = save(shop, logo=png(), terms="A deposit is due first.", valid_days=30, show_codes=False)
    done.raise_for_status()
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    text = export(newest(shop))
    until = datetime.now(UTC).date() + timedelta(days=30)
    assert f"Valid until {until:%b %d, %Y}" in text
    assert "A deposit is due first." in text
    assert "Part / service" not in text
    assert "Head gasket set" in text
    assert "$1,764.90" in text
    assert "CK-100" not in sample(shop)


def test_a_new_setting_changes_no_pdf_that_was_made(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    made = export(quote)
    save(shop, terms="New terms.").raise_for_status()
    again = shop.client.get(f"{API}{quote.path}/revisions/2")  # the chat made the first
    assert text_of(again.content) == made


@pytest.mark.parametrize(
    "logo", ["not base64!", b64encode(b"GIF89a" + b"0" * 40).decode(), png(1300), png(whole=False)]
)
def test_a_logo_that_is_none_is_refused_and_the_old_one_stays(shop: Garage, logo: str) -> None:
    save(shop, logo=png()).raise_for_status()
    assert save(shop, logo=logo).status_code in (400, 422)
    assert shop.client.get(API + "/start").json()["settings"]["logo"] == png()


@pytest.mark.parametrize("days", [0, 366, "soon"])
def test_days_that_make_no_sense_are_refused(shop: Garage, days: object) -> None:
    assert save(shop, valid_days=days).status_code == 422


def test_an_older_page_keeps_the_looks(shop: Garage) -> None:
    save(shop, logo=png(), terms="Mine.", valid_days=14).raise_for_status()
    settings = shop.client.get(API + "/start").json()["settings"]
    older = {key: value for key, value in settings.items() if key not in ("logo", "terms")}
    shop.client.put(API + "/settings", json=older).raise_for_status()
    kept = shop.client.get(API + "/start").json()["settings"]
    assert (kept["logo"], kept["terms"], kept["valid_days"]) == (png(), "Mine.", 14)
