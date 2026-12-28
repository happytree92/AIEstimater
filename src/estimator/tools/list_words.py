"""Which words of the owner save, use or forget a job list, and its name in them (ADR-0048).

Pure. The AI decides when to call a tool and quotes the words. This code reads the whole message,
so that nothing gets lost that says no. It is closed: a question, any "don't", "not" or "never",
a condition, or words that it doesn't know do nothing. Then the owner says it again, which costs
one more message.
"""

import re
import unicodedata
from typing import Literal, NamedTuple

type Action = Literal["save", "use", "forget"]


class Command(NamedTuple):
    name: str  # as the owner wrote it, without the "my". "list" alone is no name
    # What follows it, such as "for the Camaro". To forget a list, all else that the message says.
    about: str


_DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"))
_APOSTROPHES = str.maketrans(dict.fromkeys("\u2018\u2019\u02bc\u02b9\u2032\u00b4`\uff07", "'"))
_QUOTES = str.maketrans(dict.fromkeys("\u201c\u201d\u201e\u00ab\u00bb", '"'))

_NO = re.compile(
    r"n't\b|\b(?:not|never|nor|neither|cannot|donot"
    r"|(?:do|does|did|wo|ca|should|would|could|is|are|was|have|has|had)nt"
    r"|no (?:need|way|longer))\b",
    re.I,
)
# Said before the words, or after them in the same sentence.
_IF = re.compile(
    r"\b(?:if|unless|until|till?|when|once|whether|maybe|perhaps|might|or|should|shall"
    r"|right(?! (?:now|away)\b))\b",
    re.I,
)
# Said after the words, they may take them back.
_BACK = re.compile(
    r"\b(?:no(?! (?:rush|hurry)\b)|nope|nah|wait|cancel|scratch|hold (?:on|off)|undo|stop|nvm"
    r"|nevermind|changed my mind|kidding|actually)\b",
    re.I,
)

# What may stand before the verb. Anything else, such as "should I" or "he said", is no command.
_SO = r"(?:(?:and|then|but|so)\b|(?:^|[.,;!])(?!\d))"
_POLITE = (
    r"(?:ok|okay|yes|yep|yeah|yup|sure|great|good|perfect|nice|thanks|thank you|please|pls|now|just"
    r"|also|and|then|so|next|all ?right|hey|hi|done|that's it|(?:looks|sounds|all) good"
    r"|go ahead(?: and)?|i(?: want|'d like| would like) to|i wanna|let's|let us|you can)\b"
)
_LEAD = rf"{_SO}[ ,\"]{{0,3}}(?:{_POLITE}[ ,]{{1,3}}){{0,6}}"
_MY = r"(?:(?:my|our|the|a|an|this|that|new) ){0,3}"
# These say that it is about something else: "use the camshaft from my cam list".
_NO_NAME = r"(?:lists?|about|as|for|from|in|into|my|of|off|on|onto|to|with)"
_WORD = r"[\w$'&/+#-]{1,30}(?:[.,][\w$'&/+#-]{1,30}){0,3}"
_NAME = rf"(?P<name>(?:(?!{_NO_NAME} ){_WORD} ){{0,6}}list)\b(?! ?prices?\b|['-]\w)"
_IT = r"(?:this|it|that|these|those|all|quote|estimate|parts?|lines?|list|of|the|my)"
_VERBS: dict[Action, str] = {
    "save": rf"(?:(?:save|keep|store)(?: {_IT}){{0,4}} as|(?:update|save)) ",
    "use": r"(?:use|apply|add|load|put|go with|start (?:with|from)|pull up) ",
    "forget": r"(?:forget|delete|erase) ",
}
# Up to the end of the sentence, and over "6.2L" and a new sentence that only says for which one.
_ABOUT = r"(?P<about>(?:[^.;!]|\.(?=\d)|[.;!](?= *(?:for|from) the\b)){0,200})"
_COMMANDS = {
    action: re.compile(
        rf"{_LEAD}(?P<verb>{verb}){_MY}\"?{_MY}{_NAME}(?=\"?{_ABOUT})",
        re.I,
    )
    for action, verb in _VERBS.items()
}
# "Can you save this as my cam list?" asks for it, if the message says nothing else. "Can you
# forget it?" may be a real question.
_THANKS = r"(?:please|pls|thanks|thank you|now|for me|[ ,.;!\"])*"
_REQUESTS = {
    action: re.compile(
        rf"^(?:{_POLITE}[ ,.;!]{{1,3}}){{0,4}}(?:can|could) you (?:(?:please|pls|just|also|now) )?"
        rf"(?P<verb>{_VERBS[action]}){_MY}\"?{_MY}{_NAME}\"?(?P<about>){_THANKS}(?:\?{_THANKS})?$",
        re.I,
    )
    for action in ("save", "use")
}
# "Forget my cam list for this one" is about this quote.
_THIS_TIME = re.compile(
    r"\b(?:now|today|once|here|(?:this|that) (?:one|job|time|quote|estimate|car|truck|vehicle)"
    r"|(?:the|this|that) (?:quote|estimate|job))\b",
    re.I,
)
# The shop has these already, and they are no job lists.
_NO_NAMES = re.compile(r"(?:(?:the|shop|shop's) )?(?:parts?|prices?|job|to-?do|this|it) list", re.I)


def plain(text: str) -> str:
    """The text with ordinary signs and spaces, still in the owner's capitals."""
    text = unicodedata.normalize("NFKC", text.translate(_APOSTROPHES)).translate(_DASHES)
    text = "".join(c for c in text if c in "\n\t\r" or unicodedata.category(c) not in ("Cf", "Cc"))
    text = text.translate(_QUOTES)
    # A new line is a new statement.
    return " ; ".join(line for line in map(" ".join, map(str.split, text.splitlines())) if line)


def read(action: Action, message: str, quoted: str) -> Command | None:
    """What the owner's latest message says to do with a list, or None if it doesn't say that.

    `quoted` are the words that the AI took from the message. They only choose the command.
    """
    said, words = plain(message), plain(quoted).strip(' .,;!?"')
    if not words or _NO.search(said):
        return None
    request = _REQUESTS[action].match(said) if action != "forget" else None
    if "?" in said and request is None:
        return None
    if len(said) > 1 and said[0] == said[-1] == '"' and '"' not in said[1:-1]:
        said = said[1:-1]
    spots = [found.span() for found in re.finditer(re.escape(words), said, re.I)]
    every = [request] if request else list(_COMMANDS[action].finditer(said))
    chosen = [
        found
        for found in every
        if any(a < found.end("name") and found.start("verb") < b for a, b in spots[:20])
    ]
    if len(chosen) != 1:
        return None  # with two of them it is not clear which one they mean
    (found,) = chosen
    before = re.split(r"[.;!](?!\d)", said[: found.start("verb")])[-1]
    others = [other.start() for other in every if other.start() >= found.end("name")]
    until = min([found.end("about"), *others])  # the next command says nothing about this one
    about = said[found.end("name") : until].strip(' ,"')
    if action == "forget":
        about = " ".join(
            part.strip(' .,;!"') for part in (said[: found.start()], said[found.end("name") :])
        ).strip()
    if _IF.search(before) or _IF.search(about) or _BACK.search(said, found.end("name")):
        return None
    if action == "forget" and _THIS_TIME.search(about):
        return None
    name = found["name"]
    if _NO_NAMES.fullmatch(name):
        if action != "save":
            return None
        name = "list"
    return Command(name, about)
