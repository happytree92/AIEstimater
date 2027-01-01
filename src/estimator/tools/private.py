"""Keep who the customer is away from the AI company (ADR-0051). No I/O.

The app finds a name in the owner's words, puts it on the quote itself, and sends NAME in its
place. It knows a name by where it stands ("customer: …", "for …", "…'s Mustang"), by a common first
name, or because it is already on a quote. So an unusual name in an unusual place can still pass.
"""

import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from estimator.tools.shop_words import MAKES, MODELS, SMALL_WORDS, TRADE_WORDS

# They stand in the owner's message, so they hold no digit that could pass for a price.
NAME, PHONE, EMAIL, VIN, ADDRESS = "[name]", "[phone]", "[email]", "[VIN]", "[address]"

_FIRST_WORDS = """
    aaron abby abigail adam adrian aidan alan albert alejandro alex alexander alexis alfred ali
    alice alicia alison allan allen allison alyssa amanda amber amy ana andre andrea andres
    andrew andy angel angela angelo anita ann anna anne annie anthony antonio ariel arthur
    ashley austin barbara barry beatrice becky ben benjamin bernard beth betty beverly billy
    blake bob bobby brad bradley brandon brandy brenda brendan brent brett brian brianna
    brittany brooke bruce bryan bryce caleb calvin cameron carl carla carlos carmen caroline
    carolyn carrie casey catherine cathy cesar chad charlene charles charlie charlotte chelsea
    cheryl chris christian christina christine christopher cindy claire clara clarence claudia
    clayton clint clinton cody colin colleen connie connor corey cory courtney craig crystal
    curtis cynthia daisy dale damon dan dana daniel danielle danny darlene darrell darren dave
    david dawn debbie deborah debra denise dennis derek derrick desiree destiny devin diana
    diane diego dolores dominic don donald donna doris dorothy doug douglas duane dustin dwayne
    dwight dylan eddie edgar eduardo edward edwin eileen elaine eleanor elena eli elijah
    elizabeth ellen emily emma enrique eric erica erik erika erin ernest esther ethan eugene eva
    evan evelyn felicia felipe fernando florence frances francis francisco fred freddie gabriel
    gabriela garrett gary gavin george gerald geraldine gilbert gina gladys glenn gloria gordon
    grace greg gregory guillermo gustavo hannah harold harry harvey heather hector heidi helen
    henry herbert herman holly howard ian ignacio irene isaac isabel isabella isaiah ivan jackie
    jackson jacob jacqueline jaime jake james jamie jan jane janet janice jared jasmine jason
    javier jay jean jeff jeffrey jen jenna jennifer jenny jeremiah jeremy jerome jerry jesse
    jessica jesus jill jim jimmy joan joann joanna joanne joe joel joey john johnny jon jonathan
    jordan jorge jose joseph joshua joyce juan juanita judith judy julia julian julie julio
    justin karen karl karla kate katherine kathleen kathryn kathy katie katrina kayla keith
    kelly kelsey ken kendra kenneth kenny kevin kim kimberly kirk kristen kristin kristina
    kristy kurt kyle lance larry laura lauren laurie lawrence leah lee leo leon leonard leroy
    leslie lester lewis liam lillian linda lindsay lindsey lisa lloyd logan lois loretta lori
    lorraine louis louise lucas lucy luis luke lydia lynn mackenzie madison manuel marc marcia
    marco marcos marcus margaret maria mariah marie marilyn mario marisa marissa marjorie
    marlene martha martin marvin mary mason mateo matt matthew maureen maurice megan melanie
    melinda melissa melvin meredith michael michele michelle miguel mike mildred mitchell molly
    monica morgan nancy naomi natalie natasha nathan nathaniel nicholas nick nicole nina noah
    noel nora norma norman olivia omar oscar owen pablo paige pamela patricia patrick patty paul
    paula pedro peggy perry pete peter phil philip phillip phyllis priscilla rachel ralph ramon
    randall randy raul ray raymond rebecca regina renee ricardo richard rick ricky rita robert
    roberta roberto robin rodney roger roland ron ronald ronnie rosa rosemary ross roy ruben
    ruby russell ruth ryan sabrina salvador sam samantha samuel sandra sara sarah scott sean
    sergio seth shane shannon sharon shaun shawn sheila shelly sherri sherry shirley sierra
    sonia sophia spencer stacey stacy stanley stephanie stephen steve steven stuart susan
    suzanne sylvia tabitha tamara tammy tanya tara taylor ted teresa terrance terrence terri
    terry theodore theresa thomas tiffany tim timothy tina todd tom tommy toni tony tonya tracey
    traci tracy travis trevor tristan troy tyler valerie vanessa vera vernon veronica vicki
    vickie victor vincent virginia vivian walter wanda warren wayne wendy wesley whitney william
    willie yolanda yvette yvonne zachary zack"""
_FIRST = frozenset(_FIRST_WORDS.split()) - {"sierra", "jordan", "jimmy", "virginia", "florence"}
# First names that are also ordinary words here: "bill him", "mark it up", "jack it up". Only
# the whole name, or one where a name has to stand, counts.
_ALSO_TEXT = """
    ace april art august baker banks best bill bishop black bolt brooks brown buddy bush butler
    carter case cash chase chuck church cliff cook cooper dash dawn dean don drew dusty earl
    field fields ford frank gene good grace grant gray green grey guy hardy hill hood hunter
    iris ivy jack jan june king lane little long major mark marshall mason max may miles miller
    neil noble north page parker pat penny pierce pipe pope porter power powers price reed rich
    rivers rob rod rose rusty sandy sharp short skip small smith steel sterling stone strong sue
    swift taylor turner walker ward wells west white will wood woods young"""
_ALSO_WORDS = frozenset(_ALSO_TEXT.split())
_NO_NAME_WORDS = """
    about acdelco advance afternoon agreed alpine amazon anyone approval approved april around arp
    asked asks august aunt autozone best bilstein borla bosch boss brembo bringing brings
    brother brought btr buddy called calls came cams can carquest castrol clevite client cometic
    comp cost costs could cousin customer dad daughter dealer dealership december declined
    delivery denso did do does dorman driver dropped drops eagle ebay edelbrock eibach estimate
    evening everybody everyone exedy factory february federal fel felpro flow fox free friday
    friend gates gentleman good guy had has have he hello her here hey hi his holley hour hours
    how husband i insurance invoice is it january jegs job july june just kicker king koni kyb
    labor lady later least loctite lucas luk machinist magnaflow mahle manley
    manufacturer march may mechanic melling mobil mom monday monroe month moog mopar morning
    most motorcraft my napa need needs neighbor ngk no nobody not november now october ok okay
    oreilly our over owner paid part parts paying pays pennzoil permatex pickup pioneer please
    price prices purple quote real reference review rockauto ross royal sachs said sale saturday
    says scat september she shop should sister skf somebody someone son speed stock summit
    sunday supplied supplier supplies supplying sure tax tech technician texas thanks that their
    there they thursday timken today tomorrow tonight total tremec trick tuesday uncle under
    valvoline vendor waiting waits want wants warranty was we wednesday week weld what when
    where who why wife will wiseco would year yes yesterday you"""
_NO_NAME = frozenset(_NO_NAME_WORDS.split())
_TRADE = TRADE_WORDS | SMALL_WORDS | {*MAKES.split()} | {*MODELS.split()} | _NO_NAME
_COMPANY = frozenset({"llc", "inc", "co", "corp", "company", "ltd", "and", "&"})
_TITLES = frozenset({"mr", "mrs", "ms", "miss", "dr"})
_LONGEST = 5  # words of a name

_WORD = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")
_LABEL = re.compile(
    r"\b(?:customer|client|owner)(?:['\u2019]?s)?(?: ?name)?(?:['\u2019]s)?"
    r"(?P<sign> ?[:=-]| is| will be|)[ ]*$"
    r"|\bname(?:['\u2019]s)?(?P<sign2> ?[:=]| is|)[ ]*$"
    r"|\b(?:(?P<whose>customer|client|owner) )?(?:call(?:ed)?|named)(?P<sign3>)[ ]*$",
    re.I,
)
_FOR = re.compile(r"\b(?:for|belongs to|belonging to|owned by)[ ]+$", re.I)
_EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,5}")
_VIN = re.compile(r"(?<![\w-])(?=[A-Z]*\d)(?=\d*[A-Z])[A-HJ-NPR-Z\d]{13}\d{4}(?![\w-])", re.I)
_PHONE = re.compile(
    r"(?<![\w.-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|[2-9]\d{2}[ .-])[2-9]\d{2}[ .-]\d{4}(?![\w-])"
    r"|(?P<plain>(?<![\w.$#-])[2-9]\d{2}[2-9]\d{6}(?![\w.-]))"
    r"|(?P<said>\b(?:phone|cell|mobile|tel|telephone|call (?:him|her|them) at"
    r"|number is)\b[ :#.]{0,3})"
    r"\d[\d .()-]{5,16}\d(?![\w-])",
    re.I,
)
_PART = re.compile(r"(?:part|number|no|pn|sku|#)[ .:#]{0,3}$", re.I)
_STREET = re.compile(
    r"(?<![\w$.-])\d{1,6} (?:[NSEW]\.? )?(?:[A-Z][a-z]+|\d{1,3}(?:st|nd|rd|th)) (?:[A-Z][a-z]+ )?"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Court|Ct|Boulevard|Blvd|Highway|Hwy|Way|"
    r"Place|Pl|Circle|Cir|Trail|Trl)\b\.?(?:,? (?:Apt|Unit|Suite) \w{1,5})?"
)


class Found(NamedTuple):
    """A name in the owner's words. `sure` means that they said it is the customer's."""

    name: str
    customer: bool
    sure: bool


class _Word(NamedTuple):
    start: int
    end: int
    text: str  # without 's
    owns: bool

    @property
    def low(self) -> str:
        return self.text.casefold().replace("\u2019", "'")

    @property
    def is_capital(self) -> bool:
        return self.text[0].isupper() and (len(self.text) == 1 or not self.text.isupper())

    @property
    def is_first(self) -> bool:
        """A common first name that is no ordinary word, also "mikes" for "Mike's"."""
        low = self.low
        return low in _FIRST and low not in _ALSO_WORDS

    @property
    def may_be_name(self) -> bool:
        return self.is_first or (self.is_capital and self.low not in _TRADE)


def _words(text: str) -> list[_Word]:
    found = []
    for match in _WORD.finditer(text):
        word, owns = match[0], False
        if word[-2:].casefold() in ("'s", "\u2019s"):
            word, owns = word[:-2], True
        elif word[-1] == "s" and word[:-1].casefold() in _FIRST - _ALSO_WORDS:
            word, owns = word[:-1], True
        if word:
            found.append(_Word(match.start(), match.end(), word, owns))
    return found


def _name_at(text: str, words: Sequence[_Word], at: int, *, labelled: bool = False) -> int:
    """How many words from here on are one name. After a label small letters count too."""
    count = 0
    for word in words[at : at + _LONGEST]:
        if count:
            before = words[at + count - 1]
            between = text[before.end : word.start]
            initial = len(before.text) == 1 and between == ". "
            if before.owns or not (between == " " or initial or between == " & "):
                break
        joins = count and word.low in _COMPANY
        fits = word.may_be_name or (count and word.is_capital and word.low in _ALSO_WORDS)
        if labelled:
            fits = fits or word.low not in _TRADE or (word.is_capital and word.low not in _NO_NAME)
        if not (fits or joins):
            break
        count += 1
    while count and words[at + count - 1].low in ("and", "&"):
        count -= 1
    return count


def names_in(text: str) -> list[Found]:
    """The names in one message of the owner, in order."""
    words = _words(text)
    found = []
    at = 0
    while at < len(words):
        word = words[at]
        before = text[max(0, word.start - 40) : word.start]
        name = None
        if word.low in _TITLES and not re.search(r"\d ?$", before):
            count = _name_at(text, words, at + 1)
            # "Mr. Quill": the point is not the end of a sentence.
            if count and text[word.end : words[at + 1].start] in (" ", ". "):
                name = at, count + 1, True, True
        elif label := _LABEL.search(before):
            signs = (label["sign"] or label["sign2"] or "").strip()
            labelled = bool(signs) and (signs in ":=-" or "name" in label[0].casefold())
            if count := _name_at(text, words, at, labelled=labelled):
                is_customer = label["sign3"] is None or label["whose"] is not None
                name = at, count, is_customer, True
        elif word.may_be_name:
            count = _name_at(text, words, at)
            last = words[at + count - 1]
            after = words[at + count] if at + count < len(words) else None
            follows = text[last.end :][:12]
            vehicle = bool(re.match(r" (?:19|20)?\d\d\b", follows)) or (
                after is not None and after.low in _CARS and follows[:1] == " "
            )
            ends = after is None or last.owns or not follows.startswith(" ")
            if _FOR.search(before) and (word.is_first or vehicle or ends):
                name = at, count, True, False
            elif (last.owns and vehicle) or word.is_first:
                name = at, count, last.owns and vehicle, False
        if name is None:
            at += 1
            continue
        start, count, customer, sure = name
        last = words[start + count - 1]
        whole = text[words[start].start : last.end]
        if last.owns:
            whole = whole[: words[start + count - 1].start - words[start].start + len(last.text)]
        found.append(Found(whole, customer, sure))
        at = start + count
    return found


_CARS = frozenset({*MAKES.split(), *MODELS.split(), "car", "truck", "van", "suv", "pickup"}) - {
    "am",
    "fit",
    "focus",
    "flex",
    "edge",
    "compass",
    "model",
}


def _pattern(words: Iterable[str]) -> str:
    return r"(?<![^\W_])" + r"[\W_]{1,3}".join(map(re.escape, words))


def _parts(name: str) -> list[str]:
    return [match[0] for match in _WORD.finditer(name)]


class Private:
    """What to keep back in one chat request, and the customer's name for the quote."""

    def __init__(self, said: Sequence[str], known: Iterable[str] = ()) -> None:
        """`said` are the owner's messages. `known` are names from the quotes of this chat."""
        found = [names_in(text) for text in said]
        every = [name for message in found for name in message]
        self.stated = next((one.name for one in reversed(every) if one.customer), "")
        latest = found[-1] if found else []
        self.sure = next((one.name for one in reversed(latest) if one.customer and one.sure), "")
        self.latest = next((one.name for one in reversed(latest) if one.customer), "")
        names = dict.fromkeys([*known, *(one.name for one in every)])
        # Capitals count for a single word of a name, so "mark it up" stays.
        whole, single = set[tuple[str, ...]](), set[str]()
        for name in names:
            parts = _parts(name)
            lows = [part.casefold() for part in parts]
            if len(parts) > 1:
                whole |= {tuple(parts), (*parts[1:], parts[0])}
            single |= {
                part
                for part, low in zip(parts, lows, strict=True)
                if len(part) > 1
                and low not in _TRADE | _COMPANY | _TITLES
                and low not in _ALSO_WORDS
            }
        self._whole = self._compiled(map(_pattern, sorted(whole, key=len, reverse=True)), re.I)
        # Any letters for a name that is no ordinary word, such as "quillfeather".
        self._single = self._compiled((_pattern([word]) for word in sorted(single)), re.I)
        # A name that is also a word goes where the owner used it as one.
        self._alone = {name for name in names if len(_parts(name)) == 1}

    @staticmethod
    def _compiled(patterns: Iterable[str], flags: int = 0) -> re.Pattern[str] | None:
        every = "|".join(patterns)
        return re.compile(rf"(?:{every})(?=['\u2019]?s?(?![^\W_]))", flags) if every else None

    @property
    def knows_whole(self) -> bool:
        """Whether a name has more than one word. One alone is often an ordinary word."""
        return self._whole is not None

    def holds(self, text: str) -> bool:
        """Whether a whole name is in the text, in any order of its words."""
        return self._whole is not None and self._whole.search(text) is not None

    def names_out(self, text: str) -> str:
        """The text without names and e-mail addresses. For what the app's records say."""
        for pattern in (self._whole, self._single):
            if pattern is not None:
                text = pattern.sub(NAME, text)
        return _EMAIL.sub(EMAIL, text)

    def clean(self, text: str) -> str:
        """The text as it may go out, for what was written in the chat."""
        text = _EMAIL.sub(EMAIL, text)
        text = _VIN.sub(VIN, text)
        text = _PHONE.sub(self._no_phone, text)
        text = _STREET.sub(ADDRESS, text)
        for name in dict.fromkeys(one.name for one in names_in(text)):
            if name in self._alone:
                text = self._where_named(text, name)
        return re.sub(rf"(?:{re.escape(NAME)} ?){{2,}}", self._one, self.names_out(text))

    @staticmethod
    def _one(match: re.Match[str]) -> str:
        return NAME + " " * match[0].endswith(" ")

    @staticmethod
    def _no_phone(match: re.Match[str]) -> str:
        if match["plain"] and _PART.search(
            match.string[max(0, match.start() - 12) : match.start()]
        ):
            return match[0]  # a part number of ten digits
        return (match["said"] or "") + PHONE

    @staticmethod
    def _where_named(text: str, name: str) -> str:
        """Only where it stands as a name: "for Mark", and not "mark it up"."""
        pieces, rest = [], text
        for match in re.finditer(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", text):
            before = text[max(0, match.start() - 40) : match.start()]
            owns = text[match.end() : match.end() + 2] in ("'s", "\u2019s")
            if _LABEL.search(before) or _FOR.search(before) or owns:
                pieces.append((match.start(), match.end()))
        for start, end in reversed(pieces):
            rest = rest[:start] + NAME + rest[end:]
        return rest

    def shown(self, text: str, customer: str = "") -> str:
        """The app's reply with the name back in it. Only the owner sees it."""
        return text.replace(NAME, customer or self.stated or "the customer")
