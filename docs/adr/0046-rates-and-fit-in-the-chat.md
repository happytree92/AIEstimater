# ADR-0046: A rate for one quote, what the past job had, and a fit that waits

- Status: Proposed
- Date: 2026-12-24T19:40Z
- Decided by: Agent-proposed, Owner-approved in advance (milestones 1 to 3, D-096)
- PR: roadmap change 2.7, in two pull requests
- Changes: adds to ADR-0038 (the markup was a shop setting only) and ADR-0039 (the tools, and "labor uses the shop rate")

## Context

In the live tests a quote stopped at a missing tax rate or markup, and the chat sent the owner to a settings page. The AI also saw a drive belt on the similar past job and left it out without a word, and a part from a job on another engine went on the quote without a question.

## Options considered

1. Keep the rates in the settings, and explain better. The owner still leaves the chat in the middle of a quote.
2. Let the AI pass a rate. A number from the AI would then price the whole quote.
3. The AI names the rate and quotes the owner's words, and code reads the number, as for prices (ADR-0042). Code, not the AI, names what the past job had, and holds a part that may not fit.

## Decision

Option 3.

- **A rate for this quote.** `set_rate` takes which rate, and the owner's exact words. Code reads the number with a closed grammar, and only from the latest message. The whole message has to be understood, not only the words that the AI picked: rates, prices and hours that the quote has already, or the job itself. One unknown word is enough to ask again. A list of exceptions was tried first, and each test found more of them. A number without the name of a rate counts only if the last reply asked for exactly that rate, and for the whole quote. A markup or labor rate counts for the whole quote only under the conditions at the top of `rate_words.py`. "My", "our" and "usual" are none of them. "Plus 10 an hour" is refused, because it may be 10 more. A sum such as "400 for labor" is no rate per hour. A number has one use: a rate is no price, and a price is no rate. The settings never change from the chat. "No tax" is asked again, because it is no number.
- **A markup is for the whole quote.** "30% on that one", or an answer to a question about one line, is refused. A markup for one line is a later change. A correction of it reaches every line that took it. Lines whose markup the owner typed keep it, and the reply names them.
- **What the past job had.** Code compares the parts and materials of the job that lends the hours with the quote, and names what is missing, without a price. Nothing is added by itself. `leave_out` works only for a plain no, and only for parts that the owner named, was asked about or was shown. Two names are the same part only if one has every word of the other.
- **A part that may not fit waits** (second pull request). A part from a past job on another vehicle, or one that stays when the vehicle changes in the chat, holds the PDF back until the owner says that it fits. So does one that the AI has a doubt about. "It fits" settles only the fit, and only of a part that the owner's words name, or of the one that the last reply asked about. "All parts fit" settles all parts from past jobs without a vehicle, because they give no other reason. Code reads the whole message with a closed grammar, as for rates: one unknown word, a question or a "no" settles nothing. A yes to the whole quote counts for the fit too, if that quote named the doubt and the reply said nothing else of a part (ADR-0044). The words that may stand in such a reply are a closed list. With any other word the app asks again. If the page changes the vehicle of a quote from the chat, or of a copy, the yes goes and the PDF needs a new one.
- **Tax on labor is a setting** (second pull request). It is on unless the shop turns it off (D-103). Labor from a job template follows it too. A copy of a quote keeps the tax that the quote had.

## Consequences

- Easier: a first quote can be finished in the chat, also in a shop that has set nothing.
- Harder: three questions can now be answered with a yes: a part, its fit, and the quote. Each has its own check, a bare "yes" accepts the quote only if the last reply asked about nothing else, and while a line is still open, a bare "yes" doesn't settle a fit.
- No migration. The new fields on a draft are left out when unused. 0.10.1 to 0.13.0 ignore them, and drop them when they save.
- Going back to 0.13.0 needs the version 4 profile and prompt too. It refuses a profile with the tool names `set_rate` and `leave_out`, and doesn't start with it.
- Harder: a clear rate beside a word that the app doesn't know is asked again. That costs a question. A wrong rate would cost the shop money.
- Known limits: the AI has to notice a plain no, or the sentence about the past job stays. A vehicle changed on the page takes the yes back, but checks no part: that check reads the chat. A year range in the name of a part doesn't settle its fit.
- How we would know this was wrong: the owner gives a rate in the chat and the quote uses another one, or says "it fits" so often that nobody reads the question.
