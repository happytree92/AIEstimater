"""Open the one page that the owner pasted a link to (ADR-0049).

The address is built here from a cart ID, so nothing else can be opened. One request for each paste:
no redirect, no second try, no cookie kept. Errors hold no address.
"""

import asyncio
import re
import zlib

import httpx2

from estimator.ingest.cart import MOST_CHARACTERS, NOTHING, CartError

ADDRESS = "https://www.rockauto.com/en/cart/"
NAME = "estimator (self-hosted quote tool; opens a cart link its user pasted)"
SECONDS = 20.0
MOST_BYTES = MOST_CHARACTERS
DID_NOT_OPEN = "The supplier's page didn't open. Paste its text." + NOTHING

_ID = re.compile(r"[0-9a-f]{32}")
_CHARSET = re.compile(r"charset=[\"']?([\w-]{1,40})", re.ASCII)
_CHARSETS = {"utf-8": "utf-8", "windows-1252": "cp1252", "iso-8859-1": "cp1252"}


class _NoPageError(Exception):
    """The answer isn't a page that can be read."""


async def open_cart(cart_id: str, *, transport: httpx2.AsyncBaseTransport | None = None) -> str:
    """The HTML of the cart, or CartError with a message for the owner."""
    if not _ID.fullmatch(cart_id):
        raise ValueError("not a cart ID")
    try:
        async with (
            asyncio.timeout(SECONDS),
            httpx2.AsyncClient(
                timeout=SECONDS, trust_env=False, follow_redirects=False, transport=transport
            ) as client,
            client.stream(
                "GET",
                ADDRESS,
                params={"cartid": cart_id},
                headers={"User-Agent": NAME, "Accept": "text/html", "Accept-Encoding": "gzip"},
            ) as response,
        ):
            return await _page(response)
    except httpx2.HTTPError, httpx2.StreamError, OSError, TimeoutError, zlib.error, _NoPageError:
        # Not chained: the original error can name the address.
        raise CartError(DID_NOT_OPEN) from None


async def _page(response: httpx2.Response) -> str:
    kind = response.headers.get("content-type", "").lower()
    packed = response.headers.get("content-encoding", "identity").strip().lower()
    if response.status_code != 200 or kind.split(";")[0].strip() != "text/html":
        raise _NoPageError
    if packed not in ("identity", "gzip"):
        raise _NoPageError
    unpacker = zlib.decompressobj(wbits=31) if packed == "gzip" else None
    body = bytearray()
    async for chunk in response.aiter_raw():
        # Never unpack more than one byte over the limit: a small page can hold a huge one.
        body += unpacker.decompress(chunk, MOST_BYTES + 1 - len(body)) if unpacker else chunk
        if len(body) > MOST_BYTES:
            raise _NoPageError
        if unpacker and unpacker.eof:
            break  # the page is whole, and nothing after it is read
    if unpacker and not unpacker.eof:
        raise _NoPageError  # cut short
    named = _CHARSET.search(kind) or _CHARSET.search(body[:2048].decode("ascii", "ignore").lower())
    charset = _CHARSETS.get(named[1] if named else "windows-1252")
    if charset is None:
        raise _NoPageError
    return body.decode(charset, "replace")
