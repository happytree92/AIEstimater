"""The words of a job that may go out in a web search, besides the owner's own (ADR-0047).

The AI writes the work and the vehicle of a quote. It could put anything from the shop's records or
from a web page into them. So only words that the owner wrote in this chat go out, and common words
of the trade. None of these is a number in words, a name of a business or a word for money.
"""

import re
from collections.abc import Callable, Iterable
from itertools import pairwise

from estimator.workspace.terms import ALIASES

LONGEST = 120  # characters of the work

_SMALL = """a all also an and as at both but by for from in including into it its new no not of
    off on only or out over plus re the then this to too up with without under used after around
    are before between each has have is more needs need other per same than that them these when
    while your"""
_DOING = """add adjust align alignment assemble assembly balance bleed bore build check clean
    conversion convert custom cut delete deck diagnose diagnosis diagnostic diagnostics
    disassemble drain fabricate fill fit flush hone honing inspect inspection install
    installation leak leaking machine machining maintenance mount noise overhaul paint patch
    polish porting ported prep press program programming reassemble rebuild rebuilt recharge
    refinish refresh relocate remanufactured removal remove repair replace replacement replacing
    reseal resealing reset resurface restoration restore retrofit rework rotate rotation scan
    seal service setup stock swap test tune tuneup turn upgrade weld welding wire r c w vvt vtec
    dohc sohc change changing modify provide provided reinstall resleeve sleeve squeak supplied
    supply tighten top trim troubleshoot vulcanize wipe reman spun seized broken worn stripped
    cracked bent blown burnt loose missing existing coat powder dyno rough whine grind squeal
    knock tick misfire overheat stall"""
_PARTS = """abs ac accessory accumulator actuator adapter air airbag alternator aluminum
    antifreeze apron arm arms assembly atf automatic axle backing baffle bag balancer ball bar
    battery bearing bed bell belt bezel big block blower body bolt boost boot bottom box bracket
    brake breather brush bulb bumper bushing cable caliper cam camshaft canister cap carburetor
    carrier case cat catalytic chain chamber charge charger check clamp clip clock clutch coil
    coilover collar collector column combustion compressor computer concentric condenser
    connecting connector console control converter coolant cooler cooling core cover crank
    crankcase crankshaft crossmember cv cylinder damper dash defroster diesel differential
    dipstick disc disk distributor door drive drivebelt driveline driveshaft drivetrain driver
    drum duct ecm ecu egr electric electrical element emission engine evap evaporator exhaust
    expansion extended fan fastener fender filter fitting flange flare flasher flex flexplate
    fluid flywheel fog forged fork frame freon front fuel fuse gasket gauge gear gearbox glass
    glow grease grille ground guard guide halfshaft handle hanger hardware harmonic harness
    hatch head header headlight headliner heads heat heater high hinge hitch hood horn hose hub
    hvac hybrid hydraulic idle idler ignition injection injector inlet inner input insert
    insulator intake intercooler interior internal internals isolator joint jounce kit knock
    knuckle lamp lash latch leaf left lever lifter lift light lights limited line liner link
    linkage lock long low lower lug main manifold manual master mat metering mid mirror mm
    module motor mount mounting muffler neutral nut oil outer output overdrive oxygen pad pan
    panel parking part passenger pedal performance phaser phasers pickup pin pinion pipe piston
    pitman plate plenum plug polyurethane port positive power pressure primary puller pulley
    pump purge push pushrod quarter race rack radiator rag ram rear refrigerant regulator relay
    release reluctor reservoir resistor resonator ring rocker rod roller rotor rubber running
    seat sealant secondary selector sending sensor serpentine set shaft shackle shield shift
    shifter shim shock shocks shoe short shroud side silencer sill single skid slave sleeve
    slide slip small solenoid spacer spark speed spindle spline spoiler spring sprocket
    stabilizer starter steering stem stick strap strut stud sub subframe sump sunroof
    supercharger support suspension sway switch synchro synchronizer system tail tailgate
    tailpipe tank tappet tensioner terminal thermostat throttle throwout thrust tie timing tire
    tone top torque torsion tower tpms track trailing transaxle transfer transmission trans
    tranny tray trigger trim trunk tube turbo turbocharger twin unit universal upper vacuum
    valley valve valves valvetrain vane vapor variable vent vibration viscous warning washer
    water wastegate weatherstrip wheel window windshield wiper wiring wishbone yoke right
    bellhousing blade braided cabin cleaner component components conditioning downpipe duty end
    factory gas grade housing iridium knob midpipe pilot pre product pulse receiver roof rotary
    sight sound spare splash stainless steel stock stringer tow trap tread wing wrap xpipe hpipe
    aftermarket oem ends zinc copper ceramic metallic organic slotted drilled plain dry wet
    viscosity synthetic conventional blend quart quarts gallon gallons bottle pair pairs sets"""
# Together with these a number is an engine, such as "408 stroker".
_ENGINES = """block build ci cid crate cubic displacement engine heads horsepower hp inch inches
    liter liters litre motor stroker"""
_TRADE = """car vehicle truck van suv sedan coupe wagon convertible pickup job work parts part
    supplies fluid fluids hardware complete full half partial stage street track race customer
    owner daily driver mileage high shop pump"""
_CODES = """v6 v8 v10 v12 i3 i4 i5 i6 l4 l6 w12 4x4 4x2 2wd 4wd awd fwd rwd ls1 ls2 ls3 ls4 ls6 ls7
    ls9 lsa lsx lt1 lt2 lt4 lt5 lq4 lq9 lm7 ly5 ly6 l33 l76 l77 l83 l84 l86 l87 l92 l94 l96 l99
    2v 3v 4v o2 h7 h11 r134a r1234yf 4l60e 4l80e 6l80 6l90 8l90 10l90 10r80 6r80 t56 tr6060 mt82"""
_VEHICLE = """dohc sohc ohv vvt vtec turbocharged supercharged naturally aspirated turbo diesel
    inline flat flex coyote ecoboost hemi pentastar duramax cummins powerstroke stroke vortec
    triton modular godzilla voodoo predator hellcat skyactiv boxer rotary gas gasoline base
    sport touring limited premium platinum lariat denali laramie xl xlt lt ltz ls ss rs zl1 z28
    z71 zr1 zr2 z06 gt gts gti gtr st sti wrx srt trx rt sr sr5 trd pro se sel sle slt le xle
    xse lx ex exl si type fx2 fx4 at4 rst hd crew cab quad regular extended king ranch big horn
    lone star rebel tradesman work long short bed door hatchback cobra shelby mach bullitt boss
    laredo overland rubicon sahara trailhawk unlimited performance edition package plaid duty
    super heavy light"""
MAKES = """acura alfa romeo amc aston martin audi bentley bmw buick cadillac chevrolet chevy
    chrysler datsun dodge eagle ferrari fiat ford freightliner geo genesis gmc honda hummer
    hyundai infiniti international isuzu jaguar jeep kenworth kia lamborghini land rover lexus
    lincoln lotus maserati mazda mercedes benz mercury mg mini mitsubishi nissan oldsmobile
    packard peterbilt plymouth polestar pontiac porsche ram rivian saab saturn scion smart
    studebaker subaru suzuki tesla toyota triumph volkswagen volvo vw"""
MODELS = """accent acadia accord altima amanti armada ascent astro avalanche avalon avenger aveo
    aviator azera beetle blazer bonneville brava bronco c10 c1500 k1500 camaro camry canyon
    caprice caravan cavalier cayenne cayman celica challenger charger chevelle cherokee civic
    cobalt colorado compass concorde continental corolla corsair corvette cougar crosstrek crown
    victoria cruze cts ctsv cutlass cx3 cx5 cx9 dakota dart defender durango eclipse econoline
    edge el camino elantra element enclave encore envision envoy equinox escalade escape escort
    expedition explorer express f 150 f150 f250 f350 f450 f550 250 350 450 550 fairlane falcon
    fiesta firebird fit flex focus forester forte frontier fusion fury galaxie galant golf grand
    am marquis national prix gto highlander hhr impala impreza insight jetta journey juke kona
    lancer legacy lesabre lucerne lumina malibu magnum marauder matrix maverick maxima miata
    mirage monaco monte carlo montana murano mustang navigator neon nova odyssey optima outback
    outlander pacifica park avenue passat pathfinder patriot pilot prius quest rabbit ranger
    rav4 regal renegade ridgeline rio roadrunner rogue s10 safari santa fe savana sebring sentra
    sequoia sienna sierra silverado
    1500 1500hd 2500 2500hd 3500 3500hd 4500 5500 6500 sonata sonic sorento soul
    spark sportage sprinter suburban supra tacoma tahoe taurus telluride tempest terrain
    thunderbird tiguan titan town country trailblazer trans transit connect traverse trax tucson
    tundra uplander vibe viper voyager wrangler gladiator xterra yaris yukon 4runner model"""
_SIZES = """231 240 250 262 265 283 289 292 301 302 305 307 318 327 331 340 345 346 347 348 350 351
    352 360 363 364 370 376 377 383 388 389 390 392 393 394 396 400 402 403 406 408 409 410 413
    415 416 418 421 425 426 427 428 429 430 434 440 441 454 455 460 472 496 500 502 505 540 572
    632"""


def _forms(word: str) -> set[str]:
    """The word as it is, and without the ending of a plural or of "replacing" and "replaced"."""
    ends = [end for end in ("s", "es", "ing", "ed", "d") if word.endswith(end)]
    stems = {word[: -len(end)] for end in ends if len(word) - len(end) > 2}
    stems |= {word[:-3] + "e"} if word.endswith("ing") and len(word) > 5 else set()  # removing
    stems |= {stem[:-1] for stem in stems if len(stem) > 3 and stem[-1] == stem[-2]}  # swapping
    return {word, *stems}


def _closed(*lists: str) -> frozenset[str]:
    return frozenset(form for words in lists for word in words.split() for form in _forms(word))


_ALIASES = " ".join(ALIASES)
_WORK = _closed(_SMALL, _DOING, _PARTS, _ENGINES, _TRADE, _CODES, _ALIASES)
_CARS = _closed(MAKES, MODELS, _VEHICLE, _ENGINES, _CODES, _TRADE)
_LINKING = _closed(_SMALL)
_OF_AN_ENGINE = frozenset(_SIZES.split())
SMALL_WORDS = frozenset(_SMALL.split())
TRADE_WORDS = _WORK - _LINKING

_ALLOWED = re.compile(r"[a-z0-9 .,;:&+'\"()/-]*")
_DOT = re.compile(r"\.(?![\d\s),]|$)|(?<=[^\d\s(])\.(?=\d)")
_TOKEN = re.compile(r"\d*\.\d+[a-z]*|[a-z0-9]+")
_TRUCK = re.compile(r"\b(silverado|sierra|ram) ([1-6]500)(?:hd)?\b")
_JOINED = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")  # T-56 and T56
_YEAR, _LITERS = re.compile(r"(?:19|20)\d\d"), re.compile(r"\d\.\d")
_PRICE = re.compile(r"\$\s*[\d,.]+|\b[\d,.]+\s*(?:\$|dollars?|bucks?|usd|cad)(?![a-z])")
# "12 Main St". Without "drive", which four wheels have too.
_STREET = re.compile(
    r"\b\d+[a-z]? (?:[a-z0-9]+[ .]+){1,3}(?:st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|ct"
    r"|court|hwy|highway|pl|place)\b"
)


def _tokens(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-z0-9])'(?=[a-z])", "", text)  # "driver's" is "drivers"
    return [_size(token) for token in _TOKEN.findall(text)]


def _size(token: str) -> str:
    """An engine size without its unit: 5.3L is 5.3, and 408ci is 408."""
    size = re.fullmatch(r"(\d?\d\.\d)l|(\d{3})(?:ci|cid)", token)
    return (size[1] or size[2]) if size else token


def _known(word: str, closed: frozenset[str]) -> bool:
    return not _forms(word).isdisjoint(closed)


def _is_plate(word: str) -> bool:
    """7ABC123, and not 4L60E, 328i or SR20DET."""
    return len(re.findall("[a-z]", word)) > 2 and len(re.findall(r"\d", word)) > 2


class Told:
    """The words that the owner wrote. Everything here is in small, plain letters."""

    def __init__(self, messages: Iterable[str]) -> None:
        self._words: set[str] = set()
        self._pairs: set[tuple[str, str]] = set()
        for message in messages:
            said = _PRICE.sub(" ; ", message)
            tokens = _tokens(said)
            self._pairs |= set(pairwise(tokens))
            joined = (word.replace("-", "") for word in _JOINED.findall(said))
            self._words |= {form for word in (*tokens, *joined) for form in _forms(word)}
            years = re.findall(r"(?<![\w.,$/-])'?(\d\d)(?= [a-z])", said)
            self._words |= {f"{'20' if int(year) < 50 else '19'}{year}" for year in years}

    def has(self, word: str) -> bool:
        return not _forms(word).isdisjoint(self._words)

    def names(self, word: str) -> bool:
        """The same, or by another name that the trade has for it: cam for camshaft."""
        meant = ALIASES.get(word)
        return self.has(word) or any(self.has(name) for name in ALIASES if ALIASES[name] == meant)

    def allows_work(self, text: str, vehicle: str) -> bool:
        """Whether the work has only the owner's words, words of the trade and the vehicle's."""
        if _STREET.search(text):
            return False
        # The number of a truck that the owner named: Silverado 1500.
        text = _TRUCK.sub(lambda name: name[1] if self.has(name[2]) else name[0], text)
        given = set(_tokens(vehicle))
        words = self._words_in(text, lambda word: word in _WORK or self._is_work(word, ""))
        return words is not None and all(
            word in given or _known(word, _WORK) or self._is_work(word, after)
            for word, after in zip(words, [*words[1:], ""], strict=True)
        )

    def allows_vehicle(self, text: str) -> bool:
        """The same for the vehicle, with one year and at most one size that they didn't write."""

        def is_name(word: str) -> bool:
            return word in _CARS or (self.has(word) and not word.isdigit() and self._is_mixed(word))

        words = self._words_in(text, is_name)
        if words is None or sum(bool(_YEAR.fullmatch(word)) for word in words) > 1:
            return False
        unwritten = {"size": 0, "number": 0}
        for before, word in pairwise(["", *words]):
            if _YEAR.fullmatch(word):
                continue
            if not self.has(word) and (_LITERS.fullmatch(word) or word.isdigit()):
                unwritten["size" if _LITERS.fullmatch(word) else "number"] += 1
                if word.isdigit() and word not in _CARS and word not in _OF_AN_ENGINE:
                    return False
            elif _known(word, _CARS) or word in _OF_AN_ENGINE:
                continue
            elif word.isdigit():  # Peterbilt 379 and Mazda 3, said just like that
                beside = _known(before, _CARS) and (before, word) in self._pairs
                if len(word) > 3 or not beside:
                    return False
            elif not self.has(word) or not (word.isalpha() or self._is_mixed(word)):
                return False
        return max(unwritten.values()) < 2

    def _words_in(self, text: str, known: Callable[[str], bool]) -> list[str] | None:
        """The words, where one like "T-56" that is known is left out. None if it has odd signs."""
        if not _ALLOWED.fullmatch(text) or _DOT.search(text) or "//" in text:
            return None

        def joined(match: re.Match[str]) -> str:
            whole = match[0].replace("-", "")
            if _is_plate(whole) and whole not in _WORK | _CARS:
                return "="
            return " " if known(whole) else match[0]

        text = _JOINED.sub(joined, text)
        return None if "=" in text else _tokens(text)

    def _is_mixed(self, word: str) -> bool:
        """LS3, 4L60E, 328i, T56 or 4.030, and no QVX30110."""
        if re.fullmatch(r"\d{0,2}\.\d{1,3}[a-z]{0,2}", word):
            return True
        return len(word) <= 8 and not re.search(r"\d{4}", word) and not _is_plate(word)

    def _is_work(self, word: str, after: str) -> bool:
        """Whether this word or number is the owner's own, and no price or address."""
        if not self.has(word):
            return False
        if word.isalpha() or _YEAR.fullmatch(word):
            return True
        if not word.isdigit():
            return self._is_mixed(word)
        trade = _known(after, _WORK)
        if len(word) < 3:  # "4 pads", and not "12 Oak"
            return trade or not after or bool(re.search(r"\d", after))
        # "408 stroker", and not the 913 of a price
        beside = trade and not _known(after, _LINKING) and (word, after) in self._pairs
        return len(word) == 3 and (word in _OF_AN_ENGINE or beside)


def matches_name(text: str, name: str) -> bool:
    """Whether the text holds this word of a name, also in another spelling: "Z-eb", "Zebed".

    Everything is in small, plain letters.
    """
    pieces = re.findall(r"[^\W_]+", text)
    # "Z-eb" and "Z/eb" as one word, and "Z eb" as neighbors.
    whole = [re.sub(r"[\W_]", "", chunk) for chunk in text.split()]
    for word in (*pieces, *whole):
        if word == name:
            return True
        if _forms(word).isdisjoint(_forms(name)) and not _is_like(word, name):
            continue
        if not _known(word, _WORK | _CARS):  # "heat shield" doesn't name Pat Shields
            return True
    for start in range(len(pieces)):
        joined = ""
        for piece in pieces[start:]:
            joined += piece
            if joined == name:
                return True
            if not name.startswith(joined):
                break
    return len(name) >= _LONG_NAME and name in "".join(pieces)


_LONG_NAME = 5  # letters. A shorter one is inside of many words.


def _is_like(word: str, name: str) -> bool:
    """One letter more, less or other: Quilfeather."""
    if min(len(word), len(name)) < _LONG_NAME or abs(len(word) - len(name)) > 1:
        return False
    start = next((at for at, (a, b) in enumerate(zip(word, name, strict=False)) if a != b), None)
    if start is None:
        return True
    ends = (word[start + 1 :], name[start:]), (word[start:], name[start + 1 :])
    return word[start + 1 :] == name[start + 1 :] or any(a == b for a, b in ends)


# What a line says without naming a part number: sizes, counts, years and common codes.
_EVERYDAY = _closed(
    "dot gen type size grade m sae api iso no pack pc pcs grit item line kit qty mm cm in inch ft l"
    " ml qt oz lb lbs gal hp cc psi v w a amp amps volt x k pk rib lug point row core prong wire"
    " way tooth spline cyl cylinder ton pole ply speed door anti seize dex cool ring joint non"
)
_COMMON = _closed(_CODES, MODELS, _SIZES)
_TIRE = re.compile(r"(?:p|lt)?\d{3}/\d\dz?r\d\d[a-z]?")


def is_everyday(code: str) -> bool:
    """Whether this is no part number, though it has a digit or a dash."""
    code = code.casefold().strip()
    bare, usual = re.sub(r"[\W_]", "", code), _WORK | _CARS | _EVERYDAY
    numbers = re.findall(r"\d+", code)
    if not numbers:  # CLT-GAL, and not "Clutch kit" or O-ring
        parts = code.split("-")
        plain = all(len(part) < 2 or _known(part, usual) for part in parts)
        return len(parts) < 2 or not re.fullmatch(r"[a-z-]+", code) or plain
    if bare in _COMMON or _TIRE.fullmatch(code) or all(map(_YEAR.fullmatch, numbers)):
        return True
    letters = re.findall(r"[a-z]+", code)
    if not letters:  # 4.030, 50/50 and 10.5:1
        return len(bare) < 5 or bool(re.fullmatch(r"\d*\.\d+", code))
    if len("".join(numbers)) < 2:  # dexos1
        return True
    # "4-bolt", "for 350" and "10 mm", and not "BP-501"
    return len(bare) - len("".join(letters)) < 4 and all(_known(word, usual) for word in letters)


def words_of(text: str) -> list[str]:
    """The words that make two searches the same job, whatever their order."""
    return sorted(set(_tokens(text)) - SMALL_WORDS)


def is_named(before: Iterable[str], now: Iterable[str], messages: Iterable[str]) -> bool:
    """Whether the owner's newer messages name what is another job now."""
    old, new, told = set(before), set(now), Told(messages)
    if old == new:
        return True
    if not (added := new - old):
        return any(told.names(word) for word in old)
    closed = _WORK | _CARS
    strange = [word for word in added if _forms(word).isdisjoint(closed)]
    return any(map(told.names, added)) and all(map(told.names, strange))
