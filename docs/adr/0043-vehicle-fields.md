# ADR-0043: Keep the vehicle as four fields, entered by the owner

- Status: Accepted
- Date: 2026-12-23T17:00Z
- Decided by: Agent-proposed, Owner-approved in advance (milestones 1 to 3, D-096)
- PR: roadmap change 2.3
- Changes: ADR-0034, where a past job's vehicle was read from its label

## Context

The app decided whether a past job was on the same vehicle by comparing words in the job's label. In the live tests a job labelled `2-front-brakes-2014-f150-invoice` counted as the same vehicle as a 2016 F-150, because a hyphen hid the year. A job labelled `Invoice_1042` could never match.

Invoices from QuickBooks Online have no fixed place for the vehicle. The Owner hasn't said yet where it appears.

## Options considered

1. Read the label better. No work for the owner, but each shop writes labels its own way, and a wrong guess looks like a fact.
2. Four fields that the owner fills in once per past job: year, make, model, and engine or trim. A gap is shown as a gap.
3. A vehicle catalogue. Exact, but a new data source to license and keep, which one shop doesn't need.

## Decision

Option 2.

- A quote and a past job each hold `car` with the four fields. The label is never read.
- One pure function compares them (`estimator.workspace.vehicle.compare`): same, other year, other engine, or another vehicle. Make and model must match. A year or engine that one side lacks is a gap, not a difference.
- A longer model name counts as another version, because it may be another model (Transit and Transit Connect). Common trims are known and are compared like the engine.
- What isn't certain is said, never settled silently, such as a past job without a year or engine, or one engine size with another word (2.0 and 2.0 TDI).
- A year or engine size on the quote that the owner never wrote is pointed out below the quote.
- The chat's tools take the four fields. What differs is told in words, such as "2014, not 2016".
- `vehicle`, the text that the quote shows, stays. It is written from the fields, and typing over it drops them.
- Migration 0011 adds one nullable column. 0.10.1 runs on it.

## Consequences

- Easier: suggested hours and prices (2.5) can depend on the same make and model.
- Harder: every past job needs its vehicle typed in once. Until then the chat finds it by the work, and says "vehicle not entered" beside the hours it starts from. With a vehicle, it names that vehicle there. The page lists those jobs.
- Known limits: a trim without an engine and an engine size count as different engines, which only adds a warning. "V8" and "5.0L" aren't matched, and neither are "3 Series" and "328i".
- How we would know this was wrong: the owner stops filling in the boxes, or the live test uses a job from the wrong vehicle.
