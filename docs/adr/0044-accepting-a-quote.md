# ADR-0044: What counts as the owner's yes to a quote

- Status: Accepted
- Date: 2026-12-23T17:40Z
- Decided by: Agent-proposed, Owner-approved in advance (milestones 1 to 3, D-096)
- PR: roadmap change 2.5a
- Changes: builds the "Accepting" part of ADR-0042

## Context

A quote from the chat holds values that nobody typed: hours and prices from past jobs, and quantities that the AI picked. ADR-0042 lets them count in the total, marked, and says that the owner accepts the quote before there is a PDF. It leaves open how the app knows that a "yes" is about this quote, and what happens after a change.

## Options considered

1. Trust the AI's reading of a "yes". Simple, but a yes to "Should I add a flywheel?" could accept the whole quote.
2. Accept only with a button in the workspace. Certain, but the owner has to leave the chat for every quote.
3. The AI says that the reply is a yes and quotes the words. Code checks that the yes can only be about the quote on screen. The workspace has a button as well.

## Decision

Option 3.

- A suggested value has its own field, `suggested`, and the real field stays empty. `needs_acceptance` marks a quote that the chat changed and nobody accepted. One function, `Document.for_customer`, is the gate before every PDF and every frozen export.
- The tool `accept` takes the owner's exact words from their latest message, for the whole quote or for named lines. It accepts nothing unless
  - the latest message is nothing but a yes (`estimator.tools.agreed`). It is closed by default: the message has to be built from a short list of phrases, such as "looks good" or "go with that". Any other word, number or question is no yes. A list of single words was tried first, and "Please confirm the total" got through it. For named lines this holds for the clause around the words, which may also name the line and its number. If it names none of the lines, the whole message has to be a yes;
  - the assistant's last reply had this very quote in it, with the same lines, amounts and total;
  - nothing changed since. `estimates.shown_generation` holds the version that the chat drew last.
- After a refusal the quote is shown again, so the next yes counts.
- What the chat changes about the lines, vehicle, rate, tax or card fee needs a new yes. The customer's name doesn't. The owner's own edits in the workspace don't either.
- A page never decides whether a saved quote is accepted. The server keeps its own record.

## Consequences

- Easier: the first quote can have a full total, and the owner answers "looks good".
- Harder: every new way to make a PDF has to go through the gate, and a new route that writes a quote needs a case in `test_suggested_quotes.py`. A test lists the routes.
- A yes to named lines settles only those. The quote itself always needs its own yes, because a price from the parts list or the vehicle may still be wrong.
- A yes may be refused although it was meant for the quote, for example after another question, or in "It's high but go with that". That costs one more reply, and never lets a value through.
- Migration 0012 adds one nullable column. 0.10.1 runs on it, and shows a suggested value as missing.
- Known limits: whether "yes" answers the quote or a question in the same reply is still the AI's reading. **Save a copy** in the workspace trusts the page's mark.
- How we would know this was wrong: in the live conversations a quote is accepted that the owner didn't mean, or a plain yes is refused more than once.
