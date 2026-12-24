# Goal and roadmap

**Read this first.** This page decides what gets built and in what order. If any other document disagrees about scope or order, this page wins. Only the Owner changes the goal, the measures or the milestones (ADR-0041).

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

With nothing similar on record, the line stays blank and the app asks. The AI never makes up a price or hours: each comes from the shop's records, its settings or the owner's words (ADR-0005, ADR-0042). A quantity it picks is marked for the owner to accept. A spec it remembers is marked "not checked".

## Not building

Invoicing, payments, accounting sync, customer or job management, scheduling, stock control, technician tools, or anything else a shop management system does. No multi-user features. No more AI providers.

The workspace is the back office: settings, importing past records and editing a quote when needed. It gets fixes, not features, unless a milestone below needs one.

## Roadmap

One milestone at a time, except that the QuickBooks import from milestone 5 comes right after 2 (D-102). [`docs/ROADMAP.md`](docs/ROADMAP.md) has the findings, the changes and the full "done when" for each. [HANDOFF](docs/HANDOFF.md) says which one is current. "M0" to "M7" in older pages are the old plan's.

| Milestone | Done when |
|---|---|
| **0. Follow our own rules** | The goal, requirements, risks, threat model and test rules are merged, and a check-in finds them in use |
| **1. Measure and protect** | Every change shows its score, and going back a version is safe |
| **2. Small jobs finish easily** | Five ordinary jobs reach the right total in three messages or fewer, with a real AI |
| **3. Big jobs hold together** | A cam swap, an engine rebuild and a stroker build each reach a total, with no major part missing |
| **4. The PDF in the chat** | First message to finished PDF in five minutes or less, timed |
| **5. Ready for real records** | Hundreds of past jobs load in one go. Access, retention, monitoring and recovery are proven. |
| **6. Paste a supplier's cart** | A cart becomes priced lines, with no wrong number |
| **7. Read a repair-information PDF** | Hours and parts come from the page, with proof. Needs the provider's permission. |
| **8. Engine facts with a source** | Every spec shows a link or says "not checked" |
| **9. Ten real jobs** | Ten real jobs meet all three measures. This is 1.0. |

## Keep, trim or rebuild

Decided on evidence from the live tests of 0.10.0.

| Part | Decision |
|---|---|
| Pricing engine, records, document reader | **Keep.** Every total was exact. |
| Chat window (Open WebUI) | **Keep.** The Owner likes it. |
| Code that reads the owner's replies, and the filter that hides numbers | **Rebuild** in milestone 2. It refused 18 of 29 answers and hid 62 numbers. |
| The workspace's older assistant | **Remove** in milestone 4 |

## Rules for every change

1. **Name the milestone.** Each PR says which one it moves and what shows that it did. If it moves none, don't build it. Write the idea under "Later" in HANDOFF.
2. **Upkeep is allowed:** bug fixes, security fixes and dependency updates. Label it "upkeep" and keep it small.
3. **Ask before adding** a screen, setting, service, provider or dependency.
4. **Prefer removing to adding.** Five minutes is lost one question at a time.
5. **Two rounds, then stop.** If a rule needs a third round of fixes, its design is wrong. Bring it to the Owner.
