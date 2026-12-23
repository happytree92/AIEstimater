"""Whether the owner's words can be a yes to what the chat showed (ADR-0044).

The model decides what a reply is about and quotes the words. This code refuses only what
clearly isn't a yes: words that aren't in the latest message, a no, a question, or a yes that
takes a part back. After a refusal the quote is shown again, and the next yes counts.
"""

import re

# What stands between two clauses. A point or comma inside a number, such as 2.5, does not.
_BREAK = re.compile(r"[;!?\n()\u2014]|[.,:](?!\d)|\s[-\u2013]\s|\bbut\b")
_SENTENCE = {".", ";", "!", "?", "\n"}  # these marks end the sentence too
_NO = re.compile(r"\b(?:no|nope|nah|not|never|cannot|wrong|wait|hold on|hang on|\w+n't)\b")
_ALL_WELL = re.compile(
    r"\bno (?:more |other |further )?(?:changes?|problems?|issues?|questions?|complaints?)\b"
)
_ASKS = re.compile(
    r"(?:(?:ok|okay|so|and|but|hey|well|yes|yeah) )?(?:(?:what|why|how|when|where|which|who)\b"
    r"|(?:is|are|does|was) (?:it|that|this|there|the|they|these|those|he|she|your|my)\b"
    r"|(?:do|did|can|will|should|would|could) (?:you|i|we|they|he|she)\b"
    r"|(?:did|can|will|should|would|could) (?:it|that|this|the)\b)"
)
_TAG = re.compile(r"(?:is that |are you )?(?:right|correct|ok|okay|yes|no|huh|sure|or not)")
# With these, a yes covers only a part of the quote, or waits for something.
_PART = re.compile(r"\b(?:only|except|unless|until|if|once|other than|apart from|aside from)\b")


def _plain(text: str) -> str:
    lines = text.casefold().replace("\u2019", "'").splitlines()
    return "\n".join(" ".join(line.split()) for line in lines)


def _refuses(text: str) -> bool:
    return bool(_NO.search(_ALL_WELL.sub("", text)))


def _taken_back(clauses: list[str], behind: list[str], last: int) -> bool:
    """Whether the sentence, or a "But..." right after it, limits the yes that ends at `last`."""
    for index, clause in enumerate(clauses):
        if index > last:
            new_sentence = behind[index - 1] in _SENTENCE
            if new_sentence and clause and not clause.startswith("except"):
                return False
            if behind[index - 1] == "but" or _refuses(clause):
                return True
        if _PART.search(clause):
            return True
    return False


def doubt(words: str, message: str, *, whole: bool) -> str | None:
    """Why these words of the latest message are no plain yes, or None if they can be one.

    `whole` means a yes to the whole quote. Then the rest of the sentence counts too.
    """
    said, quoted = _plain(message), _plain(words).strip(" .,;:!?\"'\n")
    found = list(re.finditer(rf"(?<!\w){re.escape(quoted)}(?!\w)", said)) if quoted else []
    if not found:
        return "The user did not write those words in the latest message."
    marks = list(_BREAK.finditer(said))
    starts = [0, *(mark.end() for mark in marks)]
    ends = [*(mark.start() for mark in marks), len(said)]
    clauses = [said[a:b].strip() for a, b in zip(starts, ends, strict=True)] + [""]
    behind = [*(mark[0] for mark in marks), "", ""]  # the mark behind each clause
    for match in found:
        first = sum(start <= match.start() for start in starts) - 1
        last = sum(start < match.end() for start in starts) - 1
        ours = clauses[first : last + 1]
        tag = behind[last + 1] == "?" and _TAG.fullmatch(clauses[last + 1])
        if "?" in behind[first : last + 1] or tag or any(map(_ASKS.match, ours)):
            return "That is a question, not a yes."
        if any(map(_refuses, ours)):
            return "The user did not say yes."
        if whole and _taken_back(clauses[first:], behind[first:], last - first):
            return "The user said yes to a part, or with a condition."
    return None
