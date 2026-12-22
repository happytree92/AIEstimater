# ADR-0040: The chat can run on OpenAI

- Status: Accepted
- Date: 2026-12-22
- Decided by: Owner (provider), agent-proposed (design)
- PR: pending
- Builds on: ADR-0009, ADR-0035, ADR-0039. Changes the single provider in ADR-0009.

## Context

The chat only worked with an Anthropic key. The Owner has an OpenAI key: "I'm
not working with anthropic keys, I have an open AI key". ADR-0009 expected that a
second provider would need new code, and rules out gateway libraries.

## Options considered

1. A second small client in the app for OpenAI's Responses API. More code to test,
   but no new dependency. The workspace already calls that API this way.
2. The official `openai` library. Typed and maintained, but a new runtime
   dependency for one endpoint.
3. A gateway library or service. Ruled out by ADR-0009.

## Decision

Option 1: `estimator.orchestrator.openai_llm`.

- **Which provider:** Anthropic if its key is set, else OpenAI. There is no switch
  in the chat. An installation with only an OpenAI key uses `ESTIMATOR_OPENAI_MODEL`
  for every chat profile, including titles and tags. The profile still supplies the
  prompt, tools, effort and limits.
- **The rules don't change.** The tools, the pricing engine, the checks on stated
  numbers and the filter on the model's words are the same code for both.
- **What is sent:** the same as to Anthropic. That is what users type, part names
  and past job labels, never the shop's stored prices. Requests set `store: false`,
  so the app returns OpenAI's own output items, with encrypted reasoning, in the
  tool loop. Encrypted reasoning doesn't count against the input budget.
- **Failures:** 429 and 5xx are retried twice, after the wait OpenAI asks for. An account without credit is not
  retried. Logs keep OpenAI's short error code, never its message.
- **The model is always named.** `compose.openai.yaml` has no default, because the
  application's fallback, `gpt-4.1`, is announced to shut down on 2027-01-14.
- `compose.chat.yaml` no longer names a provider. Add `compose.openai.yaml` or
  `compose.research.yaml` with it.

## Consequences

- Easier: one OpenAI key runs the chat and the workspace research.
- Harder: two providers to keep working. Model behaviour differs, so a trial on one
  says little about the other.
- An installation that had only an OpenAI key now serves `/v1/chat/completions`,
  behind the internal bearer key.
- Titles and tags use the main model, which costs more than a small one.
- **Not yet known:** how well an OpenAI model picks lines and asks questions. No
  live model has run the chat (ADR-0014).

## Evidence

Requests, tool schemas and reply items were checked against the types in the
official `openai` 3.74.1 package. The clutch conversation ran in Open WebUI 0.14.0
against a local stand-in that rejected anything those types reject.
