"""Messages of an invented shop owner that hold no supplier cart. Some look a little like one."""

ORDINARY = (
    "Replace the clutch on a 2015 roadster",
    "Brakes : pads $89",
    "Brakes: pads $89, rotors $64 each",
    "keep the subtotal under $900",
    "The subtotal is $412.50, is that right?",
    "Subtotal looks high. What is in it?",
    "kit runs me 285, flywheel's 320 to the customer, figure 9 hours",
    "Pads cost me $42.50 and I sell them for $80.00",
    "2 pads at $42.50, total $85.00",
    "Price $40, quantity 2, total $80",
    "The price and the total don't match",
    "Price and total?",
    "What is the total price?",
    "Total $1,155.00 sounds fine",
    "Engine : oil and filter, $89",
    "Suspension : both front struts for $310",
    "Engine: 5.0L V8",
    "Job: brakes. Parts: pads $89.00, rotors $64.00. Labor: 2 hours",
    "Remove the pads line, they cost $40.00",
    "The pads are $40.00. Remove the old price.",
    "$85.00 remove it",
    "Put it in the cart for $30",
    "My cart had a wheel fall off, how much is a caster? $12.00?",
    "I filled a shopping cart at the parts store for $212.40, brake parts",
    "I bought the pads at rockauto.com for $42.50",
    "RockAuto wants $42.50 for the pads and $12.99 shipping",
    "Is rockauto cheaper than my list?",
    "The cart ID is in the link, isn't it?",
    "For more info call me, the pads are $40.00",
    "Send me Info\nand use $40.00 for the pads",
    "Pads $42.50\nRotors $64.00\nHardware kit $9.99",
    "- Pads: $42.50\n- Rotors: $64.00\n- Total: $106.50",
    "1. water pump $61.20\n2. thermostat $18.25\n3. coolant 2 gal at $14.00",
    "4 plugs at 12 each",
    "knock 40 off the kit",
    "make it 30",
    "tax 8.25%, labor rate 130, 30% markup",
    "Use 2 hours for the rear brakes. The customer has the pads, worth $40",
    "Looks good",
    "yes, use $680.00",
    "440 to 460",
    "The core charge is $15.00",
    "Core charge $15.00, price $89.00, quantity 1",
    "Quantity 2",
    "Part number SB1234, price $42.50, need 2",
    "2015 DEMOCAR ROADSTER 5.0L V8",
    "2015 DEMOCAR ROADSTER\nfront pads $42.50\n2 hours",
    "Customer: walk-in\nVehicle: 2015 DEMOCAR ROADSTER\nPads $42.50\nTotal $42.50",
    "Belt Drive : Serpentine Belt",
    "Do you also need a tensioner?",
    "What did similar jobs need that is not on this quote?",
    "Add the card fee",
    "Shipping was $12.99",
    "No shipping",
    "See https://www.example.com/brakes for the torque, price is $20.00",
    "The error says request 0123456789abcdef",
    "Water pump on a 2018 Truckline 1500 5.3, water pump 1500",
    "The bearing costs me $40 and use 10 hours",
    "Quote the pads at $80.00, rotors at $120.00 and labor at $130.00 an hour",
    "Fits front or rear? The front pads are $42.50, the rear $38.00",
    "Old quote: pads $80.00, labor $260.00, tax $28.00, total $368.00",
    "Parts $106.50\nLabor $260.00\nTax $30.24\nTotal $396.74",
    "| Part | Price |\n| --- | --- |\n| Pads | $42.50 |\n| Rotors | $64.00 |",
    "| Item | Qty | Price | Total |\n|---|---|---|---|\n| Pads | 2 | $42.50 | $85.00 |",
)

INVOICES = (
    "Invoice 1042\nDEMO GARAGE\nItem Qty Price Amount\nBrake pads 2 $42.50 $85.00\n"
    "Labor 2.0 $130.00 $260.00\nSubtotal $345.00\nTax $28.46\nTotal $373.46",
    "Description\tQuantity\tPrice\tTotal\nBrake pads\t2\t$42.50\t$85.00\n"
    "Rotor\t2\t$64.00\t$128.00\nSubtotal\t$213.00\nSales tax\t$17.57\nTotal\t$230.57",
    "Brake pads\n2\n$42.50\n$85.00\nRotor\n2\n$64.00\n$128.00\nSubtotal\n$213.00\nTotal\n$213.00",
    "| Item | Description | Qty | Rate | Amount |\n| --- | --- | --- | --- | --- |\n"
    "| SB1234 | Brake pads | 2 | $42.50 | $85.00 |\n| LABOR | Fit pads | 2 | $130.00 | $260.00 |\n"
    "|  |  |  | Subtotal | $345.00 |\n|  |  |  | Total | $345.00 |",
    "| Description | Qty | Price | Total |\n| --- | --- | --- | --- |\n"
    "| Water pump |  | $61.20 |  |  |\n| Coolant | 2 | $14.00 | $28.00 |\n\n"
    "| Subtotal | $89.20 |\n| Tax | $7.36 |\n| Total | $96.56 |",
    "ESTIMATE\nVehicle: 2015 DEMOCAR ROADSTER\nEngine: 5.0L\nParts: $213.00\nLabor: $260.00\n"
    "Subtotal: $473.00\nShop supplies: $20.00\nTotal: $493.00",
    "Parts list\nSB1234  Brake pad  2  $42.50\nK0601  Belt  1  $18.25\n"
    "77-104  Water pump  1  $61.20",
    "Part No,Description,Price\nSB1234,Brake pad,42.50\nK0601,Serpentine belt,18.25",
)

QUOTES = (
    "### Quote #12 · 2015 DEMOCAR ROADSTER\n\n| | Item | Qty | Price | Amount | Price from |\n"
    "|---|---|---:|---:|---:|---|\n"
    "| 1 | Clutch kit (QVX-30110) | 1 | $680.00 | $680.00 | Parts list |\n"
    "| 2 | Engine : Oil Filter | 1 | $9.00 | $9.00 | Parts list |\n"
    "| 3 | Throwout bearing | 1 |  | **needs your price** |  |\n\n"
    "Subtotal $689.00  \nTax 10 % $68.90  \n**Total $757.90**\n\n"
    "_Saved as a draft. The app worked out every amount._",
    "| 1 | Clutch kit (QVX-30110) | 1 | $680.00 | $680.00 | Parts list |",
    "| 2 | Throwout bearing | 1 |  | **needs your price** |  |",
    "Why is this one so high?\n\n| 1 | Clutch kit | 2 | $340.00 | $680.00 | Parts list |",
)
