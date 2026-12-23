# Goal and roadmap

**Read this first.** This page decides what gets built and in what order. If any other document disagrees about scope or order, this page wins. Only the Owner changes the goal, the measures or the steps (ADR-0041).

## The goal

> The owner of an auto shop describes a job in the chat. Within 5 minutes they have an accurate, professional quote as a PDF, ready to email to the customer.

The app finds similar past quotes and invoices, suggests the parts and hours, and builds the quote through conversation. **It is an estimator and nothing else.**

## How we know it works

| Measure | Target |
|---|---|
| **Time** | 5 minutes or less from the first message to the finished PDF |
| **Accuracy** | Total within 10 % of what the owner would have quoted, and no major part missing |
| **Finish** | The PDF goes to the customer as it is, with no other work |

A major part is one the job can't be done without.

**The owner's setup:** one user, an **OpenAI** key, **Portainer**, and records in **QuickBooks Online**. Build and test for exactly that.

## How a quote should feel

1. The owner describes the job in ordinary words.
2. The first quote is already full. Likely parts, hours and prices come from similar past jobs and are marked **Suggested**, with the job they came from.
3. The app asks only what would change the quote.
4. The owner corrects it by talking. "Yes", "go with 11 hours" and "the customer has the clutch" all work.
5. The owner accepts the quote and gets the PDF in the chat.

With nothing similar on record, the line stays blank and the app asks. The AI never makes up a number: each one comes from the shop's records, its settings or the owner's words (ADR-0005, ADR-0042).

## Not building

Invoicing, payments, accounting sync, customer or job management, scheduling, stock control, technician tools, or anything else a shop management system does. No multi-user features. No more AI providers.

The workspace is the back office: settings, importing past records and editing a quote when needed. It gets fixes, not features, unless a step below needs one.

## Roadmap

One step at a time, in order. [HANDOFF](docs/HANDOFF.md) says which step is current and lists the next commits.

| Step | Done when |
|---|---|
| **1. Numbers you can trust** | **Done in 0.9.1.** |
| **2. A full quote first, by talking** | The first quote is full, with suggestions marked. At least 90 % of [120 ordinary messages](evals/ordinary_messages.json) are understood and none is misread. At least 15 invented jobs are scored on parts, hours, total and number of messages. The Owner has run them with their own AI key. |
| **3. The PDF in the chat** | Accepting the quote gives a PDF there, with no second sign-in. The Owner has approved its look on an invented quote. |
| **4. The shop's own history** | Hundreds of past quotes and invoices load in one go from QuickBooks Online exports. The owner checks only the doubtful ones. Before any real record goes in: access limits, data retention, a one-page threat model and a rehearsed restore. |
| **5. Ten real jobs** | Ten real jobs meet all three measures. If one misses, fix the cause and run it again. This is 1.0. |

## Keep, trim or rebuild

Each part is judged on evidence, not the app as a whole. The live run at the end of step 2 settles the open ones. No other rewrite starts before that.

| Part | Evidence on 0.10.0 | Decision |
|---|---|---|
| Pricing engine, records, document reader | Totals are right and every number has a source | **Keep** |
| Code that reads the owner's replies | Takes 32 % of ordinary messages. Two AI models read all of them correctly. | **Rebuild now,** in step 2 (ADR-0042) |
| Chat window (Open WebUI) | Works, but can't hand over the PDF, needs its own address and password, and cuts off the quote on a phone | Decide after the live run. Recommended: move the chat into the workspace, which fits a phone and already exports the PDF. |
| Workspace | Needed for settings, imports and the PDF. Its older assistant is a second chat. | Trim after step 3, starting with that assistant |

## Rules for every change

1. **Name the step.** Each PR says which step it moves and what shows that it did. If it moves none, don't build it. Write the idea under "Later" in HANDOFF.
2. **Upkeep is allowed:** bug fixes, security fixes and dependency updates. Label it "upkeep" and keep it small.
3. **Ask before adding** a screen, setting, service, provider or dependency.
4. **Prefer removing to adding.** Five minutes is lost one question at a time.
5. **Two rounds, then stop.** If a rule needs a third round of fixes, its design is wrong. Bring it to the Owner.
