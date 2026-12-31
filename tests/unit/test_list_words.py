"""Which words of the owner save, use or forget a job list (ADR-0048). Invented messages only.

Closed: whatever this code doesn't know does nothing, and the owner says it again.
"""

import time

import pytest

from estimator.tools.list_words import Action, Command, read

CAM = Command("cam list", "")


@pytest.mark.parametrize(
    "message",
    [
        "Save this as my cam list",
        "save this as my cam list.",
        "SAVE THIS AS MY CAM LIST!",
        "Save it as the cam list",
        "save as cam list",
        "Please save this quote as my cam list",
        "Save these parts as my new cam list",
        "Save this parts list as my cam list, thanks",
        "Splendid, that is the lot. Save this as my cam list",
        "No lifters after all, and save this as my cam list",
        "ok go ahead and save this as my cam list please",
        "I'd like to save this as my cam list",
        "I\u2019d like to save this as my cam list",
        "looks good save this as my cam list",
        "Update my cam list",
        "Looks good\nsave this as my cam list\nthanks",
        "\u201cSave this as my cam list\u201d",
        "Save  this as my   cam list",
        'Save this as "cam list"',
        "Save this as \u201cmy cam list\u201d, thanks",
        "Save this as my cam list. No rush",
        "Can you save this as my cam list?",
        "ok, could you please save this as my cam list? Thanks",
        "can you save this as my cam list",
    ],
)
def test_it_saves(message: str) -> None:
    found = read("save", message, message)
    assert found is not None
    assert found.name.casefold() == "cam list"


@pytest.mark.parametrize("message", ["Use my cam list", "ok, use the cam list", "Load my cam list"])
def test_it_uses(message: str) -> None:
    assert read("use", message, message) == CAM


@pytest.mark.parametrize("message", ["Forget my cam list", "please delete the cam list."])
def test_it_forgets(message: str) -> None:
    assert read("forget", message, message) == CAM


VERBS: list[tuple[Action, str]] = [
    ("save", "save this as my cam list"),
    ("use", "use my cam list"),
    ("forget", "forget my cam list"),
]


@pytest.mark.parametrize(("action", "words"), VERBS)
@pytest.mark.parametrize(
    "message",
    [
        "Don't {}",
        "Don\u2019t {}",
        "Don\u02bct {}",
        "Don`t {}",
        "Do\u200bn't {}",
        "dont {}",
        "Do not {}",
        "Never {}",
        "You can't {}",
        "I would never. {}",
        "{}. Not!",
        "{}?",
        "{} ?",
        "{}\uff1f",
        "Should I {}",
        "should i {}",
        "Did you {}",
        "What if I {}",
        "ok should I {}",
        "{}, or",
        "{}, right",
        "{}, should I",
        "If he agrees, {}",
        "{} if he agrees",
        "Maybe {}",
        "He said {}",
        "You said: {}",
        "I typed \u201c{}\u201d",
        "> {}",
        "{}. No wait",
        "{}... actually no",
        "{} - scratch that",
        "{} nevermind",
    ],
)
def test_a_no_a_question_or_a_doubt_does_nothing(action: Action, words: str, message: str) -> None:
    said = message.format(words)
    assert read(action, said, said) is None
    assert read(action, said, words) is None, "also if the AI leaves the rest out"


@pytest.mark.parametrize(
    "message",
    [
        "Did you save this as my cam list?",
        "Would you save this as my cam list?",
        "Can I save this as my cam list?",
        "Can you save this as my cam list later?",
        "Can you save this as my cam list or not?",
        "Can you save this as my cam list? Or is it too long?",
        "Can you save this as my cam list? What does that do?",
        "Can you save this as my cam list. It has the wrong seals",
        "What happens if you save this as my cam list?",
        "Nice. How can you save this as my cam list?",
        "Can't you save this as my cam list?",
        "did you save it?",
    ],
)
def test_a_real_question_saves_nothing(message: str) -> None:
    assert read("save", message, message) is None
    assert read("save", message, "save this as my cam list") is None


def test_can_you_forget_it_is_still_a_question() -> None:
    for message in ("Can you forget my cam list?", "can you forget my cam list"):
        assert read("forget", message, message) is None
    assert read("use", "Can you use my cam list?", "use my cam list") == CAM


@pytest.mark.parametrize(
    ("message", "about"),
    [
        ("Delete the cam list parts", "parts"),
        ("Forget the cam list. I'll type the parts myself", "I'll type the parts myself"),
        ("I'll type the parts. Forget the cam list", "I'll type the parts"),
        ("Forget my cam list for the 6.2L Camaro", "for the 6.2L Camaro"),
    ],
)
def test_all_that_is_said_beside_forget_is_passed_on(message: str, about: str) -> None:
    assert read("forget", message, "forget the cam list") == Command("cam list", about) or read(
        "forget", message, message
    ) == Command("cam list", about)


def test_dont_forget_forgets_nothing() -> None:
    for message in (
        "Don't forget my cam list",
        "dont forget my cam list",
        "never forget my cam list",
    ):
        assert read("forget", message, "forget my cam list") is None


@pytest.mark.parametrize(
    "message",
    [
        "Looks good",
        "Save this",
        "Save this as a draft",
        "Save this as my cam quote",
        "Add lifters to my cam list",
        "Saving this as my cam list",
        "",
    ],
)
def test_other_words_save_nothing(message: str) -> None:
    assert read("save", message, message) is None


@pytest.mark.parametrize(
    "message",
    [
        "Use my cam list price",
        "Use the cam list prices",
        "Use cam listing",
        "Use my price list",
        "use the parts list",
        "Save this as my cam list",
        "Use the camshaft from my cam list",
        "Use the lifters. My cam list",
        "Forget about my cam list",
    ],
)
def test_other_words_use_nothing(message: str) -> None:
    assert read("use", message, message) is None


@pytest.mark.parametrize(
    "message",
    [
        "Forget my cam list for now",
        "Forget my cam list for this one",
        "Forget my cam list on this quote",
        "Delete the cam list from this quote",
        "Forget my cam list today",
    ],
)
def test_leaving_it_out_this_time_is_not_forgetting_it(message: str) -> None:
    assert read("forget", message, message) is None


def test_the_quoted_words_must_be_in_the_message() -> None:
    message = "Save this as my cam list"
    assert read("save", message, "save THIS as my cam list.")
    assert read("save", message, "as my cam list"), "a part of them is enough"
    for quoted in ("", " ", ".", "Save this as my header list", "Save my cam list"):
        assert read("save", message, quoted) is None, quoted
    assert read("save", "No lifters after all", message) is None


def test_one_action_at_a_time() -> None:
    message = "Use my cam list and use my header list. Save this as my big list"
    assert read("use", message, "use my header list") == Command("header list", "")
    assert read("use", message, "Use my cam list") == CAM
    assert read("use", message, message) is None, "which of the two is not clear"
    saved = read("save", message, "Save this as my big list")
    assert saved == Command("big list", "")
    assert read("save", message, "use my cam list") is None


@pytest.mark.parametrize(
    ("message", "name", "about"),
    [
        ("Use my cam list for the Camaro", "cam list", "for the Camaro"),
        ("Use my cam list for the 6.2L Camaro. Thanks", "cam list", "for the 6.2L Camaro"),
        ("Use my Camaro cam list", "Camaro cam list", ""),
        ("Use my 5.3 cam list. Thanks", "5.3 cam list", ""),
        ("Use my cam and lifter list", "cam and lifter list", ""),
        ("Use my list", "list", ""),
    ],
)
def test_the_name_and_what_is_said_about_it(message: str, name: str, about: str) -> None:
    assert read("use", message, message) == Command(name, about)


@pytest.mark.parametrize(
    ("message", "name"),
    [
        ("Save this as my LS Cam List", "LS Cam List"),
        ("Save this as my budget cam list for next time", "budget cam list"),
        # What may not be in a name is refused where the list is checked, never cut out of it.
        ("Save this as my $4,215 cam list", "$4,215 cam list"),
        ("Save this as Quillax's cam list", "Quillax's cam list"),
        ("Save this as my list", "list"),
        ("Save this as my parts list", "list"),
    ],
)
def test_the_name_is_the_owners(message: str, name: str) -> None:
    found = read("save", message, message)
    assert found is not None
    assert found.name == name


def test_a_long_name_is_none() -> None:
    message = f"Save this as my {'very ' * 20}long list"
    assert read("save", message, message) is None


@pytest.mark.parametrize(
    "piece",
    [
        "ok, ",
        "ok ",
        "save this as my ",
        "use my cam list, ",
        "and ",
        ",",
        " ",
        "a's ",
        "please ",
        "? ",
        "for the ",
        ". for the ",
        "6.2 ",
    ],
)
def test_a_long_message_takes_no_time(piece: str) -> None:
    message = piece * (100_000 // len(piece))
    for action, words in VERBS:
        for text in (message, f"can you {words} {message}x", f"{words} {message}", message + words):
            start = time.perf_counter()
            read(action, text, words)
            assert time.perf_counter() - start < 1, (action, text[:60])
