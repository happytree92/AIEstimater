# Goal and roadmap

**Read this first.** This page decides what gets built and in what order. If any other document disagrees about scope or order, this page wins. Only the Owner changes the goal, the measures or the steps (ADR-0040).

## The goal

> The owner of an auto shop describes a job in the chat. Within 5 minutes they have an accurate, professional quote as a PDF, ready to email to the customer.

The app finds similar past quotes and invoices, suggests the parts and hours, and builds the quote through conversation. **It is an estimator and nothing else.**

## How we know it works

| Measure | Target |
|---|---|
| **Time** | 5 minutes or less from the first message to the finished PDF |
| **Accuracy** | Total within 10 % of what the owner would have quoted, and no major part missing |
| **Finish** | The PDF goes to the customer as it is, with no other work |

A major part is one the job can't be done without. The only user is the owner.

## How a quote should feel

1. The owner describes the job in ordinary words.
2. The first quote is already full. Likely parts, hours and prices come from similar past jobs and are marked **Suggested**, with the job they came from.
3. The app asks only what would change the quote.
4. The owner corrects it by talking. "Yes", "go with 11 hours" and "the customer has the clutch" all work.
5. The owner accepts the quote and gets the PDF in the chat.

With nothing similar on record, the line stays blank and the app asks. The AI never makes up a number: each one comes from the shop's records, its settings or the owner's words (ADR-0005, ADR-0041).

## Not building

Invoicing, payments, accounting sync, customer or job management, scheduling, stock control, technician tools, or anything else a shop management system does. No multi-user features.

The workspace is the back office: settings, importing past records and editing a quote when needed. It gets fixes, not features, unless a step below needs one.

## Roadmap

One step at a time, in order. [HANDOFF](docs/HANDOFF.md) says which step is current.

| Step | Done when |
|---|---|
| **1. Numbers you can trust** (0.9.1) | No number lands on the wrong line, the AI's sentences contain no made-up amounts, and a rolled-back version starts. 0.9.1 is published. |
| **2. A full quote first, by talking** | The first quote is full, with suggestions marked. Ordinary replies work. At least 15 invented jobs are scored on parts, hours, total and number of messages. The Owner has run them with a real AI model. |
| **3. The PDF in the chat** | Accepting the quote gives a PDF there, with no second sign-in. The Owner has approved its look on an invented quote. |
| **4. The shop's own history** | Hundreds of past quotes and invoices load in one go from QuickBooks Online exports. The owner checks only the doubtful ones. Before any real record goes in: access limits, data retention, a one-page threat model and a rehearsed restore. |
| **5. Ten real jobs** | Ten real jobs meet all three measures. If one misses, fix the cause and run it again. This is 1.0. |

## Checkpoint after step 2: keep, trim or rebuild

The live run of the sample jobs is the first real evidence. The Owner then decides on each part, not on the whole app. No agent starts a rewrite before that.

| Part | Keep it if | Otherwise |
|---|---|---|
| Pricing engine, records and document reader | Every total is right and every number has a source | Fix it. A rewrite needs a reason a fix can't meet. |
| Conversation: tools, prompt and the code that reads replies | At least 12 of 15 jobs meet the time and accuracy measures after two rounds of fixes | Rebuild this part on the same engine |
| Chat window (Open WebUI) | It can hand over the PDF and is comfortable on the owner's device | Replace it with a small chat page of our own |
| Workspace | The chat still needs it for that screen | Remove the screen |

## Rules for every change

1. **Name the step.** Each PR says which step it moves and what shows that it did. If it moves none, don't build it. Write the idea under "Later" in HANDOFF.
2. **Upkeep is allowed:** bug fixes, security fixes and dependency updates. Label it "upkeep" and keep it small.
3. **Ask before adding** a screen, setting, service, provider or dependency.
4. **Prefer removing to adding.** Five minutes is lost one question at a time.
