"""Opening a pasted cart link: one page, one time (ADR-0049). No network."""

import asyncio
import gzip
import logging
import zlib
from collections.abc import AsyncIterator, Callable

import httpx2
import pytest

from estimator.ingest import cart_page
from estimator.ingest.cart import CartError
from estimator.ingest.cart_page import DID_NOT_OPEN, open_cart
from estimator.observability.logging import configure_logging
from tests.cart_pages import cart, html

pytestmark = pytest.mark.anyio
ID = "0123456789abcdef" * 2
PAGE = html(cart(2))
HTML = {"content-type": "text/html; charset=utf-8"}
type Handler = Callable[[httpx2.Request], httpx2.Response]


async def opened(handler: Handler) -> str:
    def streamed(request: httpx2.Request) -> httpx2.Response:
        """The mock's answers arrive in pieces, as real ones do."""
        answer = handler(request)
        if not answer.is_stream_consumed:
            return answer
        chunks = _chunks(answer.content, 65536)
        return httpx2.Response(answer.status_code, headers=answer.headers, content=chunks)

    return await open_cart(ID, transport=httpx2.MockTransport(streamed))


async def refused(handler: Handler) -> None:
    with pytest.raises(CartError) as error:
        await opened(handler)
    assert str(error.value) == DID_NOT_OPEN
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


async def test_one_plain_request_that_says_who_it_is() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, headers=HTML | {"set-cookie": "a=b"}, text=PAGE)

    assert await opened(handler) == PAGE
    assert await opened(handler) == PAGE
    assert len(seen) == 2
    for request in seen:
        assert request.method == "GET"
        assert str(request.url) == f"https://www.rockauto.com/en/cart/?cartid={ID}"
        assert request.headers["user-agent"].startswith("estimator")
        assert "mozilla" not in request.headers["user-agent"].lower()
        assert not {"cookie", "authorization", "referer"} & set(request.headers)


@pytest.mark.parametrize(
    "wrong", ["", ID.upper(), ID[:-1], ID + "0", "../" + ID[3:], ID[:-1] + "\n"]
)
async def test_only_an_id_makes_an_address(wrong: str) -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        raise AssertionError("opened")

    with pytest.raises(ValueError, match="cart ID"):
        await open_cart(wrong, transport=httpx2.MockTransport(handler))


@pytest.mark.parametrize("status", [201, 204, 301, 302, 303, 307, 308, 403, 404, 429, 500, 503])
async def test_nothing_but_200_and_no_second_try(status: int) -> None:
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        headers = HTML | {"location": "https://www.rockauto.com/en/", "retry-after": "0"}
        return httpx2.Response(status, headers=headers, text=PAGE)

    await refused(handler)
    assert calls == 1


@pytest.mark.parametrize(
    "error",
    [
        httpx2.ConnectError,
        httpx2.ReadTimeout,
        httpx2.RemoteProtocolError,
        httpx2.ProxyError,
        OSError,
    ],
)
async def test_errors_hold_no_address(error: type[Exception]) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error(f"failed for {request.url}")

    await refused(handler)


@pytest.mark.parametrize("kind", ["application/json", "text/plain", "application/pdf", ""])
async def test_only_a_page(kind: str) -> None:
    await refused(lambda _: httpx2.Response(200, headers={"content-type": kind}, text=PAGE))


async def _chunks(data: bytes, size: int) -> AsyncIterator[bytes]:
    for at in range(0, len(data), size):
        yield data[at : at + size]


async def test_too_large_a_page() -> None:
    big = b"x" * 2_000_001
    await refused(lambda _: httpx2.Response(200, headers=HTML, content=_chunks(big, 65536)))
    assert (
        len(await opened(lambda _: httpx2.Response(200, headers=HTML, content=big[:-1])))
        == 2_000_000
    )


async def test_a_packed_page_and_one_that_unpacks_without_end() -> None:
    packed = HTML | {"content-encoding": "gzip"}
    data = gzip.compress(PAGE.encode())
    for size in (1, 100, 100_000):
        assert (
            await opened(
                lambda _, size=size: httpx2.Response(
                    200, headers=packed, content=_chunks(data, size)
                )  # type: ignore[misc]  # bound now
            )
            == PAGE
        )
    taken = 0

    async def longer() -> AsyncIterator[bytes]:
        nonlocal taken
        yield data
        while True:
            taken += 1
            assert taken < 5
            yield b"x" * 1_000_000

    assert await opened(lambda _: httpx2.Response(200, headers=packed, content=longer())) == PAGE
    taken = 0

    async def bomb() -> AsyncIterator[bytes]:
        nonlocal taken
        packer = zlib.compressobj(9, wbits=31)
        while True:
            taken += 1
            yield packer.compress(b"\0" * 1_000_000) + packer.flush(zlib.Z_SYNC_FLUSH)

    await refused(lambda _: httpx2.Response(200, headers=packed, content=bomb()))
    assert taken < 5
    await refused(lambda _: httpx2.Response(200, headers=packed, content=b"no gzip"))
    await refused(lambda _: httpx2.Response(200, headers=packed, content=data[:-20]))
    other = HTML | {"content-encoding": "br"}
    await refused(lambda _: httpx2.Response(200, headers=other, content=_chunks(b"abc", 3)))


async def test_a_slow_page_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cart_page, "SECONDS", 0.05)

    async def drip() -> AsyncIterator[bytes]:
        while True:
            yield b"x"
            await asyncio.sleep(0.01)

    async with asyncio.timeout(2):
        await refused(lambda _: httpx2.Response(200, headers=HTML, content=drip()))


async def test_the_letters_of_the_page() -> None:
    text = "caf\xe9 \u2013 60\u2033"
    for headers, data, expected in (
        ("text/html", "caf\xe9 \u2013".encode("cp1252"), "caf\xe9 \u2013"),
        ("text/html; charset=windows-1252", "caf\xe9".encode("cp1252"), "caf\xe9"),
        ("text/html; charset=ISO-8859-1", "caf\xe9 \u2013".encode("cp1252"), "caf\xe9 \u2013"),
        ("text/html; charset=UTF-8", text.encode(), text),
        ("text/html", b'<meta charset="utf-8">' + text.encode(), f'<meta charset="utf-8">{text}'),
        ("text/html; charset=utf-8", b"a\xff", "a\ufffd"),
    ):
        response = httpx2.Response(200, headers={"content-type": headers}, content=data)
        assert await opened(lambda _, response=response: response) == expected  # type: ignore[misc]  # bound now
    await refused(
        lambda _: httpx2.Response(200, headers={"content-type": "text/html; charset=x"}, text="a")
    )


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING", "ERROR"])
async def test_no_log_line_holds_the_address(
    level: str, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(level)
    await opened(lambda _: httpx2.Response(200, headers=HTML, text=PAGE))
    await refused(lambda _: httpx2.Response(500, headers=HTML))
    for name in ("httpx2", "httpcore2", "httpcore2.http11", "httpcore2.connection"):
        logging.getLogger(name).info("GET %s", ID)
        logging.getLogger(name).debug("GET %s", ID)
    out = capsys.readouterr()
    assert ID not in out.out + out.err
    logging.getLogger("httpx2").warning("a warning")
    assert ("a warning" in capsys.readouterr().out) is (level != "ERROR")
