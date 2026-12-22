# ADR-0041: Fill in likely hours and prices as marked suggestions

- Status: Accepted. Not built yet (step 2 of [GOAL](../../GOAL.md)).
- Date: 2026-12-22T17:35Z
- Decided by: Owner (the rule), agent-proposed (the working defaults)
- PR: pending
- Changes: ADR-0039 (hours from a past job "stay unpriced", unknown parts "always wait for the user"), D-063, and D-082 where a price has no exact part number. ADR-0005 still holds.

## Context

In 0.9.0 a past job's hours are shown but don't count until the user types the number. A price needs an exact part number. So a first quote is mostly blanks and questions. Replies such as "yes" and "go with 11 hours" are refused. That can't reach a finished quote in 5 minutes.

Asked whether the app should fill in likely hours and prices from similar jobs, marked as suggestions and confirmed before sending, the Owner said: "yes, fill in likely hours and prices, marked as suggestions".

## Options considered

1. Keep asking for every number. Safe, but too slow for the goal.
2. Fill in values from similar jobs, mark them, count them in the total, and require acceptance before the PDF. Fast, and every number still has a source. A careless user could accept a poor suggestion.
3. Let the model estimate from its general knowledge. Always gives an answer, but numbers would have no source. Rejected by ADR-0005.

## Decision

Option 2.

- **Code picks every suggested value** from approved past jobs. The model says which work and which past jobs are similar. It never passes, sees or states a price.
- **Marked:** each suggested value shows "Suggested", the job it came from, that job's date once dates are stored, and how many similar jobs agree. The total says that it includes suggestions.
- **Accepted by the owner:** accepting the quote accepts every suggestion on the latest quote shown. Changing one value accepts only that value. The PDF can't be made while a suggestion is unaccepted, and it doesn't show the marks.
- **Ordinary words:** "yes", "looks good" and "go with 11 hours" work when it is clear which question or quote they answer. If it is not clear, the app asks.
- **Quantities the model chooses** are suggestions too. They are marked and accepted the same way.
- **Nothing similar:** the line stays blank and the app asks.

Working defaults, to be tuned with the scored sample jobs:

- Hours: the median of similar jobs on the same vehicle model. With one similar job, that job's hours.
- Price: the parts list first, then the latest charge for the same part number, then the latest charge for the same item on the same vehicle model.

## Consequences

- Easier: the first quote is full, so the owner corrects instead of filling in a form.
- Harder: the engine needs a "suggested" state that counts in the total but blocks the PDF, with a new `ENGINE_VERSION`. The rules that read the user's words must cover acceptance as well as numbers. Prompt changes need the evaluation in ADR-0014.
- How we would know this was wrong: the owner often accepts a suggestion that later proves wrong, or changes most of them. The sample jobs and the ten real jobs measure both.
