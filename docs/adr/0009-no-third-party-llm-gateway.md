# ADR-0009: No third-party LLM gateway; a thin in-app profile layer

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

The API needs per-model configuration: a pinned model ID, a versioned prompt, allowed tools, sampling and limits (DEVELOPER_PLAN §7.2). It calls a single provider, Anthropic, through the official Python SDK (DEVELOPER_PLAN §6). LLM gateways and proxies offer routing, key management and logging across providers. The planning session recorded that self-hosted gateways have been supply-chain targets, including two LiteLLM compromises in 2026.

## Options considered

1. A thin profile layer inside `estimator-api`: YAML profiles validated with Pydantic, calling the official Anthropic SDK — few moving parts; all logic in our tests. Cons: we write our own retries, limits and call logging.
2. A self-hosted LLM gateway as a separate service — multi-provider routing and dashboards. Cons: another container to patch; a high-value supply-chain target holding provider keys; we use one provider.
3. A gateway library embedded in the app — no extra service. Cons: same supply-chain exposure inside our process; large dependency for little benefit.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

No third-party LLM gateway or proxy, as a service or as a library (DEVELOPER_PLAN §2.3). `estimator.orchestrator.profiles` loads one YAML file per profile at startup and validates it with Pydantic. Model IDs are exact strings, never aliases. The SHA-256 of the profile plus its prompt file is computed at load time and stored on every `llm_calls` row and estimate.

## Consequences

- Easier: one less service and dependency to patch. Profiles are plain files in git; the real ones live in the deploy repo and are mounted read-only (ADR-0002).
- Harder: retries with backoff on 429/5xx, the per-request timeout, the token budget and cost recording are ours to build and test (DEVELOPER_PLAN §7.3, §7.8). Adding a second provider would need new code.
- Follow-up: M1 adds the profile loader and `llm_calls` recording. M5 adds the tool loop and retries. The automated reviewer flags any gateway or proxy library (DEVELOPER_PLAN §14.4 item 6).
- How we would know this was wrong: the profile layer grows into a general gateway, or a real need for several providers appears.

## Evidence

DEVELOPER_PLAN §2.3, §6, §7.2, §7.3, §7.8, §14.4. Gateway compromises as recorded in the planning session.
