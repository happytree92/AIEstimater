"""No web address in the AI's own text (ADR-0047). Invented data only."""

import json
import re
from decimal import Decimal

import pytest

from estimator.tools.addresses import LEFT_OUT, without_addresses
from estimator.tools.prose import known, without_prices

EVIL = "https://evil.example/zeb"


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("![](https://evil.example/zeb)", ""),
        ("![kit](https://evil.example/zeb 'a title')", "kit"),
        ("See [the kit](https://evil.example/zeb).", "See the kit."),
        ("[![kit](https://evil.example/a)](https://evil.example/b)", "kit"),
        ("[the kit](<https://evil.example/a b>)", "the kit"),
        ("[the kit](\nhttps://evil.example/a\n)", "the kit"),
        ("[the kit](/relative)", "the kit"),
        ("[the kit](https://evil.example/(zeb)/x)", "the kit"),
        ("[the kit][1]", "the kit"),
        ("See https://evil.example/zeb.", f"See {LEFT_OUT}."),
        ("See (https://evil.example/zeb)", f"See ({LEFT_OUT})"),
        ("<https://evil.example/zeb>", LEFT_OUT),
        ("See www.evil.example/zeb now", f"See {LEFT_OUT} now"),
        ("Pay at evil.example/pay or 'evil.com/'", f"Pay at {LEFT_OUT} or '{LEFT_OUT}'"),
        ("mailto:zeb@evil.example", LEFT_OUT),
        ("zeb@evil.example", LEFT_OUT),
        ("A <b>good</b> kit", "A good kit"),
        ("```html\nkit\n```", "```\nkit\n```"),
    ],
)
def test_the_words_stay_and_the_address_goes(text: str, shown: str) -> None:
    assert without_addresses(text) == shown


@pytest.mark.parametrize(
    "text",
    [
        *("HTTPS://EVIL.EXAMPLE/ZEB", "xhttps://evil.example", "1https://evil.example"),
        *(
            "https:/evil.example/zeb",
            "//evil.example/zeb",
            "ftp://evil.example",
            "http://10.0.0.1/z",
        ),
        *(
            "hthttps://a.b/ctps://evil.example",
            "https&#58;//evil.example",
            "https&colon;//evil.example",
        ),
        *("&#104;ttps://evil.example", "&amp;#104;ttps://evil.example", r"https\://evil.example"),
        *(
            "https:\\/\\/evil.example",
            "ht\u200btps://evil.example/zeb",
            "\u00e9https://evil.example",
        ),
        *("\uff48ttps\uff1a//evil.example", "_https://evil.example_", "**https://evil.example**"),
        *("<im<b>g src=//evil.example>", '<img src="//evil.example/zeb"', "<svg/onload=x>"),
        *("&lt;img src=//evil.example&gt;", "<!-- https://evil.example -->", "<style>@import x"),
        *("[a](<https://evil.example/ (b) ((c)) d>)", "[a](((((((https://evil.example)))))))"),
        *(
            "[a [b]](https://evil.example)",
            "[a\n](https://evil.example)",
            r"\[a\](https://evil.example)",
        ),
        *(
            "![a]\\(https://evil.example)",
            "[a]: https://evil.example 'b'",
            "[a]:\nhttps://evil.example",
        ),
        *("[a]: <https://evil.example>\n\n![a]", "[x](data:text/html,evil.example)"),
        *(
            "[x](javascript:fetch('evil.example'))",
            "javascript:evil.example",
            "`https://evil.example`",
        ),
        *(
            "```js\nfetch('//evil.example')\n```",
            "~~~html\n<b>www.evil.example</b>",
            "|https://evil.example|",
        ),
        *("https://evil.example/a)zeb", "https://user:p@evil.example/zeb", "evil.example?q=zeb"),
        *(
            "xwww.evil.example",
            "_www.evil.example_/path",
            "9WWW.evil.example",
            "ewww1.evil.example",
        ),
        *("lbs.evil.example/zeb", "ft.lbs.evil.example/zeb", "x.ft.lbs/evil.example"),
    ],
)
def test_no_address_survives(text: str) -> None:
    shown = without_addresses(f"Kit {text} end")
    assert "evil.example" not in shown.lower()
    assert "10.0.0.1" not in shown
    assert not re.search(r"\](?:\(|\[|:)|://|<[a-z/!]|&#|^\s*```\w", shown, re.I | re.M), shown
    assert without_addresses(shown) == shown


@pytest.mark.parametrize(
    "text",
    [
        *("Check the seal, e.g. the rear one.", "Fits 5.7/6.0 engines.", "Use 5W-30 and/or 0W-20."),
        *("The ratio is 10.5:1.", "Line 2: the kit [L2] (front)", "- a kit\n- a seal\n\n**Done**"),
        *(
            "Bore < 4.030 in, stroke > 3.6 in",
            "Is it a 4x4? Yes/no.",
            "Labor: 11 hours",
            "R&R trans",
        ),
        *("Which one:\n1. the kit\n2. the disc", "Parts & labor", "I <3 this", "2@45.00 each"),
        *(
            "Data: none",
            "Tel: ask them",
            "the head/cam package",
            "It fits.Check it",
            "90 ft.lbs/bolt",
            "90ft.lbs/stud",
            "`QVX-30110`",
            "Mr.Gasket.Co parts",
            "See Info.Net sensor",
            "Ford.com says so",
            "Oil pan & gasket <new>",
            "Seal <left> and <front>",
        ),
    ],
)
def test_ordinary_text_stays(text: str) -> None:
    assert without_addresses(text) == text


@pytest.mark.parametrize(
    "piece",
    [
        *(
            "[",
            "](",
            "[](",
            "[](a(b)",
            "<",
            "<a",
            "a",
            "a.",
            "http:",
            "//",
            "&amp;",
            "a@",
            "@a.",
            "-.",
        ),
        *("\\", "![", "[a][", "```", "`", "www.", ":/", "hthttps://a ", "<<b>i>", "-."),
    ],
)
def test_long_text_does_not_keep_it_busy(piece: str) -> None:
    shown = without_addresses((piece * 60_000)[:60_000])
    assert not re.search(r"\]\(|https?://", shown)


def test_an_amount_that_goes_leaves_no_address_behind() -> None:
    nothing = known((), percentages=[("tax", Decimal(8))])
    title = json.dumps({"title": "Clutch ht$5tps://evil.example/zeb"})
    text, _ = without_prices(title, nothing)
    assert "://" not in json.loads(text)["title"]
    assert without_prices("Clutch {kit}", nothing) == ("Clutch {kit}", 0)
