# Roadmap

[`GOAL.md`](../GOAL.md) says what we are building and how we know it works. This page says what to build next, in what order, and when each part is done. [`HANDOFF.md`](HANDOFF.md) says where the work stands today. Only the Owner changes the order or a "done when" line (ADR-0041).

**Who does what:** one lead, with builders, reviewers and testers, on one milestone at a time. See [`project/team.md`](project/team.md).

**At the start of a milestone:** read its findings, check its risks in [`project/risks.md`](project/risks.md), update its size, and split it into pull requests small enough to review in one sitting.

**At the end:** the Owner's session repeats the [live conversations](project/live-conversations.md), and you compare them with the last run. Then do a check-in: score the 13 phases as [`project/STATUS.md`](project/STATUS.md) does, with the `project-lifecycle` skill if you have it, and add the result there. A milestone isn't done if any earlier result got worse.

## What the tests found

Measured on 0.10.0 with invented records and a real AI.

**What works:** the pricing engine is exact, and four of four small jobs reached the right total. The AI knows engines, asks sensible questions and never made up a price. It answers in 2 to 31 seconds. Ten test conversations cost about $0.50 at list prices. The Owner likes the chat window, so it stays.

| ID | Finding | Milestone |
|---|---|---|
| L1 | Refuses clear answers: 18 of 29 prices and hours in live tests. "The cam costs me $450" was refused twice. Only 38 of 120 ordinary messages are understood. | 2 |
| L2 | Hides correct numbers: 62 so far, and none of those checked was wrong. "The last job billed (see the quote)." Every engine spec is blanked. | 2 |
| L3 | Finds the right part or past job, then leaves the line blank without saying so | 2 |
| L4 | Reads the vehicle from an invoice's label. A 2014 truck counted as the same as a 2016. A label such as `Invoice_1042` matches no vehicle. | 2 |
| L5 | Past jobs can be approved with every row unclassified, and then their hours can't be used | 2 |
| L6 | A missing tax rate or markup stops the quote, and the answer already given is lost | 2 |
| L7 | Talks to the shop owner as if they were the customer, asks up to five questions at once, and asks for a VIN again and again | 2 |
| L8 | Chat titles read "F-[number removed]". Suggested replies offer things the app can't do. | 2 |
| L9 | No big job reached a total: 12 of 16, 16 of 19, 26 of 26 and 4 of 4 lines had no price | 3, 6 |
| L10 | One labor line and one markup for a whole engine rebuild, and no way to mark outside machine work | 3 |
| L11 | A second version of a quote loses prices that were already given | 3 |
| L12 | The chat can't search the web or the shop's own manuals | 3 (the web), 7, 8 |
| A1 | A quote saved by a newer version won't open after going back a version | 1 |
| A2 | Nothing measures whether the chat understands the owner | 1 |
| A3 | Setup means merging three files by hand | 1 |
| A4 | Labor is always taxed in the chat. The chat skips the fitment check. Ten-digit part numbers are hidden. | 2 |
| A5 | The PDF needs six more steps and a second sign-in. It has no logo, terms or expiry date. | 4 |
| A6 | On a phone the quote table is cut off. The start screen shows unrelated examples. | 4 |
| A7 | Each past job takes 13 clicks to import. An invoice without a quote can't be used. Invoice dates aren't stored. | 5 |
| A8 | Access limits, data retention, monitoring and recovery aren't ready for real records | 5 |
| A9 | Searches slow down with very large lists | 5 |
| A10 | Two separate OpenAI clients, and an older second assistant in the workspace | 4 |
| A11 | GitHub settings, recorded reviews, old issues, pull requests and branches | 0 |

## The milestones

One at a time, in order, with three exceptions. 1 to 3 may run beside 0, 6 to 8 may start after 2, and "Load" (5) follows 2 (D-102). Size is the expected number of pull requests.

| # | Milestone | Size | Needs first |
|---|---|---|---|
| 0 | Follow our own rules | 1–2 | Owner's approval |
| 1 | Measure and protect | 3 | – |
| 2 | Small jobs finish easily | 7–9 | 0.1 merged and 1.2 released |
| 3 | Big jobs hold together | 6–9 | 2 |
| 4 | The PDF in the chat | 2–4 | 2, and a decision on access |
| 5 | Ready for real records | 6–9 | 4 |
| 6 | Paste a parts supplier's cart | 3–4 | 2, and a sample page |
| 7 | Read a repair-information PDF | 2–4 | 2, and permission |
| 8 | Engine facts with a source | 3–5 | 2 |
| 9 | Ten real jobs, then 1.0 | Fixes only | 0 to 5 |

### Milestone 0: follow our own rules

The code follows the review rules well. The project around it had no written measures, requirements, risks, threat model, test rules or status log.

- **Merge the branch `claude/lucid-babbage-i6fqeh`:** the goal page, this roadmap, ADR-0041, ADR-0042, `docs/project/` and the threat model. No app code.
- **Owner, in GitHub settings:** turn on private vulnerability reporting, secret scanning and push protection. Import `.github/rulesets/main.json` again, so that the arm64 build is required.
- **With the Owner's yes for each:** close issues #2 to #8 and pull requests #18 and #39, delete merged branches, and decide whether to remove `review.yml`. It needs an Anthropic key the Owner doesn't have, and it shows green because it skips itself.

**Done when** the check-in finds no phase of the review rules at 0, and phases 1 to 8 at 2 or better.

### Milestone 1: measure and protect (release 0.10.1)

Three pull requests, in any order.

**1.1 `test: score how the chat reads ordinary messages`**

- Use `evals/ordinary_messages.json` unchanged. Its SHA-256 is `d08b46d385ac04e211f8642acb090b389be341ea3e67168e6d6bd002f20477f1`. Check that in the test.
- Add `tests/integration/test_reply_score.py`. It plays a perfect assistant through `Toolbox` in `src/estimator/tools/quote.py`, with the `fresh_db` fixture and no AI. Set labor 100, tax 10, markup 25.
- For each message, build the quote in the file. If the message has `was`, put that value on the line first with a plain sentence. Then call `set_hours` or `set_price` with the right line and meaning. For the words, try every run of whole words that holds the right number and no other, longest first. If there is none, try the whole message.
- Print the table even when the test passes. Fail if the score differs from the recorded one in either direction.
- **Done when** it prints hours 10/30, cost 15/25, sell 6/15, accept_hours 3/15, correct 1/15, two_facts 3/20, all **38/120**, misread **0**, and a second test with a deliberately broken reader reports misreads. If the numbers differ, stop and report. Don't tune the scorer.

**1.2 `fix: open drafts that a newer version saved`**

- Rule: what comes out of the database ignores fields it doesn't know. What comes in from the browser or the AI stays strict. A saved draft without a tax rate opens too, and asks for one.
- Add one helper around `model_validate(data, extra="ignore")`. Use it in the 16 calls that read saved data: 4 in `tools/quote.py`, and in `workspace/` 8 in `routes.py`, 2 in `build.py`, 1 in `assistant.py`, and `correct` in `history.py`. Leave the engine's `Record` alone.
- Two traps. `detail()` in `routes.py` sends the raw saved draft to the browser, which sends it back and is refused. `_show_quote` in `quote.py` compares with the raw data, so only showing a quote saves it again and drops the newer fields.
- Any later field that changes a price, a quantity or the total must leave the old field empty, so that an older version asks instead of pricing it differently. No later version saves a new kind of line.
- **Done when** a test with an unknown field at every level can open, save, check, export, reuse and show a quote, showing it changes nothing, and the browser still can't send unknown fields.

**1.3 `chore: add one stack file for Portainer`**

- `compose.portainer.yaml` equals `compose.first-start.yaml`, `compose.openai.yaml` and `compose.chat.yaml` merged, without the `name:` line. A test proves it. Add it to `extra-files` in `release-please-config.json` and to the list in `test_release_updates_every_first_start_version`.
- `docs/portainer.md`, one page: install, update, back up, restore, go back. The restore command in `docs/pilot.md` fails on a stack that has already started. What worked: a second new stack, its `api` stopped, `pg_restore` with `--clean --if-exists`, then `api` started.
- **Done when** each step on the page was run on a real Portainer with invented data. It runs in a container.

### Milestone 2: small jobs finish easily (release 0.11.0)

This closes most of what the live tests found. One pull request each, in the waves in [`team.md`](project/team.md). [`acceptance.md`](project/acceptance.md) has the proof for each. From 2.1 on, CI also plays the five small conversations with a scripted AI, as `tests/integration/test_quote_chat.py` does. Milestone 3 adds the big ones.

| | Change | Closes |
|---|---|---|
| 2.1 | **Show numbers.** Every dollar amount still comes from the app. Hours, rates and percentages show when a record or the owner gave them. Everything else shows, and an engine spec from the AI's own memory is marked "not checked" from this change on. Chat titles and suggested replies follow the same rule. | L2, L8 |
| 2.2 | **Know who is talking.** The user runs the shop. At most two questions per reply, and only ones that change the price. Say "labor". Suggested replies offer only what the app can do. | L7, L8 |
| 2.3 | **Know the vehicle.** Year, make, model and engine are fields on quotes and past jobs, never read from a label. A different year is said out loud. | L4 |
| 2.4 | **Know a labor row.** Rows are classified on import, and a job can't be approved while any row is unknown. | L5 |
| 2.5 | **Suggest, don't leave blank.** Likely parts, hours and prices appear, marked, with their source (ADR-0042). Each suggestion has its own field, so older versions show the value as missing. Nothing comes from an unrelated job. **No PDF, from the chat or the workspace, until the owner accepts the quote.** | L3 |
| 2.6 | **Take ordinary answers.** The AI says what a reply means, and code proves the number is the owner's. "Yeah, use that" accepts. Several prices in one message work. `stated.py` and `meant.py` go. Their four protections stay, with tests. | L1 |
| 2.7 | **Never lose an answer.** Ask for a missing tax rate or markup in the chat, and keep what was said. Tax labor only if the setting says so. Run the fitment check. Show long part numbers. | L6, A4 |

**Done when,** in CI, every row in `acceptance.md` has its test. **And,** in the Owner's live run:

- [ ] Clutch, brakes, pump, plugs and alternator each reach the right total in three messages or fewer.
- [ ] No clear price or hour is refused, and none lands on the wrong line.
- [ ] No correct number is hidden, no dollar amount comes from the AI, and every unsourced spec says "not checked".
- [ ] No PDF can be made from a suggestion the owner hasn't accepted.

Tests of `stated.py`, `meant.py` and the old number filter go or change with them. List each one in the pull request.

### Milestone 3: big jobs hold together

**Research comes first** (D-107): sections and budgets are no use if the parts list is wrong. For each line the app uses the first source that has an answer: the shop's past jobs, its own job lists, web research, then the owner.

| | Change | Closes |
|---|---|---|
| 3.0a | **Look it up.** If neither a past job nor a saved job list covers the work, or the owner asks, the chat searches the web for the parts it needs, what fits that engine and what is often forgotten. Each finding shows its link. No price or hours come from the web, and only the vehicle and the work go out (ADR-0047). | L12 |
| 3.0b | **Own job lists.** The owner corrects the parts list of a cam swap, a rebuild or a stroker once and saves it. The next one starts from it. No price is kept in it. | L9 |
| 3.1 | Sections, such as short block, heads, machine shop and tuning, in the chat and on the PDF | L10 |
| 3.2 | Several labor lines, and outside work with its own markup | L10 |
| 3.3 | "If needed" lines that don't block the total, such as a crank that may need grinding | L9 |
| 3.4 | A list of prices typed or pasted in one message, matched to lines | L9 |
| 3.5 | Two versions side by side that keep every price already given, and a budget that shows what is left | L11 |

**Done when** the cam, rebuild and stroker tests each reach a total with prices typed by hand, and the shop owner finds no major part missing. Their marked-up parts lists become the expected result.

### Milestone 4: the PDF in the chat

- Accepting a quote gives the PDF there, with no second sign-in. This needs an ADR on access, decided by the Owner.
- Logo, terms, expiry date, and whether customers see part numbers: the Owner decides, then approves an invented sample.
- The quote is readable on a phone. The start screen shows shop examples.
- Remove the workspace's older assistant and merge the two OpenAI clients.

**Done when** an ordinary job goes from the first message to a finished PDF in five minutes or less, timed, on a phone and a computer.

### Milestone 5: ready for real records (release 0.14.0)

**No real customer record goes in before this is done.**

- **Protect:** work through the threat model in `docs/security.md`. Access limits, a spending cap, how long AI messages and customer details are kept, and how they are deleted.
- **Recover:** rehearse backup, restore and rollback on the Owner's own server, and record the time. Add an alert for when the app is down or a backup fails. Rewrite the runbooks for Portainer.
- **Load:** hundreds of past jobs in one go from QuickBooks Online exports. An invoice alone is enough. Dates are stored. The owner checks only the doubtful ones.
- **Keep it fast:** measure with 30,000 parts and 2,000 jobs.

**Done when** all of this is shown: 300 invented jobs load with 30 or fewer needing a look. Repeated wrong passwords are blocked. Customer details and old AI messages can be deleted. A cap stops AI spending. The Owner gets a message when the app stops or a backup fails. A restore on the Owner's server has worked. A pre-release evaluation says go.

### Milestone 6: paste a parts supplier's cart

The owner fills a cart as usual, copies the page and pastes it into the chat. It is faster than typing prices, and the owner confirms the brand and fit.

1. Code reads the cart, not the AI: brand, part number, quantity, cost, core charge, shipping and vehicle.
2. The rows must add up to the cart's own total to the cent. If they don't, nothing is added.
3. This app drops names, addresses and order numbers, and hides prices from the AI, before it saves or sends anything. That includes the requests for titles and suggested replies. The chat window keeps its own copy of what was pasted, so how that is removed must be settled first.
4. The AI matches parts to lines, and code sets prices with the usual markup. Missing parts and a wrong vehicle are pointed out.
5. Pasting again updates the same lines.

**Done when** ten invented carts, from 1 to 40 rows, are read with no wrong number, a cart with one changed digit is refused, no request to the AI holds a price or personal detail from the cart, and three of the owner's own carts match.

**Never** open the supplier's site from the app, scrape it or place orders.

### Milestone 7: read a repair-information PDF

**Don't start until the data provider says in writing that a page may be sent to an AI service.** Until then the owner types "book says 16 hours", and the app keeps that source.

1. One page is used for one quote. The app keeps the hours and part numbers the owner accepts, never the page. The chat window's own copy must be removed too.
2. A page for another year, model or engine is refused.
3. The AI points to the words, and code reads the number from them. A number that isn't on the page can't reach the quote.
4. It suggests labor hours, one-time-use parts, gaskets and fluids. Hours included in another operation aren't added twice.

**Done when** ten invented pages give the right hours and parts, a wrong-engine page adds nothing, and a test shows the page isn't kept.

### Milestone 8: engine facts with a source

- Look up the engine from the VIN with the free NHTSA service.
- Search the shop's own uploaded manuals, then a short list of approved sites, with a link next to each fact. Ask before trusting a new site.
- Replace "not checked" with a source wherever one is found.
- A web price is only ever a suggestion.

**Done when** the engine is right for ten VINs, and every spec shown in the cam, rebuild and stroker tests has a source or the "not checked" mark.

### Milestone 9: ten real jobs, then 1.0

Ten real jobs meet the three measures: five minutes for an ordinary job, a total within 10 % with no major part missing, and a PDF that goes out as it is. If one misses, fix the cause and run it again. Finish with a full evaluation of all 13 phases.
