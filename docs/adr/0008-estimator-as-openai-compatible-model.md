# ADR-0008: Expose the estimator to Open WebUI as an OpenAI-compatible model

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

Open WebUI (ADR-0007) can call models through an OpenAI-compatible connection. It also has its own features for prompts, tools and provider keys. Prompts, model pins and tools must be versioned in git and gated by evals (ADR-0014), not edited in a UI (DEVELOPER_PLAN §1.1).

## Options considered

1. `estimator-api` exposes an OpenAI-compatible model ("Estimator"); prompts, pins, tools and the provider key live only there — everything is in git and under evals; Open WebUI holds no key; the UI is replaceable. Cons: we must implement and contract-test the OpenAI-compatible surface.
2. Open WebUI calls Anthropic directly and calls our tools through its tool or function features — less code. Cons: prompts and pins live in the UI database; Open WebUI holds the provider key; tool code runs inside Open WebUI.
3. Open WebUI as a thin shell over a custom API with a custom protocol — full control. Cons: needs Open WebUI customization, which is fragile across upgrades.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

`estimator-api` exposes `GET /v1/models` and `POST /v1/chat/completions` (streaming and non-streaming) as specified in DEVELOPER_PLAN §7.1. Each model is a profile (ADR-0009, DEVELOPER_PLAN §7.2).

- Auth is an internal bearer token shared only with Open WebUI, compared in constant time.
- The server owns the system prompt, tools, model and sampling. It drops client system messages and ignores client `tools`, `temperature`, `top_p` and `max_tokens`.
- Open WebUI's background calls (titles, tags, follow-ups, autocomplete) must not run the full tool loop. They go to a cheap, tool-less `estimator-tasks` profile set as Open WebUI's task model, or those features are disabled.
- Prompts, model pins, tools and the Anthropic key exist only in `estimator-api`.

## Consequences

- Easier: model and prompt changes are code reviews with eval evidence. Open WebUI can be upgraded or replaced without touching prompts.
- Harder: we track Open WebUI's request shapes. Contract tests replay recorded requests (`tests/contract/`) and are re-recorded on every Open WebUI upgrade.
- Follow-up: M1 builds the walking skeleton with a minimal tool-less profile and records fixtures. M5 adds the tool loop. If Open WebUI can forward user identity headers (to verify), estimates record the user for auditing.
- How we would know this was wrong: Open WebUI features we need only work with a direct provider connection, or its request format changes break the contract often.

## Evidence

DEVELOPER_PLAN §1.1, §3.2, §7.1, §7.2, §8.2.
