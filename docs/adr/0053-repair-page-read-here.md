# ADR-0053: A repair-information page is read on the owner's server and not kept

- Status: Accepted
- Date: 2027-01-02
- Decided by: Owner (build it, D-120), Agent-proposed (how)
- PR: pending

## Context
Milestone 7: hours and part numbers from one page of a repair-information service, for one quote. The roadmap sends the page to an AI that points to the words, and asks for the provider's written permission first. The Owner said "build it in" and didn't name such a permission.

## Options considered
1. Wait for the permission.
2. The AI reads the page. It is the better reader, and needs the permission.
3. **Code alone reads the page, on the owner's server.** It reads less. Chosen.

## Decision
- **The page is chosen in the workspace, not in the chat.** The chat window would keep its own copy and send its text to the AI.
- **Nothing keeps the page.** It is in memory while it is read. The route has no database. No AI gets it.
- **The page must name the quote's year, make and model,** and the engine if it names one. Otherwise nothing is used, and the owner reads why. Rows for another engine are left out and counted.
- **Code reads only what can mean one thing:** hours, part numbers, quantities, fluids, and what an operation includes. Of two times it takes the one headed "standard" or the like, never a warranty time. Other rows are counted as not read. Prices aren't taken.
- **The owner ticks what goes on the quote.** The server reads the page again and returns those rows, so no number comes from anywhere else. It refuses an operation that another one on the quote, or ticked with it, already includes.
- A ticked row fills in the open line for the same work or part, or becomes a new line, with the printed row as its private source.

## Consequences
- **A ticked row is part of the quote.** If the owner goes on in the chat, the AI sees its name, hours and part number, as with a line that they typed. The page and the other rows stay unseen.
- **The ten pages that we test with are invented.** A real page may look different, and then it gives fewer rows or none. Scans have no text and can't be read.
- The owner has to check that their provider's terms allow this use.
- No migration, and no new dependency: pypdf already reads the technical library.
- We would know that this was wrong if most real pages give no rows. Then option 2 needs the permission.
