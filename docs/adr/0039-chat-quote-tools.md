# ADR-0039: The chat builds quotes with tools

- Status: Accepted. ADR-0042 changes how past hours, unknown prices, quantities and the owner's words are handled, once built.
- Date: 2026-12-22
- Decided by: Owner (goal and scope, D-081, D-082, D-085), agent-proposed (design)
- PR: pending
- Builds on: ADR-0005, ADR-0007, ADR-0008. Refines DEVELOPER_PLAN §7.4.

## Context

The Open WebUI chat could not see the shop's records or price anything. The
plan's tools were never built. A user needs to describe a job, get a priced
quote and change it by talking. The model must never supply a price.

## Options considered

1. The plan's tools as written. The model passes quantities, and prices come
   from statistics over past invoices. A user could not give a price in the
   chat, and D-082 replaced statistics as the pricing rule.
2. Let the model pass prices and check them afterwards. Simple tools, but a
   misread or invented price would reach the quote before any check.
3. Tools that name parts, past invoice lines and the user's own words. Code
   finds every price and reads every number.

## Decision

Option 3.

- **Tools:** `find_parts`, `find_past_jobs`, `set_job`, `add_lines`,
  `change_line`, `set_price`, `set_hours`, `set_card_payment`, `show_quote`.
  They are a fixed list with strict schemas. None has a field for an amount.
- **Prices** come from the parts list by exact part, then the newest approved
  invoice that charged for the same part number. If that charge gives no exact
  price each, the user is asked, never an older invoice. Services, fees and unknown
  parts always wait for the user. Labour uses the shop rate.
- **Numbers from the user:** the model passes the exact words. Code checks that
  the user wrote them in this chat and reads the number from the user's whole
  message. It accepts a short list of plain forms: `$40`, `40 dollars`,
  `10 hours`, `two and a half hours`, or a short answer with one number. All
  other wording is refused and the user is asked again. The words on both sides
  must be on a short list too. Three review rounds showed that listing bad forms
  instead always missed some. A line with more than one item takes a price only
  if the user wrote "each", and changing its quantity asks for the price again.
  The quote shows the user's words as the source. Labour hours count only this
  way. Hours from a past job are a suggestion and stay unpriced.
- **The number must fit the line** (0.9.1, D-087). If the words around it name
  another line, several lines or something not on the quote, the app refuses. The
  same goes for "costs me" used as a selling price, or the reverse. A part or past
  item must share a word or part number with the name it is given, and is shown
  under the shop's own name for it. Each refusal asks for wording that is accepted,
  so it never traps the user.
- **Quantities** of parts may come from the model, as the plan allows. They are
  shown on the quote for the user to check. The quote points out a quantity the
  user never wrote.
- **The model never sees the shop's prices.** Tool results say "priced" or what
  is missing. Quotes shown earlier are cut out of the chat history, including in
  title and tag requests. It does see part names, job labels and what users type.
  Each reply starts with the current lines, without prices.
- **The quote** is drawn by code below the reply, from stored data. Amounts the
  model writes are removed, even ones the user typed. So are hours nobody gave,
  tables, and anything imitating the quote. Part numbers and phrases such as
  "2015 Mustang" survive. From 0.9.1 every number goes, in digits or words, unless
  the app knows it. Known numbers also include those inside item names, quantities
  on the quote, given hours and specifications such as "5.0L V8". Small number
  words such as "two questions" stay. Names the model gives to lines can't contain amounts.
- **Storage:** the chat's ID links to an ordinary draft (`estimates.chat_ref`,
  migration 0010), so the workspace can open, edit and export it.
- **Limits:** the profile caps tool rounds, total time and input size. A failed
  tool returns an error to the model and changes nothing.

## Consequences

- Easier: the founding conversation works, and every price shows its source.
- Harder: a user must state a number plainly. "Same as last time" is not enough.
- Replies appear in whole paragraphs, not word by word, so they can be checked.
- Invoice dates are not stored, so "newest" means most recently imported.
- The scripted tests prove the plumbing. How well a live model chooses parts and
  asks questions is not yet known. That needs a live run and the Owner's trial.
- We would know this was wrong if users often had to repeat numbers, or if the
  quotes needed as much correction as writing them by hand.
