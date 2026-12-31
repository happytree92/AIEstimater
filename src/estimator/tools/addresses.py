"""Take every web address out of the AI's own text (ADR-0047).

The chat window loads an image and links an address by itself. A page that the AI read could make
it write one that carries the customer's name away, or that looks like the shop's own link. So no
address of the AI's survives: only the blocks that code writes hold links. The words of a link stay.
"""

import html
import re
import unicodedata

LEFT_OUT = "(link left out)"

_ROUNDS = 8  # what one pass uncovers, the next one takes out
_ASCII = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}  # full-width letters
_FENCE = re.compile(r"^([ \t>]*(?:[-*+]|\d+[.)])?[ \t]*(?:`{3,}|~{3,}))[^\n`]*$", re.M)
_ESCAPED = re.compile(r"(?<!\\)\\++(?=[:/.@<>()\[\]!&#;])")
# "<new>" in the name of a part is no tag. Without anything in it, the window shows nothing of it.
_WORD = "all|front|left|lower|new|old|optional|or|part|rear|right|size|upper|used"
_TAG = re.compile(rf"<(?!(?:{_WORD})>)[a-z/!?@#$|][^<>]*>", re.I)
_BARE_TAG = re.compile(r"<[a-z][a-z0-9+.-]*:[^<>\s]*>", re.I)  # <https://example.com>
_ENDS = r"[^\s<>\"`|]*[^\s<>\"`|.,;:!?)\]}'*_~]"
_TOP = (
    "com|net|org|info|biz|io|co|us|ca|uk|eu|de|ru|cn|xyz|ai|app|dev|site|online|shop|store|zip"
    "|example|test"
)
# A bare "Ford.com" stays, because the window makes no link of it.
_ADDRESS = re.compile(
    r"(?<![a-z0-9+.-])[a-z0-9+.-]++:(?=/)" + _ENDS + r"/*"  # https://x, and any other scheme
    r"|(?<![a-z])(?:javascript|vbscript|data|mailto|tel|sms|file|blob|ftp|https?):" + _ENDS + "|"
    r"(?<!/)//" + _ENDS + "|"
    r"www\d?\." + _ENDS + "|"  # also inside of a word, where the window links it too
    r"[\w.+-]{1,64}@(?:[\w-]{1,63}\.)+[a-z]{2,24}|"
    r"(?<![a-z0-9.-])(?!\d*(?:ft|in|cu|sq|lb|kg|n)\.(?:lbs?|ft|in|oz|m|cm)/)"  # 90 ft.lbs/bolt
    r"[.-]*+(?:[a-z0-9-]++\.)+"
    rf"(?:[a-z][a-z-]{{1,23}}(?::\d+)?/{_ENDS}|(?:{_TOP})(?![a-z0-9-])[/?#:](?:{_ENDS})?)",
    re.I,
)
# One level of brackets inside the address is enough. The rest is broken up below.
_LINK = re.compile(r"!?\[([^\[\]]*)\]\((?:[^()]++|\([^()]*+\)){0,20}+\)")
_NOTE = re.compile(r"!?\[([^\[\]]*)\][ ]?\[[^\[\]\n]*\]")


def _once(text: str) -> str:
    text = html.unescape(text).translate(_ASCII)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = _ESCAPED.sub("", text)
    text = _FENCE.sub(r"\1", text)  # the chat window may run a block that says it is HTML
    for _ in range(3):  # an image inside a link
        text = _LINK.sub(r"\1", text)
    text = _BARE_TAG.sub(LEFT_OUT, text)
    text = _ADDRESS.sub(LEFT_OUT, _TAG.sub("", text))
    text = _NOTE.sub(r"\1", text)
    # Whatever is left of a link, an image or a tag is only text.
    text = re.sub(r"\](?=[(\[:])", "] ", text).replace("![", "! [")
    return re.sub(rf"<(?!(?:{_WORD})>)(?=[a-z/!?@#$|])", "< ", text, flags=re.I)


def without_addresses(text: str, *, instead: str = LEFT_OUT) -> str:
    """The text without links, images, addresses and HTML. `instead` stands where one was bare."""
    for _ in range(_ROUNDS):
        before, text = text, _once(text)
        if text == before:
            break
    else:  # nobody writes like this by accident
        text = re.sub(r"[\[\]<>&\\@/:.]+", " ", text)
    if instead != LEFT_OUT:
        text = text.replace(LEFT_OUT, instead)
    return text
