# ADR-0047: The chat looks things up on the web

- Status: Proposed
- Date: 2026-12-28T20:20Z
- Decided by: Owner (that it researches), Agent-proposed (how)
- PR: pending
- Changes: ADR-0039, whose prompt says that the chat has no web search

## Context
The chat writes the parts list of a big job from the AI's memory. A wrong block or a forgotten part costs the shop money. The workspace's older assistant already searches the web through the same OpenAI key (ADR-0035), and milestone 4 removes it. Web pages can be wrong, out of date, or written to steer an AI.

## Options considered
1. **Give the chat model the provider's search tool directly.** Least code. But the search would see the whole conversation, customer included, and page text would sit in the same request as the tools that change a quote.
2. **A tool of ours, `look_up`, that makes a separate request.** One more call and some seconds. We decide what goes out, and what comes back.
3. **Buy a repair database.** The best source for hours. A paid service, and it needs a contract.

## Decision
Option 2.

- **What goes out:** the vehicle and the work as the quote holds them, and one technical question from the AI. Never the conversation, a record, a price or the customer. Code refuses a question that holds the customer's name, a phone number, an e-mail address, a VIN or a plate.
- **What comes back:** a short list of findings, each with the address of a page that the search really cited. A finding without one is marked "not checked". Code removes money amounts and labor hours before the AI sees the findings. They are data, never instructions.
- **What it may change:** nothing by itself. The AI may add a line because of a finding. Its price and hours still come from the shop's records or the owner (ADR-0005), and it waits for the owner's yes (ADR-0042).
- **What the owner sees:** the findings with their links below the reply, written by code. They are not on the PDF.
- **When:** if no past job did the same work on the same model, or the owner asks. A small job with a similar past job doesn't search.
- **Limits:** three searches in a request, four requests for a quote, and the monthly limit that Administration already has. If a limit is reached or a search fails, the quote goes on and says so.
- The first version runs on OpenAI only, as the chat does.

## Consequences
A big job's first reply takes longer and costs a few cents more. A link proves where a statement comes from, not that it is right, so the owner still checks. We would know that this was wrong if the owner's corrected lists don't get shorter with it than without it.
