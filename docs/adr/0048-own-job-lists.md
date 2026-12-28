# ADR-0048: The shop's own job lists

- Status: Proposed
- Date: 2026-12-28T21:00Z
- Decided by: Owner (that the app keeps corrected lists, D-107), Agent-proposed (how)
- PR: pending

## Context
A cam swap, a rebuild or a stroker needs 15 to 30 parts. The AI writes that list anew each time, and forgets something else each time. The shop owner knows the right one. Past invoices hold it only in part, because a job is often billed in few lines.

## Options considered
1. **Let past jobs do it.** Nothing to build. But a big job is rarely billed part by part, and an unusual one spoils the next quote.
2. **A page to write lists by hand.** Clear, but it is work before the first use, and the workspace gets no new features now.
3. **Save the list from a quote that the owner has corrected in the chat.** No extra work, and the list is one that was really used.

## Decision
Option 3.

- **Saving:** the owner says so, such as "save this as my cam list". The tool takes the exact words of their latest message. Code refuses a question or a "don't", takes the name from those words, and copies the lines of the quote in this chat. Below the reply code prints what it saved: name, vehicle, work and every line, and which part numbers came from the web. Without a customer on the quote, code can't know that a word in the work is a name, so the owner has to see it.
- **What is kept of a line,** field by field: kind, name, part number, unit, a mark if only a web page named the part number (ADR-0047), and a quantity that the owner has accepted or typed. A quantity that is only suggested stays blank, and the reply says so. One that came from a saved list and hasn't changed is kept, because the owner has saved it before. A labor line, and any line counted in hours, is kept without its quantity, because that is its hours. A part that this customer supplied is kept as an ordinary part, and the reply says so.
- **What is never kept:** prices, costs, markups, hours, the customer, fees, the owner's words, and where a price came from. A name with an amount, working time, a VIN, an e-mail address, a phone number or this quote's customer in it is refused, and the reply names the line. A part number may look like a phone number. A word of the customer's name doesn't count if it is the vehicle's make or part of the work. The customer is also taken out of the work that is stored, and a vehicle with their name in it is refused. A bare number, such as "springs 450", can be a size, so it passes. The reply shows every line, so the owner can see it.
- **What a list belongs to:** its name, the work, and make, model and engine. "Cam list" for a Camaro and "cam list" for a Mustang are two lists.
- **Using it:**
  - Same work, make, model and engine, both engines known: code puts the list on a new quote by itself when it starts, and says so.
  - Otherwise code prints which lists there are, by name and vehicle, and that the owner can say "use my cam list". It asks no yes-or-no question, because a "yes" could be taken for accepting the quote. If two lists fit those words, or the work and vehicle, it asks which. For "use my cam list", the one for the quote's own make, model and known engine goes first, and it asks only if that leaves none or several. A name that is exactly the same goes before one that only contains it. If they name a vehicle that isn't the list's, nothing is added, and the reply says which list there is.
  - If there is no list for this work, the chat says so once, if any list exists.
  - A quote holds up to 200 lines. If a list doesn't fit, none of it is added, and the reply says so. A stored list that can't be read or added never stops a new quote.
- **What the lines get:** prices as every other line does, or a question. Every quantity from a list is a suggestion, also a 1, until the owner accepts it (ADR-0042). Lines go through the same steps as added ones, so a price that waits for the owner keeps waiting.
- **Lines already there:** skipped if the part number or the plain name is the same. The reply names what was skipped, and what may be there twice, also when the two lines come from two lists. A list that was used on this quote isn't used again unless the owner asks, so a part that they took off doesn't come back.
- **Another vehicle:** part numbers stay only for the same make and model with the same known engine, whatever the year. Otherwise they are taken off, also out of the names, and the reply says "this list was made for a 2010 Chevrolet Camaro 6.2L, check what fits". Each line remembers the list it came from, so the same happens if its vehicle is corrected later, in the chat or on the page. A price that the parts list gave for such a number goes with it, and the line asks again. A price from the owner stays.
- **Correcting it:** the owner changes the quote and saves again under the same name for the same vehicle. The newest counts. The older one stays in the database.
- **Ending it:** "forget my cam list" sets it aside. It needs the full name, and the vehicle if two lists have that name. Any other word in the message, such as "delete the cam list parts", changes nothing, and the reply says so. Nothing is deleted.
- **Storage:** one new table, `job_lists`, that is only added to: id, name, work, vehicle, lines, whether it was set aside, and when. No uniqueness rule. A lock while comparing and saving keeps two chats apart, and saving the same list twice adds nothing. 0.13.0 ignores the table, so going back needs no downgrade. A downgrade of the database would delete the lists. The backup holds them.
- **Research (ADR-0047):** a list for the same work, make, model and known engine means no search, unless the owner asks for one.

## Consequences
The second cam quote starts complete. A wrong part in a list comes back each time until somebody corrects it, so the chat always says that a list was used. We would know that this was wrong if owners don't save lists, or save them and don't take the offer.
