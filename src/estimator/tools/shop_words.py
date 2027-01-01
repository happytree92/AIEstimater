"""The words of a job that may go out in a web search, besides the owner's own (ADR-0047).

The AI writes the work and the vehicle of a quote. It could put anything from the shop's records or
from a web page into them. So only words that the owner wrote in this chat go out, and common words
of the trade. None of these is a number in words, a name of a business or a word for money.
"""

import re
from collections.abc import Callable, Iterable
from decimal import Decimal
from itertools import pairwise

from estimator.workspace.terms import ALIASES
from estimator.workspace.vehicle import Car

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
_PARTS = """abs ac accessory accumulator actuator adapter air airbag alternator aluminum antifreeze
    apron arm arms assembly atf automatic axle backing baffle bag balancer ball bar battery bearing
    bed bell belt bezel big block blower body bolt boost boot bottom box bracket brake breather
    brush bulb bumper bushing cable caliper cam camshaft canister cap carburetor carrier case cat
    catalytic chain chamber charge charger check clamp clip clock clutch coil coilover collar
    collector column combustion compressor computer concentric condenser connecting connector
    console control converter coolant cooler cooling core cover crank crankcase crankshaft
    crossmember cv cylinder damper dash defroster diesel differential dipstick disc disk distributor
    door drive drivebelt driveline driveshaft drivetrain driver drum duct ecm ecu egr electric
    electrical element emission engine evap evaporator exhaust expansion extended fan fastener
    fender filter fitting flange flare flasher flex flexplate fluid flywheel fog forged fork frame
    freon front fuel fuse gasket gauge gear gearbox glass glow grease grille ground guard guide
    halfshaft handle hanger hardware harmonic harness hatch head header headlight headliner heads
    heat heater high hinge hitch hood horn hose hub hvac hybrid hydraulic idle idler ignition
    injection injector inlet inner input insert insulator intake intercooler interior internal
    internals isolator joint jounce kit knock knuckle lamp lash latch leaf left lever lifter lift
    light lights limited line liner link linkage lock long low lower lug main manifold manual master
    mat metering mid mirror mm module motor mount mounting muffler neutral nut oil outer output
    overdrive oxygen pad pan panel parking part passenger pedal performance phaser phasers pickup
    pin pinion pipe piston pitman plate plenum plug polyurethane port positive power pressure
    primary puller pulley pump purge push pushrod quarter race rack radiator rag ram rear
    refrigerant regulator relay release reluctor reservoir resistor resonator ring rocker rod roller
    rotor rubber running seat sealant secondary selector sending sensor serpentine set shaft shackle
    shield shift shifter shim shock shocks shoe short shroud side silencer sill single skid slave
    sleeve slide slip small solenoid spacer spark speed spindle spline spoiler spring sprocket
    stabilizer starter steering stem stick strap strut stud sub subframe sump sunroof supercharger
    support suspension sway switch synchro synchronizer system tail tailgate tailpipe tank tappet
    tensioner terminal thermostat throttle throwout thrust tie timing tire tone top torque torsion
    tower tpms track trailing transaxle transfer transmission trans tranny tray trigger trim trunk
    tube turbo turbocharger twin unit universal upper vacuum valley valve valves valvetrain vane
    vapor variable vent vibration viscous warning washer water wastegate weatherstrip wheel window
    windshield wiper wiring wishbone yoke right bellhousing blade braided cabin cleaner component
    components conditioning downpipe duty end factory gas grade housing iridium knob midpipe pilot
    pre product pulse receiver roof rotary sight sound spare splash stainless steel stock stringer
    tow trap tread wing wrap xpipe hpipe aftermarket oem ends zinc copper ceramic metallic organic
    slotted drilled plain dry wet afm cluster dod gears instrument mix quattro ratio viscosity
    synthetic conventional blend quart quarts gallon gallons bottle pair pairs sets"""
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
# Bodies, trims and other names that only stand in a vehicle.
_TRIMS = """fastback notchback roadster spyder spider targa cabriolet cabrio sportback avant
    allroad quattro xdrive sdrive 4matic 4motion bluetec allgrip carrera cayman boxster macan
    panamera taycan gt2 gt3 gt4 gt350 gt500 gt350r stingray grand abarth clubman countryman hardtop
    stinger sorrento palisade calligraphy santa cruz ioniq seltos carnival telluride sedona venue
    evolution evo cruiser fj land corona cressida tercel echo venza chr highlander mirai v70 s40 s60
    s70 s80 s90 v40 v50 v60 v90 xc40 xc60 xc70 xc90 t5 t6 t8 a3 a4 a5 a6 a7 a8 q3 q5 q7 q8 s3 s4 s5
    s6 s7 s8 rs3 rs4 rs5 rs6 rs7 r8 tt tts x1 x2 x3 x4 x5 x6 x7 m2 m3 m4 m5 m6 z3 z4 i3 i8 g6 g8
    solstice sky ion vue aura outlook relay barracuda cuda duster valiant satellite belvedere gtx
    roadmaster riviera skylark electra wildcat special national nova ii biscayne delray belair nomad
    apache suburban avalanche ssr s15 sonoma jimmy envoy syclone typhoon ranchero torino maverick
    comet montego pinto granada ltd crown thunderbolt interceptor police badlands raptor tremor
    timberline lightning harley davidson heritage sport trac excursion freestyle windstar aerostar
    promaster fleetwood deville dts sts xts ct4 ct5 ct6 xt4 xt5 xt6 srx xlr mkx mkz mkc mks mkt
    nautilus xf xe xj xk xjs xjr xkr e type f pace range evoque velar discovery freelander giulia
    stelvio quadrifoglio 4c elise exige evora esprit brz ascent solterra tribeca justy baja svx
    loyale mx3 mx5 mx6 rx7 rx8 cx30 cx50 cx70 cx90 mazdaspeed speed3 speed6 b2200 b2300 protege
    millenia tribute mpv cx7 versa cube leaf quest note maxima altima stanza 200sx 240sx 280zx 300zx
    pulsar nismo hardbody d21 m35 m37 m45 g35 g37 q50 q60 q70 qx4 qx50 qx56 qx60 qx70 qx80 fx35 fx45
    fx50 ex35 i30 i35 integra rsx tsx tl cl rl rlx ilx tlx mdx rdx zdx nsx legend vigor prelude crx
    del sol s2000 hrv crv passport clarity fit wrv ridgeline 1lt 2lt 1ss 2ss lt1 rally reaper
    scat widebody daytona demon jailbreak citadel summit trailhawk altitude willys moab trackhawk
    cj5 cj7 yj tj jk jl jku jlu xj zj wj wk wagoneer comanche commander liberty gladiator renegade
    luxury dynamic progressive prestige technik advance technology signature reserve select first
    base black white red blue hatch 2dr 3dr 4dr 5dr y w iii r t s x k m z e f c longhorn limited
    long short range dually srw drw cab chassis cutaway regular tundra trdpro nightshade off road
    small big straight in line power twin tdi"""
# Engines, transmissions and axles as the trade calls them, in the work and in the vehicle.
_NAMED = """ls lt lsx l15 l18 l19 l20 l30 l31 l35 l36 l48 l59 l67 l78 l79 l82 l88 l89 l98 lb7 lbz
    lly lmm lml l5p lwn lh6 lh8 lh9 lm4 lm6 lmf lmg ly2 ly7 lr4 lc9 l8t l8b lt3 lt6 lt7 lnf ltg lsy
    le5 ldk lcv lf1 lf3 lf4 lfx lfy lgw lgx lgz ln2 lq1 lt35 zz4 zz6 ecotec northstar atlas vortec
    gen iv sbc bbc sbf bbf sbm bbm tpi tbi efi sfi mpfi mpi gdi tgdi sidi cdi crdi tdi tsi tfsi fsi
    vr6 vr5 disi coyote ecoboost ecodiesel hemi etorque magnum pentastar hellcat redeye hellephant
    apache eagle wedge slant six duramax cummins isb isx 4bt 6bt 12v 24v 16v 20v 32v 8v powerstroke
    stroke idi navistar maxxforce triton modular windsor cleveland boss cobra jet scj predator
    voodoo godzilla barra lima duratec cyclone vulcan essex zetec split port 351w 351c 351m 400m
    vtec ivtec evtec vtc earth dreams mivec valvematic dynamic force vvti vvtli vtli skyactiv wankel
    rotary ea888 ea113 ea211 ea189 ej18 ej20 ej22 ej25 ej205 ej207 ej253 ej255 ej257 ez30 ez36 fa20
    fa24 fb20 fb25 1jz 2jz 1jzgte 2jzgte 2jzge jz gte gze ge fe fse 1uz 2uz 3uz 1ur 2ur 3ur 1gr 2gr
    1zz 2zz 3zz 1az 2az 2ar 1ar 1nz 2nz 2tr 3rz 5vz 7m 7mgte 4ag 4age 3s 3sgte 22r 22re 20r 5s 1mz
    3mz 1hz 1hd 13b 12a 20b rew b16 b16a b18 b18b b18c b20 b20b d15 d16 d16z6 d17 f20c f22 f22c h22
    h22a h23 j30 j32 j35 j37 k20 k20a k20c k20z k20z1 k20z3 k24 k24a k24z l15b r18 sr20 sr20de
    sr20det ka24 ka24de ka24e rb20 rb25 rb26 rb25det rb26dett ca18 ga16 vg30 vg33 vh45 vk45 vk50
    vk56 vk56de vq25 vq30 vq35 vq35de vq35hr vq37 vq37vhr vq40 vr30 vr30ddtt vr38 vr38dett qr25
    qr25de mr16 mr20 mr20de l24 l26 l28 td42 4g63 4g63t 4g64 4b11 4b11t 4b12 6g72 6g74 6g75 n20 n26
    n43 n46 n47 n51 n52 n54 n55 n57 n62 n63 b38 b46 b47 b48 b57 b58 m20 m30 m40 m42 m43 m44 m47 m50
    m52 m54 m57 m60 m62 m70 s14 s38 s50 s52 s54 s55 s58 s62 s63 s65 s85 m102 m103 m104 m111 m112
    m113 m119 m133 m139 m156 m157 m176 m177 m178 m256 m264 m270 m271 m272 m273 m274 m276 m278 om606
    om617 om642 om651 th350 th400 th700 350th 700r4 200r4 2004r powerglide glide 4l65e 4l70e 4l75e
    4l85e 6l45 6l50 8l45 6t30 6t40 6t45 6t50 6t70 6t75 9t50 9t65 4t40e 4t45e 4t60e 4t65e 4t80e c4 c6
    fmx aod aode e4od 4r70w 4r75w 4r100 5r55e 5r55n 5r55s 5r55w 5r110 5r110w 6f35 6f50 6f55 6r60
    6r75 6r100 6r140 10r140 cd4e ax4n ax4s 727 904 a500 a518 a604 a727 a904 41te 42le 42re 42rh
    42rle 44re 45rfe 46re 46rh 47re 47rh 48re 545rfe 62te 65rfe 66rfe 68rfe 69rc 8hp 8hp45 8hp70
    8hp75 8hp90 8hp95 zf zf5 zf6 6hp19 6hp26 6hp28 5hp19 5hp24 aisin jatco getrag tremec muncie
    saginaw borg warner allison t4 t5 t10 t18 t19 t45 t90 t98 t176 tr3650 tr3550 tr6070 tr9070
    tr9080 tko tko500 tko600 tkx tkx500 m21 m22 nv3500 nv3550 nv4500 nv5600 nv1500 nv2500 np205
    np208 np231 np241 np242 np246 np261 np263 np271 np273 nv231 nv241 nv242 nv271 g56 g360 ax5 ax15
    sm420 sm465 m5r2 zfs6 mt75 dsg dct pdk smg sst tiptronic re4r01a re5r05a rs5r30a a340 a340e
    a343f a442f a650e a750f ab60f u140 u151 u250 u660 dana sterling corporate rockwell detroit
    locker truetrac posi posilock eaton torsen haldex ford chevy chevrolet gm mopar"""
# Models that are only a number, after the name of their make. "Model" and "series" too.
_NUMBERED = {
    "audi": "5000 80 90 100 200",
    "bmw": "2002 1 2 3 4 5 6 7 8",
    "chrysler": "200 300",
    "datsun": "210 240 260 280 310 510 610 710",
    "ferrari": "296 308 328 348 355 360 430 456 458 488 512 550 575 599 612 812",
    "fiat": "124 128 131 500 850",
    "ford": "300 500",
    "kenworth": "900",
    "lotus": "7 340",
    "mazda": "2 3 5 6 323 626 929",
    "mercedes": "190 220 230 240 280 300 380 420 450 500 560 600",
    "benz": "190 220 230 240 280 300 380 420 450 500 560 600",
    "mclaren": "540 570 600 650 675 720 750 765",
    "mazdaspeed": "3 6",
    "model": "3",
    "oldsmobile": "88 98 442",
    "peterbilt": "357 359 362 365 367 377 378 379 385 386 387 388 389 567 579",
    "peugeot": "205 405 505",
    "polestar": "1 2 3 4",
    "pontiac": "2000 6000",
    "porsche": "356 550 718 911 912 914 918 924 928 930 944 951 959 964 968 986 987 991 992 993 996"
    " 997",
    "saab": "96 99 900 9000",
    "series": "1 2 3 4 5 6 7 8",
    **dict.fromkeys(("inline", "straight", "flat"), "4 5 6"),
    "volvo": "1800 122 140 142 144 164 240 242 244 245 260 740 760 780 850 940 960",
}
_TRUCKS = _NUMBERED | dict.fromkeys(("f", "e", "transit"), "100 150 250 350 450 550 650 750")
_LETTERED = re.compile(r"\b(ct|es|gs|gx|is|lc|ls|lx|nx|rc|rx|sc|ux) ([2-6]\d0)(h?)\b")  # a Lexus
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
_PLAIN_WORK = _closed(_SMALL, _DOING, _PARTS, _ENGINES, _TRADE, _CODES, _ALIASES)
_NAMES = _closed(MAKES, MODELS)
# Without the names of engines and trims: "Allison" can be a customer, and "ZF-123" a part.
_PLAIN = _PLAIN_WORK | _closed(MAKES, MODELS, _VEHICLE)
_WORK = _PLAIN_WORK | _closed(_NAMED)
_CARS = _closed(MAKES, MODELS, _VEHICLE, _TRIMS, _ENGINES, _CODES, _NAMED, _TRADE)
_LINKING = _closed(_SMALL)
_OF_AN_ENGINE = frozenset(_SIZES.split())
_ENGINE_WORDS = _closed(_ENGINES)
# "Rebuild 350", and not "clutch kit 350", which is a price.
_BEFORE_ENGINE = (
    _closed(_DOING, _ENGINES, _CODES, _NAMED) | _NAMES | {"a", "an", "the", "of", "with", ""}
)
# "Dana 44" and "cylinder 4".
_LABELS = {"bank", "cyl", "cylinder", "dana", "dot", "grade", "sae", "stage", "type"}
_AFTER_COUNT = {"in", "new"}
# What a shop has more than twelve of, or names by a number: "24 valves", "918 springs". The number
# of an "89 clutch kit" is a price.
_MANY = """amp amps bolt bolts cam camshaft cc cfm degree degrees duration gallon gallons gear
    gears grit mix head heads injector injectors lb lbs lift lug lugs mm nut nuts plug plugs psi
    rocker rockers rod rods spline splines spring springs stud studs tooth transmission trans valve
    valves"""
_FEW = """two three four five six seven eight nine ten eleven twelve"""
_AMOUNTS = """zero thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty
    fourty fifty sixty seventy eighty ninety hundred hundreds thousand thousands grand million half
    dozen couple buck bucks dollar dollars cent cents"""
_GEARS = """2.73 3.07 3.08 3.15 3.21 3.23 3.27 3.31 3.36 3.42 3.45 3.50 3.54 3.55 3.70 3.73 3.89
    3.90 3.91 3.92 4.09 4.10 4.11 4.27 4.30 4.33 4.44 4.56 4.88 5.13 5.29 5.38 5.71"""
_SPOKEN = """at do done go me my our she he his her him us usd we what you"""
_COUNTED = _closed(_MANY, _ENGINES)
_COUNTS, _RATIOS = frozenset(_FEW.split()), frozenset(_GEARS.split())
_NUMBER_WORDS = _COUNTS | {*_AMOUNTS.split()}
SMALL_WORDS = frozenset(_SMALL.split())
TRADE_WORDS = _PLAIN_WORK - _LINKING
_ORDINARY = _WORK | {*_SPOKEN.split()}

_ALLOWED = re.compile(r"[a-z0-9 .,;:&+'\"()/-]*")
_DOT = re.compile(r"\.(?![\d\s),]|$)|(?<=[^\d\s(])\.(?=\d)")
_TOKEN = re.compile(r"\d*\.\d+[a-z]*|[a-z0-9]+")
_TRUCK = re.compile(r"\b(silverado|sierra|ram) ([1-6]500)(?:hd)?\b")
_JOINED = re.compile(r"(?<![a-z0-9])[a-z0-9]++(?:-[a-z0-9]++)+")  # T-56 and T56
_THOUSANDS = re.compile(r"\d,\d{3}")
_INCHES = Decimal("61.02")  # cubic inches in a liter
_CLAUSE = re.compile(r"[;!?\n]|[.,](?=\s|$)")
_YEAR, _LITERS = re.compile(r"(?:19|20)\d\d"), re.compile(r"\d\.\d")
_PRICE = re.compile(r"\$\s*[\d,.]+|\b(?<![\d,.])[\d,.]++\s*(?:\$|dollars?|bucks?|usd|cad)(?![a-z])")
# "Sells at 45.50", "it's 89" and "913 for the kit". A size, "for 4 pads" and "a 350 is" are none.
_NUM = r"(?<![\w.,$-])(?!\d\.\d(?!\d))(\d[\d,]*(?:\.\d+)?)(?![\w-]|[.,]\d)"
_STOPS = r"(?=\s*(?:$|[^\w\s/-]|(?:and|but|for|each|apiece|plus|with|on|to|if|or|per|a)\b))"
_CHARGED = re.compile(
    r"\b(?:sell|sells|sold|selling|prices?|priced|costs?|charged?|charges|pays?|paid|owe[sd]?)\b"
    rf"[^\d;!?\n]{{0,25}}{_NUM}{_STOPS}"
    rf"|\b(?:at|is|was|are|be|it's|that's|for)(?: (?:about|around|only|just))? {_NUM}{_STOPS}"
    r"|(?<![\w.,$-])(?!\d\.\d(?!\d))(\d[\d,.]*\d)(?= (?:for|each|apiece|plus|with|per)\b)"
)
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
        self._charged: set[str] = set()
        for message in messages:
            said = _PRICE.sub(" ; ", message)
            for price in _PRICE.findall(message):
                for number in re.findall(r"\d[\d,]*(?:\.\d+)?", price):
                    self._charged |= {*_tokens(number), number.replace(",", "")}
            self._charged |= {
                token
                for match in _CHARGED.finditer(said)
                for number in match.groups()
                for token in _tokens(number or "")
            }
            said = _CHARGED.sub(lambda match: re.sub(r"\d[\d,.]*", " ; ", match[0]), said)
            tokens = _tokens(said)
            for clause in _CLAUSE.split(said):
                self._pairs |= set(pairwise(_tokens(clause)))
            joined = (word.replace("-", "") for word in _JOINED.findall(said))
            self._words |= {form for word in (*tokens, *joined) for form in _forms(word)}
            years = re.findall(r"(?<![\w.,$/-])'?(\d\d)(?= [a-z])", said)
            self._words |= {f"{'20' if int(year) < 50 else '19'}{year}" for year in years}
        # "RX 350" is also RX350, and "zorb lax" is also zorblax. But "kit 680" is no word.
        self._joined = {a + b for a, b in self._pairs if self._is_one_word(a, b)}

    def _is_one_word(self, a: str, b: str) -> bool:
        if a.isalpha() and b.isalpha():
            return len(a + b) > 4
        letters = a if a.isalpha() else b if b.isalpha() else ""
        # A Lexus has models such as "IS 250", and _LETTERED knows them.
        return 0 < len(letters) < 4 and letters not in _ORDINARY and self._is_mixed(a + b)

    def has(self, word: str) -> bool:
        forms = _forms(word)
        return not (forms.isdisjoint(self._words) and forms.isdisjoint(self._joined))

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
        words = self._words_in(text, lambda word: word in _WORK or self._is_work(word, "", ""))
        return words is not None and all(
            (word in given and word not in self._charged)
            or _known(word, _WORK)
            or self._is_work(word, before, after)
            for before, word, after in zip(["", *words], words, [*words[1:], ""], strict=False)
        )

    def allows_vehicle(self, text: str) -> bool:
        """The same for the vehicle, with one year and one engine that they didn't write."""

        def is_name(word: str) -> bool:
            return word in _CARS or (self.has(word) and not word.isdigit() and self._is_mixed(word))

        if "lexus" in text:
            text = _LETTERED.sub(" ", text)
        words = self._words_in(text, is_name)
        if words is None or sum(bool(_YEAR.fullmatch(word)) for word in words) > 1:
            return False
        liters = {Decimal(word) for word in words if _LITERS.fullmatch(word)}
        engines = 0
        for before, word, after in zip(["", *words], words, [*words[1:], ""], strict=False):
            if _YEAR.fullmatch(word):
                continue
            if word in self._charged and not self.has(word):  # only a price of the owner's
                return False
            if _LITERS.fullmatch(word):
                continue
            if word.isdigit():
                if self._is_model(before, word):
                    continue
                engines += 1
                if not self._is_engine(word, before, after, liters):
                    return False
            elif (word in _NUMBER_WORDS and word not in _CARS) or (
                not _known(word, _CARS)
                and not (self.has(word) and (word.isalpha() or self._is_mixed(word)))
            ):
                return False
        return len(liters) < 2 and engines < 2

    def _is_model(self, before: str, number: str) -> bool:
        """Mazda 3, F 350 and Ram 1500, or one that the owner said just like that."""
        if number in _TRUCKS.get(before, "").split() or (len(number) > 3 and number in _NAMES):
            return True
        said = (before, number) in self._pairs and number not in self._charged
        return said and len(number) < 4 and before in _NAMES

    def _is_engine(self, size: str, before: str, after: str, liters: set[Decimal]) -> bool:
        """An engine in cubic inches, which has to be the same as the one in liters."""
        if size not in _OF_AN_ENGINE:
            return False
        if self.has(size) and after in _ENGINE_WORDS:  # a 408 stroker that was a 5.7
            return True
        if liters:
            return all(abs(one * _INCHES - int(size)) < 4 for one in liters)
        return after in _CARS or before in _CARS or bool(_YEAR.fullmatch(before))

    def _words_in(self, text: str, known: Callable[[str], bool]) -> list[str] | None:
        """The words, where one like "T-56" that is known is left out. None if it has odd signs."""
        if not _ALLOWED.fullmatch(text) or _DOT.search(text) or "//" in text:
            return None
        if _THOUSANDS.search(text):
            return None

        def joined(match: re.Match[str]) -> str:
            whole = match[0].replace("-", "")
            if _is_plate(whole) and whole not in _WORK | _CARS:
                return "="
            return " " if known(whole) else match[0]

        text = _JOINED.sub(joined, text)
        return None if "=" in text else self._together(_tokens(text))

    def _together(self, words: list[str]) -> list[str]:
        """The words, with "RX 350" as one if the owner wrote RX350."""
        made: list[str] = []
        for word in words:
            whole = made[-1] + word if made else ""
            if whole in self._words and (whole.isalpha() or self._is_mixed(whole)):
                made[-1] = whole
            else:
                made.append(word)
        return made

    def _is_mixed(self, word: str) -> bool:
        """LS3, 4L60E, 328i, T56 or 4.030, and no QVX30110 or 45.50."""
        if re.fullmatch(r"[\d.]+k", word):  # an amount
            return False
        if "." in word:
            size = r"1?\d\.\d|\d?\.\d{3}|\d{1,2}\.\d{1,3}[a-z]{1,2}"
            return word in _RATIOS or bool(re.fullmatch(size, word))
        mixed = re.search("[a-z]", word) and re.search(r"\d", word)
        return bool(mixed and len(word) <= 8 and not re.search(r"\d{4}", word)) and not _is_plate(
            word
        )

    def _is_work(self, word: str, before: str, after: str) -> bool:
        """Whether this word or number is the owner's own, and no price or address."""
        if not self.has(word):
            return False
        # "4 pads" and "2 new rotors", and not "12 Oak"
        counts = after in _AFTER_COUNT or (_known(after, _WORK) and not _known(after, _LINKING))
        beside = after in _COUNTED and (word, after) in self._pairs
        if word in _NUMBER_WORDS:
            return word in _COUNTS and counts
        if word.isalpha():
            return True
        if _YEAR.fullmatch(word):  # from a 2007 Silverado
            return _known(after, _NAMES)
        if not word.isdigit():
            return self._is_mixed(word) or beside
        if len(word) < 3:
            whole = after.isdigit() and len(after) < 3 and (word, after) in self._pairs  # 7/16 inch
            label = (before in _LABELS or before == "all") and (before, word) in self._pairs
            return whole or label or (counts if int(word) < 13 else beside)
        if len(word) == 3 and word in _OF_AN_ENGINE:
            return after in _ENGINE_WORDS or before in _BEFORE_ENGINE or beside
        return len(word) == 3 and beside  # "918 springs"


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
        if not _known(word, _PLAIN):  # "heat shield" doesn't name Pat Shields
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


def is_part_number(code: str) -> bool:
    """Whether the number of an item in the parts list is one, and not only its name.

    "6205" and "PH 8A" are, however everyday they look. "DOT 4 fluid" and "Thermostat" aren't.
    """
    words = re.findall(r"[a-z]+", code.casefold())
    is_name = " " in code.strip() and any(
        len(word) > 1 and _known(word, _PLAIN | _EVERYDAY) for word in words
    )
    return (bool(re.search(r"\d", code)) and not is_name) or not is_everyday(code)


def is_everyday(code: str) -> bool:
    """Whether this text in a description is no part number, though it has a digit or a dash."""
    code = code.casefold().strip()
    bare, usual = re.sub(r"[\W_]", "", code), _PLAIN | _EVERYDAY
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


_ANOTHER = re.compile(
    r"\b(?:another|new|next|second|third|other|different) (?:new )?(?:one|car|truck|van|vehicle"
    r"|quote|estimate|job|customer)\b"
)
# "Yes, replace it" names no job.
_NO_JOB = _closed(_SMALL, _DOING, _TRADE)


def is_begun(before: Iterable[str], now: Iterable[str], messages: Iterable[str]) -> bool:
    """Whether the owner's messages since the last search ask for a new quote with this job.

    They name its work or its vehicle, or say that there is another one.
    """
    old, new, messages = set(before), set(now), tuple(messages)
    told = Told(messages)
    if any(_ANOTHER.search(message) for message in messages):
        return True
    if new - old:
        return is_named(old, new, messages)
    return any(told.names(word) for word in new - _NO_JOB)


def names_another_car(label: str, car: Car) -> bool:
    """Whether the name of a past job without a vehicle has another make or model than this one.

    "Mustang Clutch Job" is nothing for a Ranger. A word such as "Fit" or "Focus" can be either, so
    only a name that is no plain word of the trade counts.
    """
    if not (car.make or car.model):
        return False
    said = {word for word in re.findall(r"[a-z0-9]+", label.casefold()) if word.isalpha()}
    cars = {word for word in said & _NAMES if len(word) > 3} - _PLAIN_WORK
    return bool(cars) and cars.isdisjoint(re.findall(r"[a-z0-9]+", car.text().casefold()))


_PARTS_ONLY = re.compile(
    r"\b(?:parts? only|only (?:the )?parts?|just (?:the |some )?parts?(?!\w| and\b)"
    r"|(?:no|without|skip the|don't need|not doing the) (?:labou?r|install(?:ation)?)"
    r"|over the counter|(?:he|she|they)(?:'s| is|'re| are)? (?:doing|installing|putting)"
    r" (?:it|them|those|these|that|the (?:work|labou?r|install(?:ation)?|job))\b)"
)


def is_parts_only(message: str) -> bool:
    """Whether the owner says that nobody at the shop does the work."""
    return bool(_PARTS_ONLY.search(message.casefold().replace("\u2019", "'")))
