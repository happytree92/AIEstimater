"""Interim numbers guard: remove currency amounts the model writes (DEVELOPER_PLAN §7.4).

The plan's post-check strips every amount in the model's prose that doesn't exactly
equal a value in the engine output for the request. Until the engine exists (M5),
nothing the model writes can match. The Owner chose to remove **currency amounts**
and keep other numbers (D-037). Marking single amounts proved leaky (review round 2:
"1,200 US dollars", "500€", a "Cost ($)" table header over bare numbers, "$1,000 or
2,000"), so the guard works on context instead:

- A **money mention** is a currency symbol (any Unicode `Sc` character, fullwidth
  ones included), a currency code or name ("USD", "dollars", "yen"), or a price word
  ("cost", "total", "rate", "fee", "amount"). The lists are below. "CAD" and "RUB"
  count only in upper case next to a number ("CAD 1,200"), because "CAD drawing" and
  "rub down" are common in this trade.
- A **block** is a run of lines up to a blank line or a heading: a paragraph, a list
  or a table, with any label line directly above it.
- In a block that mentions money, every number is replaced with `PLACEHOLDER`, and
  list numbering at a line start becomes `1`. If the block's last line ends with a
  colon ("**Costs:**"), the next block is covered too.
- A heading that mentions money covers its whole section: up to the next heading of
  the same or a higher level (as many `#` or fewer). Its sub-headings stay inside.
- Numbers anywhere else are kept unchanged.

A number is a run of decimal digits in any script, with `,` `.` or a space (also
non-breaking or thin) between digit groups: `1,200`, `12.5`, `1 200`. Not caught,
and accepted as interim gaps (ADR-0022): amounts written as words; numeral symbols
(Roman numerals, circled numbers, superscripts, fraction characters, CJK numerals);
amounts in a block that doesn't mention money itself, such as a list under a money
label that isn't a heading and doesn't end with a colon; setext headings (a line
underlined with `---` or `===`), which count as ordinary lines; and currency names
not in the lists.

Streaming: `feed` releases text as soon as its fate is known. Outside money, a block
is held from its first number until the block ends or mentions money; a block held
for more than `_MAX_BLOCK_HOLD` characters is treated as money (fail closed). Inside
money, only a trailing number and a line start that may be list numbering, a blank
line or a heading are held. A line start is also held until it is clear whether it
is a heading. Every hold is bounded and each character is examined a bounded
number of times, so the work is linear. `scrub` runs the same code on the whole
text, so any chunking gives the same output, except that a number longer than
`_MAX_NUMBER_HOLD` characters may be replaced in parts. No part shows a digit.
"""

import re
import unicodedata
from collections.abc import Callable

PLACEHOLDER = "[number removed]"

_SEPARATORS = ",. \u00a0\u202f"
_NUMBER = rf"\d+(?:[{_SEPARATORS}]\d+)*"
_LIST_MARKER = r"^([ \t]{0,16})\d{1,3}([.)])(?=[ \t])"
_TOKEN = re.compile(rf"{_LIST_MARKER}|{_NUMBER}", re.MULTILINE)
_LINE_PREFIX = re.compile(r"[ \t]{0,16}(?:\d{1,3}[.)]?)?")  # may still become list numbering
_DIGIT = re.compile(r"\d")

# Line kinds, matched at a line start. A heading starts a new block and section.
_HEADING = re.compile(r"[ ]{0,3}#{1,6}[ \t\n]")
_HEADING_AT_END = re.compile(r"[ ]{0,3}#{1,6}\Z")
_HEADING_PREFIX = re.compile(r"[ ]{0,3}#{0,6}")
_BLANK = re.compile(r"[ \t]{0,64}\n")
_BLANK_AT_END = re.compile(r"[ \t]{0,64}\Z")
_BLANK_PREFIX = re.compile(r"[ \t]{0,64}")
_INDENT = re.compile(r"[ \t]{0,16}")

_CURRENCY_SYMBOLS = "".join(chr(c) for c in range(0x20000) if unicodedata.category(chr(c)) == "Sc")
_MONEY_SYMBOL = re.compile(f"[{re.escape(_CURRENCY_SYMBOLS)}]")
_CURRENCY_NAMES = (
    # Currency names (not "won", "real", "dong" or "mark": too common as words).
    "dollars?|cents?|euros?|pounds?|pence|penny|pennies|sterling|quid|bucks?|yen|yuan"
    "|renminbi|rupees?|rs|francs?|pesos?|rand|rubles?|roubles?|lira|lire|liras"
    "|shekels?|dirhams?|riyals?|rials?|baht|ringgit|zlotys?|forint|krona|kronor"
    "|krone|kroner|kr|naira|shillings?"
    # ISO 4217 codes (not "try" or "php": common as words).
    "|usd|aud|nzd|eur|gbp|jpy|cny|rmb|inr|chf|sek|nok|dkk|mxn|brl|zar|hkd|sgd"
    "|krw|pln|czk|huf|ils|aed|sar|thb|myr|idr|ngn|kes"
)
_MONEY_WORDS = (
    _CURRENCY_NAMES
    # Price words.
    + "|costs?|costing|costed|prices?|priced|pricing|budgets?|budgeted|fees?|tax|taxes"
    "|taxed|subtotals?|totals?|totaling|totalling|quotes?|quoted|invoices?|invoiced"
    "|payments?|pay|pays|paid|charges?|charged|rates?|spend|spends|spending|spent"
    "|discounts?|discounted|markups?|margins?|wages?|salary|salaries|money|cash"
    "|expensive|cheap|cheaper|cheapest|afford|affordable|amounts?"
)
# Codes that are also common words here: only in upper case, next to a number.
_NEAR_NUMBER_CODE = r"(?:CAD|RUB)"
_NEAR = r"[ \t\xa0]{0,3}"
_MONEY_WORD = re.compile(
    rf"\b(?:{_MONEY_WORDS})\b"
    rf"|(?-i:\b{_NEAR_NUMBER_CODE}{_NEAR}\d|\d{_NEAR}{_NEAR_NUMBER_CODE}\b)",
    re.IGNORECASE,
)
_FULLWIDTH = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}  # fullwidth letters read as ASCII
_TAIL = 17  # longer than any money mention

# Hold bounds, in characters.
_MAX_NUMBER_HOLD = 64
_MAX_BLOCK_HOLD = 2000


def _mentions_money(tail: str, text: str, complete: bool) -> bool:
    """Whether `text`, after the line's examined `tail`, mentions money.

    A word at the very end counts only if `complete`: more text could extend it. A
    cut tail's first character only gives context for the word boundary after it.
    """
    window = (tail + text).translate(_FULLWIDTH)
    start = 1 if len(tail) > _TAIL else 0
    if _MONEY_SYMBOL.search(window, start):
        return True
    return any(
        complete or match.end() < len(window) for match in _MONEY_WORD.finditer(window, start)
    )


def _tail(text: str) -> str:
    """The end of a line's examined text, kept to catch a money word split by a chunk.

    A cut tail keeps one more character, so the word boundary before the rest is known.
    """
    return text if len(text) <= _TAIL else text[-(_TAIL + 1) :]


def _heading_level(text: str, i: int) -> int:
    """The level (number of `#`) of the heading that starts at `i`."""
    marker = text[i : i + 9].lstrip(" ")
    return len(marker) - len(marker.lstrip("#"))


def _introduces(marks: str) -> bool:
    """Whether a line ending in `marks` introduces what follows: a colon, maybe bold."""
    return marks.translate(_FULLWIDTH).rstrip("*_").endswith(":")


def _marks(text: str) -> str:
    """The last few characters of `text` that are not white space."""
    return "".join(text.split())[-4:]


def _is_heading(text: str, i: int, final: bool) -> bool | None:
    """Whether the line starting at `i` is a heading; None if it can't be told yet."""
    if _HEADING.match(text, i) or (final and _HEADING_AT_END.match(text, i)):
        return True
    if not final and _HEADING_PREFIX.fullmatch(text, i):
        return None
    return False


def _line_kind(text: str, i: int, final: bool) -> str | None:
    """Classify the line starting at `i` as heading, blank or other; None if not yet known."""
    heading = _is_heading(text, i, final)
    if heading:
        return "heading"
    if _BLANK.match(text, i) or (final and _BLANK_AT_END.match(text, i)):
        return "blank"
    if heading is None or (not final and _BLANK_PREFIX.fullmatch(text, i)):
        return None
    return "other"


# Decides whether to keep a number: the number, the text before it and the text after it.
type Keep = Callable[[str, str, str], bool]


def _scrub(text: str, at_line_start: bool, keep: Keep | None = None) -> tuple[str, int]:
    """Replace every number in `text`; list numbering at a line start becomes 1."""
    removed = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal removed
        indent, delimiter = match.group(1, 2)
        if delimiter is not None:
            return f"{indent}1{delimiter}"  # list numbering, renumbered
        source = match.string
        if keep and keep(match[0], source[: match.start()], source[match.end() :]):
            return match[0]
        removed += 1
        return PLACEHOLDER

    if at_line_start:
        return _TOKEN.sub(replace, text), removed
    # Mid-line: a leading character stops `^` from treating the start as a line start.
    return _TOKEN.sub(replace, "x" + text)[1:], removed


def beside_currency(before: str, after: str) -> bool:
    """Whether a number is written as an amount of money, such as $5 or 5 dollars."""
    prefix = before.translate(_FULLWIDTH).rstrip()[-12:]
    word = re.search(r"[A-Za-z]+$", prefix)
    follow = re.match(r"[ \t\xa0-]{0,3}([A-Za-z]+)", after.translate(_FULLWIDTH))
    codes = re.compile(rf"(?:{_CURRENCY_NAMES}|cad|rub)", re.IGNORECASE)
    return bool(
        _MONEY_SYMBOL.search(prefix[-1:] + after.lstrip()[:1])
        or (word and codes.fullmatch(word[0]))
        or (follow and codes.fullmatch(follow[1]))
    )


def scrub(text: str, keep: Keep | None = None) -> tuple[str, int]:
    """Remove currency amounts from a whole answer. Returns the text and how many."""
    guard = NumbersGuard(keep)
    clean = guard.feed(text) + guard.flush()
    return clean, guard.removed


class NumbersGuard:
    """Removes currency amounts from streamed text, whatever the chunk boundaries."""

    def __init__(self, keep: Keep | None = None) -> None:
        self._keep = keep
        self._buf = ""  # text not yet released
        self._money = False  # numbers are being removed
        self._section_level = 0  # ...to the next heading of this level or higher, if not 0
        self._holding = False  # outside money: the buffer is a held block
        self._checked = 0  # holding: characters of the held block already examined
        self._at_line_start = True  # the buffer starts a line
        self._fresh_line = True  # this line's start has not been classified yet
        self._heading_level = 0  # the current line is a heading of this level, if not 0
        self._tail = ""  # end of the current line's examined text
        self._ahead = 0  # characters past the buffer start already in the tail
        self._line_marks = ""  # the current line's last released characters, not space
        self._last_marks = ""  # the same for the last line that was not blank
        self.removed = 0

    def feed(self, text: str) -> str:
        self._buf += text
        return self._run(final=False)

    def flush(self) -> str:
        return self._run(final=True)

    def _run(self, final: bool) -> str:
        out: list[str] = []
        buf, i = self._buf, 0
        while i < len(buf):
            if self._money:
                step = self._money_step(buf, i, out, final)
            elif self._holding:
                step = self._held_step(buf, i, out, final)
            else:
                step = self._plain_step(buf, i, out, final)
            if step is None:  # needs more text
                break
            i = step
        self._buf = buf[i:]
        return "".join(out)

    # Each step consumes text or changes state, and returns the new position, or None
    # when it can't go on without more text.

    def _plain_step(self, buf: str, i: int, out: list[str], final: bool) -> int | None:
        """Outside money, nothing held: release text up to a line's first number."""
        if self._at_line_start and self._fresh_line:
            heading = _is_heading(buf, i, final)
            if heading is None:
                return None
            self._fresh_line = False
            self._heading_level = _heading_level(buf, i) if heading else 0
            self._tail = ""
        newline = buf.find("\n", i)
        end = newline + 1 if newline >= 0 else len(buf)
        line = buf[i:end]
        if _mentions_money(self._tail, line, final or newline >= 0):
            return self._into_money(i)
        digit = _DIGIT.search(line)
        if digit is None:
            if not final and newline < 0 and self._at_line_start and _INDENT.fullmatch(line):
                return None  # indentation that may come before list numbering
            out.append(line)
            self._released(line)
            return end
        # Hold from the first number until the block ends or mentions money. Hold from
        # the line start if only list-marker indentation comes before the number.
        start = digit.start()
        if self._at_line_start and _INDENT.fullmatch(line, 0, start):
            start = 0
        examined = _tail(self._tail + line)
        if start:
            out.append(line[:start])
            self._released(line[:start])
        self._holding = True
        self._checked = len(line) - start
        self._tail = "" if newline >= 0 else examined
        return i + start

    def _held_step(self, buf: str, i: int, out: list[str], final: bool) -> int | None:
        """Outside money, holding a block: wait for its end, money or the bound."""
        pos = i + self._checked
        while True:
            if buf[pos - 1] == "\n" and pos < len(buf):
                kind = _line_kind(buf, pos, final)
                if kind is None:
                    break
                if kind != "other":
                    return self._end_block(buf, i, pos, out)
                self._heading_level = 0
            if pos >= len(buf):
                break
            newline = buf.find("\n", pos)
            end = newline + 1 if newline >= 0 else len(buf)
            if _mentions_money(self._tail, buf[pos:end], final or newline >= 0):
                return self._into_money(i, ahead=pos - i)
            self._tail = "" if newline >= 0 else _tail(self._tail + buf[pos:end])
            pos = end
            if newline < 0:
                break
        if final:
            if _mentions_money(self._tail, "", complete=True):  # a word left at the very end
                return self._into_money(i, ahead=pos - i)
            return self._end_block(buf, i, len(buf), out)
        # The block can end no earlier than the line start at `pos`, or else the next one.
        earliest = pos if buf[pos - 1] == "\n" else len(buf) + 1
        if earliest - i > _MAX_BLOCK_HOLD:
            return self._into_money(i, mentioned=False, ahead=pos - i)  # fail closed
        self._checked = pos - i
        return None

    def _end_block(self, buf: str, i: int, end: int, out: list[str]) -> int:
        """The held block ends at `end` without mentioning money."""
        if end - i > _MAX_BLOCK_HOLD:
            return self._into_money(i, mentioned=False, ahead=end - i)  # fail closed
        out.append(buf[i:end])
        self._holding = False
        self._released(buf[i:end])
        return end

    def _into_money(self, i: int, mentioned: bool = True, ahead: int = 0) -> int:
        """Remove numbers from position `i`: money is mentioned, or a block is too long.

        A heading that mentions money covers its whole section. Any other block covers
        itself, and also the next block if it ends with a colon; that holds for a block
        that is too long too (failing closed). `ahead` characters from `i` were already
        examined.
        """
        self._holding = False
        self._money = True
        self._section_level = self._heading_level if mentioned else 0
        self._ahead = ahead
        return i

    def _money_step(self, buf: str, i: int, out: list[str], final: bool) -> int | None:
        """In money context: replace numbers, line by line, to the block's or section's end."""
        if self._at_line_start and self._fresh_line:
            kind = _line_kind(buf, i, final)
            if kind is None:
                return None
            if kind == "heading":
                level = _heading_level(buf, i)
                if not self._section_level or level <= self._section_level:
                    self._money = False  # a new section: the plain step takes the line
                    self._section_level = 0
                    return i
                self._heading_level = level  # a sub-heading: still in the money section
            else:
                self._heading_level = 0
            self._fresh_line = False
            if kind == "blank" and not self._section_level and not _introduces(self._last_marks):
                self._money = False  # the block ended, and didn't introduce the next one
            return i
        newline = buf.find("\n", i)
        line_end = newline + 1 if newline >= 0 else len(buf)
        if (
            self._heading_level
            and not self._section_level
            and _mentions_money(
                self._tail, buf[min(i + self._ahead, line_end) : line_end], final or newline >= 0
            )
        ):
            self._section_level = self._heading_level  # a too-long heading block mentions money
        if newline >= 0 or final:
            end = line_end
        else:
            end = _number_tail(buf, i)
            if self._at_line_start and _LINE_PREFIX.fullmatch(buf, i):
                end = i  # the line may start with list numbering
            if end == i:
                return None
        clean, removed = _scrub(buf[i:end], self._at_line_start, self._keep)
        self.removed += removed
        out.append(clean)
        self._released(buf[i:end])
        return end

    def _released(self, text: str) -> None:
        """Track where released (never empty) text leaves the current line."""
        *ended, rest = text.split("\n")
        for line in ended:
            self._last_marks = _marks(self._line_marks + line) or self._last_marks
            self._line_marks = ""
        self._line_marks = _marks(self._line_marks + rest)
        skip = min(self._ahead, len(text))  # already in the tail
        self._ahead -= skip
        if text.endswith("\n"):
            self._at_line_start = True
            self._fresh_line = True
            self._tail = ""
            self._ahead = 0
        else:
            self._at_line_start = False
            self._tail = _tail(self._tail + text[skip:])


def _number_tail(text: str, start: int) -> int:
    """Start of a trailing number in `text[start:]` that more text could extend."""
    end = len(text)
    limit = max(start, end - _MAX_NUMBER_HOLD)
    i = end
    if end - start >= 2 and text[-1] in _SEPARATORS and text[-2].isdecimal():
        i -= 1  # "1," or "12." may continue as "1,200" or "12.5"
    while i > limit:
        char = text[i - 1]
        if char.isdecimal():  # the characters `\d` matches
            i -= 1
        elif (
            char in _SEPARATORS
            and i - 2 >= start
            and text[i - 2].isdecimal()
            and i < end
            and text[i].isdecimal()
        ):
            i -= 1  # a separator between two digits, inside the number
        else:
            break
    if i == limit > start:
        return end  # longer than the hold: release it now, replaced as one part
    return i if i < end and text[i:end].strip(_SEPARATORS) else end
