"""The suggested replies under a chat message. Code owns the list, the model only picks.

A click sends the suggestion as the shop owner's own message, so each one must be something
the chat's tools do. None holds a price, hours or a quantity, none accepts a quote, and none can
take a price off a line.
"""

import json
import re

# The model reads the same list in prompts/estimator-tasks.v2.md, word for word.
SUGGESTED_REPLIES = (
    "Show me the quote",
    "What is still missing from the quote?",
    "What did similar jobs need that is not on this quote?",
    "How many labor hours did similar jobs take?",
    "Look for these parts in my parts list",
    "Add the fluids and small parts this job needs",
    "Add the card fee",
    "Start a separate quote for another car",
)
_DEFAULTS = SUGGESTED_REPLIES[:3]
_MOST = 5  # Open WebUI asks for three to five
_CHAT = re.compile(r"<chat_history>.*</chat_history>", re.S)


def _plain(reply: str) -> str:
    return " ".join(re.findall(r"\w+", reply.casefold()))


_KNOWN = {_plain(reply): reply for reply in SUGGESTED_REPLIES}


def only_known_replies(answer: str, request: str) -> str:
    """The text to send for `answer`, the model's finished answer to `request`.

    Open WebUI asks for titles, tags and suggested replies in the same way. Only its
    instructions for suggested replies name the key it reads them from, `follow_ups`. The
    chat inside the request is left out of that check, because anyone can type that word.
    """
    if "follow_ups" not in _CHAT.sub("", request):
        return answer
    try:
        picked = json.loads(answer[answer.find("{") : answer.rfind("}") + 1])["follow_ups"]
    except ValueError, KeyError:
        picked = None
    if picked == []:
        return json.dumps({"follow_ups": []})  # nothing fits, such as before there is a quote
    replies = picked if isinstance(picked, list) else []
    words = dict.fromkeys(_plain(reply) for reply in replies if isinstance(reply, str))
    known = [_KNOWN[reply] for reply in words if reply in _KNOWN]
    return json.dumps({"follow_ups": known[:_MOST] or list(_DEFAULTS)})
