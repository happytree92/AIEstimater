"""Ten invented pages in the ways such pages look. No provider's page was used."""

from collections.abc import Mapping
from io import BytesIO
from types import MappingProxyType
from typing import NamedTuple

from reportlab.pdfgen.canvas import Canvas

from estimator.workspace.vehicle import Car

MUSTANG = Car(year=2015, make="Ford", model="Mustang GT", engine="5.0L")
TRUCK = Car(year=2012, make="Chevrolet", model="Silverado 1500", engine="5.3L")
CIVIC = Car(year=2010, make="Honda", model="Civic", engine="1.8L")


class Sample(NamedTuple):
    car: Car
    text: str
    hours: dict[str, str]
    parts: dict[str, tuple[str, str]]  # the number and the quantity
    fluids: Mapping[str, str] = MappingProxyType({})


CLUTCH = Sample(
    MUSTANG,
    """
2015 Ford Mustang GT V8-5.0L
Clutch: Service and Repair

Labor Times
Operation                                 Skill   Standard   Warranty
Clutch assembly, replace                  B       4.6        3.4
   Includes: Remove and install transmission, resurface flywheel, bleed clutch.
Flywheel, replace                         B       5.1        3.9
Transmission, remove and install          B       3.8        2.9
Clutch master cylinder, replace           B       1.2        0.9

Parts
Description                     Part number       Qty    List price
Clutch disc                     QVX-7550-A        1      $212.40
Pressure plate                  QVX-7563-B        1      $318.00
Flywheel bolt                   QVX-6379-C        8      $4.15

One-time-use parts
Flywheel bolts (8)
Pressure plate bolts (6)

Fluids
Transmission fluid              2.7 qt
Brake and clutch fluid          1 pint
""",
    {
        "Clutch assembly, replace": "4.6",
        "Flywheel, replace": "5.1",
        "Transmission, remove and install": "3.8",
        "Clutch master cylinder, replace": "1.2",
    },
    {
        "Clutch disc": ("QVX-7550-A", "1"),
        "Pressure plate": ("QVX-7563-B", "1"),
        "Flywheel bolt": ("QVX-6379-C", "8"),
        "Pressure plate bolts": ("", "6"),
    },
    {"Transmission fluid": "2.7 qt", "Brake and clutch fluid": "1 pt"},
)

PAGES: dict[str, Sample] = {
    "a clutch with two times": CLUTCH,
    "two engines on one page": Sample(
        MUSTANG,
        """
2015-2017 Ford Mustang
Labor Operations                          Hours
Water pump, replace
   2.3L Turbo                             3.1
   5.0L                                   2.4
Thermostat, replace
   2.3L                                   0.9
   5.0L V8                                1.1
""",
        {"Water pump, replace, 5.0L": "2.4", "Thermostat, replace, 5.0L V8": "1.1"},
        {},
    ),
    "engine headings": Sample(
        TRUCK,
        """
2007-2013 Chevrolet Silverado 1500
Labor times
4.8L V8
Intake manifold gasket, replace       3.3 hr
5.3L V8
Intake manifold gasket, replace       3.5 hr
Oil pan gasket, replace               6.2 hr
Parts
4.8L V8
Intake gasket set      QVX-10111
5.3L V8
Intake gasket set      QVX-10222
""",
        {"Intake manifold gasket, replace": "3.5", "Oil pan gasket, replace": "6.2"},
        {"Intake gasket set": ("QVX-10222", "")},
    ),
    "an extra time for equipment": Sample(
        CIVIC,
        """
2010 Honda Civic LX 1.8L
Labor
Operation                      Time
Alternator, replace            1.3
   With A/C, add               0.4
Drive belt, replace            0.6
""",
        {
            "Alternator, replace": "1.3",
            "Alternator, With A/C, add": "0.4",
            "Drive belt, replace": "0.6",
        },
        {},
    ),
    "labels instead of a heading": Sample(
        TRUCK,
        """
Year: 2012
Make: Chevrolet
Model: Silverado 1500
Engine: V8-5.3L
Flat rate times
Front brake pads, replace ........ 1.1 hr
Front brake rotors, replace ...... 1.5 hr
   Includes: front brake pads
Torque: caliper bracket bolts 129 ft-lb
""",
        {"Front brake pads, replace": "1.1", "Front brake rotors, replace": "1.5"},
        {},
    ),
    "only parts": Sample(
        CIVIC,
        """
2010 Honda Civic 1.8L
Parts
Item    Description              Number           Quantity
1       Water pump               QVX-19200        1
2       Water pump gasket        QVX-19222        1
3       Bolt, 6 x 25             QVX-95701        5
""",
        {},
        {
            "Water pump": ("QVX-19200", "1"),
            "Water pump gasket": ("QVX-19222", "1"),
            "Bolt, 6 x 25": ("QVX-95701", "5"),
        },
    ),
    "only fluids": Sample(
        TRUCK,
        """
2012 Chevrolet Silverado 1500 5.3L
Fluid capacities
Engine oil with filter       6.0 qt (5.7 L)
Engine coolant               16.5 quarts
Rear axle fluid              2.1 L
""",
        {},
        {},
        {
            "Engine oil with filter": "6.0 qt",
            "Engine coolant": "16.5 qt",
            "Rear axle fluid": "2.1 L",
        },
    ),
    "a wrapped list of what is included": Sample(
        MUSTANG,
        """
2015 Ford Mustang GT 5.0L
Labor times                                Hours
Timing chain, replace                      11.4
   Includes: Remove and install front cover,
   valve covers, drive belt,
   and water pump
Water pump, replace                        2.4
Valve covers, remove and install           2.1
""",
        {
            "Timing chain, replace": "11.4",
            "Water pump, replace": "2.4",
            "Valve covers, remove and install": "2.1",
        },
        {},
    ),
    "two vehicles on one page": Sample(
        CIVIC,
        """
2006-2011 Honda Civic
Labor times
Spark plugs, replace          0.7 hr
2006-2011 Honda Accord
Spark plugs, replace          0.9 hr
""",
        {"Spark plugs, replace": "0.7"},
        {},
    ),
    "new bolts and notes": Sample(
        TRUCK,
        """
2012 Chevrolet Silverado 1500 V8-5.3L
Replacement procedure
1. Disconnect the battery. Remove the 15 bolts and lower the oil pan.
NOTE: Tighten the pan bolts to 18 ft-lb in two steps.
Labor                                    Hours
Oil pan gasket, replace                  6.2
Do not reuse
Oil pan gasket             QVX-12612
Crossmember bolts (4)
\u00a9 2026 Example Information Service
""",
        {"Oil pan gasket, replace": "6.2"},
        {"Oil pan gasket": ("QVX-12612", ""), "Crossmember bolts": ("", "4")},
    ),
}


def as_pdf(text: str) -> bytes:
    """The page in a fixed-width font, as a printed one keeps its columns."""
    out = BytesIO()
    canvas = Canvas(out)
    canvas.setFont("Courier", 9)
    y = 800
    for line in text.split("\n"):
        canvas.drawString(36, y, line)
        y -= 12
    canvas.save()
    return out.getvalue()
