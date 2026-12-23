# Requirements

What the app must do, with a pass or fail for each. The goal and what we are not building are in [`GOAL.md`](../../GOAL.md). Numbers marked "proposed" are the agent's, and stand unless the Owner changes them.

**User:** one shop owner. **Musts** are milestones 0 to 5 and 9. **Shoulds** are 6 to 8.

## Key journeys

| # | Given | When | Then | Milestone |
|---|---|---|---|---|
| J1 | Similar jobs and parts are on record | The owner describes an ordinary job | The first quote is full, with every suggestion marked and its source shown | 2 |
| J2 | The app suggested 11 hours | The owner writes "yeah, use that" | The quote uses 11 hours, and the total is exact | 2 |
| J3 | Nothing similar is on record | The owner describes a job | The line stays blank, the app asks, and it makes up nothing | 2 |
| J4 | A finished quote | The owner writes "he's bringing his own pump" | The pump costs nothing, the labor stays, and no other line changes | 2 |
| J5 | A cam swap or engine rebuild | The owner gives prices, several labor times and outside work | The quote has sections and reaches a total | 3 |
| J6 | A quote with everything priced | The owner accepts it | The PDF is there, with no second sign-in and no other work | 4 |
| J7 | Hundreds of past invoices | The owner loads the export | They are ready to use, and only doubtful ones need a look | 5 |

## Quality targets (ISO/IEC 25010:2023)

| Quality | Target | Last measured |
|---|---|---|
| Functional suitability | The three measures in `GOAL.md`. Totals exact to the cent. | 4 of 4 finished totals exact |
| Performance | An ordinary reply in 15 seconds, a big job in 45 (proposed). The same with 30,000 parts and 2,000 jobs. | 2 to 31 seconds, small lists |
| Reliability | No answer or quote is ever lost. A rollback takes under 5 minutes (proposed). | An answer was lost in the live test. Rollback took 9 seconds on a test machine. |
| Compatibility | One OpenAI key, Portainer, and exports from QuickBooks Online | Works, except the exports |
| Interaction | Usable on a phone and a computer. WCAG 2.2 AA for our own pages and the PDF. | The quote table is cut off on a phone |
| Security | OWASP ASVS 5.0 level 1 now, and level 2 for access and data protection before real records (proposed) | See [`security.md`](../security.md) |
| Maintainability | Coverage 95 % on the engine and 80 % overall. Pull requests under about 400 lines. | 100 % and 96 %. The last two were 1,711 and 771 lines. |
| Flexibility | Runs on amd64 and arm64. Moving to a new machine takes a backup and one file. | Both images build and run |
| Safety | No engine spec without a source or a "not checked" mark | Specs are hidden today |
| Cost | Under $0.25 of AI for an ordinary quote and $1 for a big one (proposed) | 2 to 6 cents, and 16 cents |

## Personal data

Customer name and address, vehicle, and anything typed in the chat. Only invented records are allowed until milestone 5 is done. How long real ones are kept, and what may go to the AI provider, are Owner decisions in [`HANDOFF.md`](../HANDOFF.md).
