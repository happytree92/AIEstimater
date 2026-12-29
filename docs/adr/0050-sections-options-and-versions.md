# ADR-0050: Sections, "if needed" lines, versions and a budget

- Status: Proposed
- Date: 2026-12-28T22:25Z
- Decided by: Owner (that they are built, D-107), Agent-proposed (how)
- PR: pending

## Context
Cam, rebuild and stroker jobs need more than one list of lines: groups with a subtotal, work that is done outside with its own markup, parts that may turn out to be needed, and a second version at another price. Release 0.13.0 must be able to open every quote saved with them, and must ask instead of pricing it differently.

## Options considered
1. **New kinds of line,** such as "option". Clear, but 0.13.0 can't read them, so going back would break a quote.
2. **Optional fields on the lines there are.** 0.13.0 ignores them. What must not be counted there has to leave its old field empty.

## Decision
Option 2. The engine changes once, to `manual-4`. A quote that uses nothing new gets the same amounts as before.

- **Sections:** a line may name its section. The engine adds up a subtotal for each. Lines without one stand under "Other". They add up to the subtotal of the quote. Names that differ only in case are one section. Moving a line needs no new yes, because no price changes.
- **Labor:** several labor lines are several lines. Nothing new is stored.
- **Outside work** is a service with a cost and its own markup. The owner's words must name that line, or answer a question about it. A markup that was given for one line is marked on that line, also while it waits for its cost, and a later markup for the quote doesn't change it. 0.13.0 ignores the mark and reads the same percentage.
- **"If needed":** price, cost, hours and suggestions of such a line move into one field of their own, and the usual ones stay empty. 0.13.0 finds no price and asks. The engine prices the line apart: it is in no subtotal, tax, card fee or total. Only the owner's words set or remove the mark in the chat, and they are kept with it. The app reads them with a closed grammar: a line moves only if every word of the clause is known, and otherwise the chat asks. Either change needs a new yes. A line without a price stops neither the total nor the PDF. It is left off the PDF, because a blank reads as free, and the chat and the page say so. A quote with only such lines has no total. A part that the customer supplies can't have the mark: 0.13.0 would show it at 0.00 anyway.
- **A second version** is a copy of the whole stored quote in the same chat, with a name. Changes and a "yes" go to the newest one. The older one stays as it is.
- **Budget:** one amount on the quote, read only from words that call it a budget. What is left is the budget minus the total with tax and card fee, below zero if overspent. It is never on the PDF, and a number called a budget is never a price.

## Consequences
One place, `Entry.counts`, decides what counts. The values are set aside only in what is saved: `Entry` moves them when it is written and moves them back when it is read. So the code that reads a line's price needs no second place to look, and none can forget it. 0.13.0 drops the mark when it saves the quote. It can fill an empty line with a new suggested price if the vehicle or the work changes there, marked as such and with a new yes. We would know that this was wrong if an "if needed" amount ever reached a total.

## Defaults until the Owner says otherwise
The customer sees section subtotals. "If needed" prices are on the PDF, before tax, marked as not in the total. Outside work gets the shop's markup unless the owner gives one.
