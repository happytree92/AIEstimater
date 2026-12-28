# Proof for each change

The [roadmap](../ROADMAP.md) says when a milestone is done. This page says how to prove each change in it **without an AI key,** in tests that run in CI. Copy the row into the agent's brief. A scripted stand-in plays the AI, as in `tests/integration/test_quote_chat.py`.

| Change | A test shows that |
|---|---|
| **2.1** Show numbers | Years, sizes, quantities, part numbers, the owner's own numbers, and hours from any past job all show. A spec, size or other number that no record, setting or message holds shows with "not checked". Every dollar amount the AI writes is still removed, and so are hours, rates and percentages for the quote that nobody gave. A chat about an F-150 is titled with "F-150". |
| **2.2** Who is talking | The prompt says that the user runs the shop, and asks for two questions at most. Suggested replies come from a fixed list of things the app can do. "Labour" appears nowhere the user looks. How it reads is checked live. |
| **2.3** The vehicle | A 2014 F-150 job labelled `2-front-brakes-2014-f150-invoice` is not the same vehicle as a 2016. A job labelled `Invoice_1042` is found by its fields. The migration only adds, and works both ways. Jobs without the fields still open. |
| **2.4** Labor rows | "Shop labour", "Labor" and similar rows import as hours. A job with an unknown row can't be approved. Jobs approved before this are listed for a check and break nothing. |
| **2.5** Suggestions | The first reply to "Need a clutch in a 2015 Mustang GT" has a full total, with 11 hours marked and the job named. Nothing comes from an unrelated job. **No PDF, from the chat or the workspace, until the owner accepts the quote.** An older version shows the value as missing. |
| **2.6** Ordinary answers | The reply score is at least 108 of 120, with none misread. These land on the right line: "2.5 hours, same parts as the 2014 one", "4 hours like last time", "12 each, that's my cost", "cam costs me 450, spring kit 380, tune is 600 to the customer", "the machine shop costs me $1400". Four protections have tests: numbers match whole, one price is never charged on two lines, a total for several is never multiplied, and a listed or past price never lands on a different part (`same_item`). |
| **2.7** Never lose an answer | With no tax rate or markup set, the chat asks, uses the owner's answer for this quote, and keeps the "$40 and 10 hours" given before. Labor is taxed only if the setting says so. A fitment problem blocks the PDF. A ten-digit part number shows. |
| **3.0a** Look it up | With a scripted search: findings show with their links, and one without a link says "not checked". A dollar amount or hours in a finding never reach the quote. A customer's name, phone number, e-mail address, VIN or plate never goes into a search. The search shows word for word. A job with the same work on the same model on record isn't searched unless the owner asks. At the limit, or when the search fails, the quote goes on and says so. |
| **3.0b** Own job lists | A saved list starts the next quote for the same work with its parts, without a price of its own. A list for another engine says so. |
| **3.1** Sections | Section subtotals add up to the total, in the chat and on the PDF |
| **3.2** Labor and outside work | 18 and 14 hours stay on two lines. $1,400 of outside work at its own 10 % is $1,540.00, while parts keep theirs. |
| **3.3** "If needed" lines | They show a price and are left out of the total. An older version finds no price on them, so it asks. |
| **3.4** Prices in one message | Ten prices land on ten lines. An unclear one is asked about, and none lands on the wrong line. |
| **3.5** Two versions and a budget | The second version keeps every price already given. What is left is the budget minus the total, including when it is overspent. |
