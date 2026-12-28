"""The words of a job that may go out in a web search, besides the owner's own (ADR-0047).

The AI writes the work and the vehicle of a quote. It could put anything from the shop's records or
from a web page into them. So only words that the owner wrote in this chat go out, and common words
of the trade. None of these is a number in words, a name of a business or a word for money.
"""

import re
from collections.abc import Iterable
from itertools import pairwise

from estimator.workspace.terms import ALIASES

LONGEST = 120  # characters of the work

_SMALL = """a all also an and as at both but by for from in including into it its new no not of off
    on only or out over plus re the then this to too up with without under used"""
_DOING = """add adjust align alignment assemble assembly balance bleed bore build check clean
    conversion convert custom cut delete deck diagnose diagnosis diagnostic diagnostics
    disassemble drain fabricate fill fit flush hone honing inspect inspection install
    installation leak leaking machine machining maintenance mount noise overhaul paint patch
    polish porting ported prep press program programming reassemble rebuild rebuilt recharge
    refinish refresh relocate remanufactured removal remove repair replace replacement replacing
    reseal resealing reset resurface restoration restore retrofit rework rotate rotation scan
    seal service setup stock swap test tune tuneup turn upgrade weld welding wire
    r c w vvt vtec dohc sohc"""  # and "R&R", "A/C" and "w/"
_PARTS = """abs ac accessory accumulator actuator adapter air airbag alternator aluminum antifreeze
    apron arm arms assembly atf automatic axle backing baffle bag balancer ball bar battery
    bearing bed bell belt bezel big block blower body bolt boost boot bottom box bracket brake
    breather brush bulb bumper bushing cable caliper cam camshaft canister cap carburetor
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
    water wastegate weatherstrip wheel window windshield wiper wiring wishbone yoke right"""
# Together with these a number is an engine, such as "408 stroker".
_ENGINES = """block build ci cid crate cubic displacement engine heads horsepower hp inch inches
    liter liters litre motor stroker"""
_TRADE = """car vehicle truck van suv sedan coupe wagon convertible pickup job work parts part
    supplies fluid fluids hardware complete full half partial stage street track race"""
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
    tundra uplander vibe viper voyager wrangler gladiator xterra yaris yukon 4runner"""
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


def _tokens(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-z0-9])'(?=[a-z])", "", text)  # "driver's" is "drivers"
    return [_size(token) for token in _TOKEN.findall(text)]


def _size(token: str) -> str:
    """An engine size without its unit: 5.3L is 5.3, and 408ci is 408."""
    size = re.fullmatch(r"(\d?\d\.\d)l|(\d{3})(?:ci|cid)", token)
    return (size[1] or size[2]) if size else token


class Told:
    """The words that the owner wrote. Everything here is in small, plain letters."""

    def __init__(self, messages: Iterable[str]) -> None:
        self._words: set[str] = set()
        self._pairs: set[tuple[str, str]] = set()
        for message in messages:
            tokens = _tokens(message)
            self._pairs |= set(pairwise(tokens))
            joined = (word.replace("-", "") for word in _JOINED.findall(message))
            self._words |= {form for word in (*tokens, *joined) for form in _forms(word)}
            years = re.findall(r"(?<![\w.,$/-])'?(\d\d)(?= [a-z])", message)
            self._words |= {f"{'20' if int(year) < 50 else '19'}{year}" for year in years}

    def has(self, word: str) -> bool:
        return not _forms(word).isdisjoint(self._words)

    def names(self, word: str) -> bool:
        """The same, or by another name that the trade has for it: cam for camshaft."""
        meant = ALIASES.get(word)
        return self.has(word) or any(self.has(name) for name in ALIASES if ALIASES[name] == meant)

    def _counts(self, word: str, after: str) -> bool:
        """Whether this number of the owner's is a year, a size or a small count."""
        if re.fullmatch(r"\d{1,2}|(?:19|20)\d\d|\d{0,2}\.\d{1,3}[a-z]{0,2}", word):
            return True
        if re.fullmatch(r"\d{3}", word):  # "408 stroker", and not the 913 of a price
            trade = not _forms(after).isdisjoint(TRADE_WORDS)
            beside = trade and (word, after) in self._pairs
            return word in _OF_AN_ENGINE or beside
        # LS3, 4L60E and T56, and not QVX30110.
        mixed = re.search(r"[a-z]", word) and not re.search(r"\d{4}", word)
        return bool(mixed) and len(word) <= 8

    def allows(self, text: str, *, vehicle: str = "", is_vehicle: bool = False) -> bool:
        """Whether the text has only the owner's words, words of the trade and the vehicle's."""
        if not _ALLOWED.fullmatch(text) or _DOT.search(text) or "//" in text:
            return False
        # The number of a truck that the owner named: Silverado 1500.
        text = _TRUCK.sub(lambda name: name[1] if self.has(name[2]) else name[0], text)
        closed, given = _CARS if is_vehicle else _WORK, set(_tokens(vehicle))
        joined = [word.replace("-", "") for word in _JOINED.findall(text)]
        known = {word for word in joined if word in closed or self._own(word, "", is_vehicle)}
        if known:  # "T-56" is one word
            text = _JOINED.sub(
                lambda word: " " if word[0].replace("-", "") in known else word[0], text
            )
        words = _tokens(text)
        for word, after in zip(words, [*words[1:], ""], strict=True):
            if word in given or not _forms(word).isdisjoint(closed):
                continue
            if is_vehicle and re.fullmatch(r"(?:19|20)\d\d|\d\.\d", word):
                continue
            if not self._own(word, after, is_vehicle):
                return False
        return True

    def _own(self, word: str, after: str, is_vehicle: bool) -> bool:
        if not self.has(word):
            return False
        if not re.search(r"\d", word):
            return True
        # A model can have any short number: 328i, 911, 379.
        short = is_vehicle and not re.search(r"\d{4}", word) and len(word) <= 8
        return short or self._counts(word, after)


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
