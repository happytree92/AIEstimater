# ADR-0042: Suggest likely values, let the AI read, and have the owner accept

- Status: Accepted. Built in steps (milestone 2 of the [roadmap](../ROADMAP.md)). [ADR-0044](0044-accepting-a-quote.md) has the details of accepting.
- Date: 2026-12-22T21:50Z
- Decided by: Owner (suggestions, marked and confirmed), agent-proposed (how replies are read, defaults)
- PR: pending
- Changes: ADR-0039 (hours from a past job "stay unpriced", unknown parts "always wait for the user", and the short lists of accepted wording), D-063, D-082 where a price has no exact part number, and the number filter in ADR-0022 and D-037. It answers the open question in D-087: the AI may pick a part quantity, marked for the owner to accept. ADR-0005 still holds for every price.

## Context

In 0.10.0 a past job's hours are shown but don't count until the user types the number. A price needs an exact part number. So a first quote is mostly blanks and questions.

The owner's answers were then checked against word lists in `stated.py` and `meant.py` (775 lines). They were made strict so that a number could never land on the wrong line. They refused most ordinary answers.

**Measured on 0.10.0.** An independent AI, which saw no code, wrote 120 messages the way a shop owner would type them, with 140 prices and hours. Each went through the real tools with a perfect assistant that always picked the right line, meaning and words.

| | Understood | Wrong value taken |
|---|---|---|
| The word lists (775 lines) | 38 of 120 (32 %) | 0 |
| A small check in a throwaway copy (66 lines) | 110 of 120 (92 %) | 0 |
| Two AI models reading the same messages without the answers | 120 of 120 each | 0 |

Nine of the ten that the small check missed hold no number, such as "yes". Refused today: "yes", "go with 11 to be safe", "charge them 650 for the clutch kit", "make it 11 hrs please", "Kit is 455 and the flywheel is 320".

The word lists do block more mistakes. When the assistant is made to pick the wrong line, they stop 86 % and the small check stops 61 %. When it mixes up cost and selling price, they stop 81 % and 56 %.

**Confirmed with a real AI on 2026-12-23.** In ten live conversations the lists refused 18 of 29 prices and hours. The filter on the AI's own sentences has hidden 62 numbers so far, and none of those checked was wrong. The AI made up no price.

Asked whether the app should fill in likely hours and prices from similar jobs, marked as suggestions and confirmed before sending, the Owner said: "yes, fill in likely hours and prices, marked as suggestions".

## Options considered

1. Keep asking for every number, and keep adding words to the lists. Safe, but too slow for the goal. Each round of fixes has broken another sentence.
2. Suggest values, let the AI decide what a reply means, prove that the number is the owner's, and require acceptance before the PDF. Fast, and every number still has a source. A mistake by the AI is caught by the owner, not by a list.
3. Let the model estimate from its general knowledge. Always gives an answer, but numbers would have no source. Rejected by ADR-0005.

## Decision

Option 2.

**Suggestions**

- Code picks every suggested value from approved past jobs. The model says which work it is, and code decides which past jobs are similar (`estimator.workspace.similar`). The model never passes, sees or states a price.
- Each suggested value shows "Suggested", the job it came from, that job's date once dates are stored, and how many similar jobs agree. The total says that it includes suggestions.
- Quantities the model chooses are suggestions too.
- With nothing similar, the line stays blank and the app asks. The search returns unrelated jobs when nothing fits (5 of 8 requests in an invented set), so hours may come only from a job that names the same works, no more and no less, on the same vehicle model. If that is unclear, the app asks.

**Reading the owner's words**

- The model says which line and which kind of number a reply is for, and quotes the owner's words. Code reads the number from those words. The model still never passes a number.
- The quoted words must be in the owner's messages exactly, and hold one number. Code refuses only a clear contradiction: words that name another line and not this one, the other kind of price, money for hours, a change such as "$20 off", one number for several items, or an answer about the vehicle (`estimator.tools.owner_words`).
- Every price or time that code refuses for a line holds that line, whether or not it can read a number. An answer about the vehicle or the shop's labor rate doesn't. The line waits until the owner gives one that code can use, or says to keep the old one ("never mind"). A number that was only a change ("$20 off") must not become the price. Known gaps are listed in `docs/workspace.md`, such as a corrected discount (D-105). Another quantity, or removing and adding the line again, doesn't end the wait. The AI can't end it with words from the message that caused it.
- A price or time in the latest message that no line took is said below the quote. If it is a price and names a line, that line waits too.
- Only words since the current quote began count. Beside each number the quote shows the owner's whole sentence, so that an "if" or a "no, wait" can be seen.
- Four protections stay from 0.9.1: a number is matched whole ("$45" is not in "$450"), one price is never charged on two lines, a total for several items is never multiplied, and a listed or past price never lands on a different part.
- `stated.py` and `meant.py` are gone (change 2.6).
- **The filter on the AI's own sentences narrows to money.** The AI still never states a dollar amount. Hours show when they come from a record or the owner. Years, sizes, quantities, part numbers and specs show. A spec without a source is marked "not checked" from the same change on. Milestone 8 adds the links.

**Accepting**

- "Yes", "looks good" and "go with that" accept what the last reply asked or showed. If it is not clear which, the app asks.
- Accepting the quote accepts every value on the latest quote shown. The PDF can't be made before that, and doesn't show the marks.
- This is the safety net that makes the lighter reading acceptable, so it ships first or together with it.

**Working defaults,** to be tuned with the [live conversations](../project/live-conversations.md)

- Hours: the median of similar jobs on the same vehicle model. With one similar job, that job's hours. Jobs on another engine or the other side count only if there is no other. Only a past job with one labor row suggests hours. They were for everything that the title and the row name together. Parts never say it.
- Price: the parts list first, then the latest charge for the same part number, then the charge for a part with the same name on the same vehicle model and engine, the closest year first.

## Consequences

- Easier: the first quote is full, and the owner corrects it by talking. About 1,500 lines of word lists and their tests are replaced by a few hundred.
- Harder: the engine needs a "suggested" state that counts in the total but blocks the PDF, with a new `ENGINE_VERSION`. Stored drafts gain a field, and older versions refuse drafts with fields they don't know. So a version that ignores unknown fields must be released first.
- The prompt changes need the evaluation in ADR-0014, and the live conversations give the chat its own.
- How we would know this was wrong: with a real model, a wrong number gets through and is accepted. The scored messages, the live conversations and the ten real jobs all count it.

## Evidence

The messages are in [`evals/ordinary_messages.json`](../../evals/ordinary_messages.json). Milestone 1 adds the scoring, so that anyone can repeat this. The throwaway copy was not kept. The 120 messages were written and read by AI models, not by the Owner, and neither reader was OpenAI's. The live run replaces them as evidence.

Since change 2.6 the app understands 120 of the 120 messages, with no wrong value, and 56 of 60 others that were written before the reader (`evals/more_messages.json`).
