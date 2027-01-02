"""The vehicle behind a VIN, from the free service of the US road safety agency (ADR-0054).

Only the VIN goes there. One request for each VIN, no redirect, no second try. Errors and the log
hold no VIN, and nothing is saved: an answer stays in memory until the app restarts.
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2

from estimator.workspace.vehicle import Car

HOST = "https://vpic.nhtsa.dot.gov"
ADDRESS = HOST + "/api/vehicles/DecodeVinValues/"
PAGE = HOST + "/decoder/"  # for people
AGENT = "estimator (self-hosted quote tool; looks up a VIN its user typed)"
SECONDS = 10.0
MOST_BYTES = 200_000
MOST_KEPT = 500

type LookUpVin = Callable[[str], Awaitable[Car | None]]

_VALUES = dict(zip("ABCDEFGH", range(1, 9), strict=True)) | dict(
    zip("JKLMNPRSTUVWXYZ", (1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9), strict=True)
)
_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
_PLAIN = re.compile(r"[A-HJ-NPR-Z\d]{17}")
# Trims that stand behind the model on a quote and say which engine or brakes it has.
_TRIM = re.compile(r"(?:GT|GTS|GTI|SS|LT|LS|LTZ|LX|EX|SE|SEL|LE|XLE|SLT|SLE|XLT)", re.I)


def is_valid(vin: str) -> bool:
    """Whether the check digit is right, as on every car for North America since 1981."""
    if not _PLAIN.fullmatch(vin):
        return False
    total = sum(
        (int(sign) if sign.isdigit() else _VALUES[sign]) * weight
        for sign, weight in zip(vin, _WEIGHTS, strict=True)
    )
    return vin[8] == "0123456789X"[total % 11]


def _text(row: dict[str, Any], key: str) -> str:
    """One field as plain words. What could be anything else on a quote is dropped."""
    value = row.get(key)
    value = value.strip() if isinstance(value, str) else ""
    return value if re.fullmatch(r"[\w .&/()-]{1,50}", value) else ""


def _engine(row: dict[str, Any]) -> str:
    size = _text(row, "DisplacementL")
    parts = []
    if re.fullmatch(r"\d{1,2}(?:\.\d+)?", size) and 0.3 < float(size) < 20:
        parts.append(f"{float(size):.1f}L")
    count, shape = _text(row, "EngineCylinders"), _text(row, "EngineConfiguration").casefold()
    if re.fullmatch(r"\d{1,2}", count):
        letter = "V" if shape.startswith("v") else "I" if shape.startswith("in") else ""
        parts.append(letter + count if letter else f"{count}-cylinder")
    if _text(row, "FuelTypePrimary").casefold() == "diesel":
        parts.append("diesel")
    if _text(row, "Turbo").casefold() == "yes":
        parts.append("turbo")
    return " ".join(parts)


def read(answer: bytes) -> Car | None:
    """The vehicle that the service names, or None if it doesn't know this VIN."""
    try:
        rows = json.loads(answer)["Results"]
        row = rows[0]
        if len(rows) != 1 or not isinstance(row, dict):
            return None
    except ValueError, KeyError, IndexError, TypeError:
        return None
    errors = {one.strip() for one in _text(row, "ErrorCode").replace("/", " ").split()}
    errors |= set(re.findall(r"\d+", str(row.get("ErrorCode", ""))))
    year, make, model = (_text(row, key) for key in ("ModelYear", "Make", "Model"))
    if errors & {"1", "7", "11"} or not re.fullmatch(r"(?:19|20)[0-4]\d|19\d\d", year):
        return None
    if not make or not model:
        return None
    trim = _text(row, "Trim")
    if _TRIM.fullmatch(trim) and trim.casefold() not in model.casefold().split():
        model = f"{model} {trim}"
    make = make if len(make) <= 3 else make.title()
    return Car(year=int(year), make=make, model=model[:50], engine=_engine(row)[:50])


class VinService:
    """Asks the service, and remembers what it said about a VIN while the app runs."""

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._kept: dict[str, Car | None] = {}

    async def __call__(self, vin: str) -> Car | None:
        """The vehicle, or None if the service doesn't know it or didn't answer."""
        if not is_valid(vin):
            return None
        if vin not in self._kept:
            try:
                answer = await self._ask(vin)
            except httpx2.HTTPError, httpx2.StreamError, OSError, TimeoutError:
                return None  # not kept, so the next message tries again
            if answer is None:
                return None
            while len(self._kept) >= MOST_KEPT:
                del self._kept[next(iter(self._kept))]
            self._kept[vin] = read(answer)
        return self._kept[vin]

    async def _ask(self, vin: str) -> bytes | None:
        async with (
            asyncio.timeout(SECONDS),
            httpx2.AsyncClient(
                timeout=SECONDS,
                trust_env=False,
                follow_redirects=False,
                transport=self._transport,
            ) as client,
            client.stream(
                "GET",
                ADDRESS + vin,
                params={"format": "json"},
                headers={"User-Agent": AGENT, "Accept": "application/json"},
            ) as response,
        ):
            if response.status_code != 200:
                return None
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MOST_BYTES:
                    return None
            return bytes(body)
