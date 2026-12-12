# ADR-0020: Profile schema: `effort` instead of `temperature`, and opt-in refusal fallback

- Status: Accepted
- Date: 2026-12-11T21:35Z
- Decided by: Agent-proposed; accepted when PR #10 was merged (`7a14e78`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039). The **[DECIDE]** on the refusal fallback (below) is still open; until the Owner answers, the default applies.
- PR: #10 (squash commit `7a14e78`)

## Context

DEVELOPER_PLAN §7.2 gives an example profile with `temperature: 0.2`. Since then the Claude API has changed:

- The current API version, which the current Python SDK (2.x) sends, rejects `temperature`, `top_p` and `top_k` with a 400 error on every model.
- Claude Sonnet 5.5 and Claude Haiku 5.5, the plan's example models (§6), also reject non-default sampling values.
- Depth and spend are now controlled with `effort` (`low`, `medium`, `high`, `xhigh`, `max`).

Separately, current models can decline a request through safety classifiers. A decline comes back as HTTP 200 with `stop_reason: "refusal"`. The API can retry a declined request on another model server-side (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`). That model is chosen by refusal category and is not the pinned one. Claude Haiku 5.5 has no server-side fallback.

The plan treats a profile as the pin for model behaviour, gated by evals (ADR-0008, ADR-0014).

## Options considered

Sampling:
1. **Replace `temperature` with `effort` in the schema**, and reject unknown keys. Pros: matches the API, and an old `temperature` key fails loudly at startup instead of 400-ing at runtime. Cons: deviates from the plan's example.
2. Keep `temperature` and stay on an older SDK and API version. Cons: freezes the SDK; the models we pin reject non-default values anyway.
3. Keep `temperature` in the schema but ignore it. Cons: a setting that silently does nothing.

Refusals:
1. **Per-profile `refusal_fallback: none | default`.** Pros: explicit and under git like the other pins; the served model is recorded per call. Cons: with `default`, a refused request may be answered by a model other than the pin.
2. Always `none`. Pros: strict pinning. Cons: refusals reach the user even where a fallback would answer.
3. Always `default`. Cons: impossible for Haiku 5.5, and it removes the Owner's choice.

## Decision

- Profile fields (all required unless a default is shown):
  - `id`
  - `version`
  - `display_name`
  - `enabled` (default `true`)
  - `model`: an exact ID; `*-latest` aliases are rejected.
  - `max_tokens`
  - **`effort`**
  - **`refusal_fallback`** (default `none`)
  - `system_prompt`: a path inside the config dir.
  - `tools`: each must be a known tool. None exist until M5.
  - `limits`: `max_tool_iterations`, `request_timeout_s` and `max_input_tokens`.
- Unknown keys are rejected, including `temperature`, `top_p` and `top_k`. Profiles load once at startup, and any error stops the app (fail fast).
- Files live in `<ESTIMATOR_CONFIG_DIR>/profiles/<id>.yaml`. The file name must match `id`. Prompts live in `<ESTIMATOR_CONFIG_DIR>/prompts/`.
- `sha256` is a SHA-256 over the length-prefixed bytes of the profile file and its prompt file. It is logged at startup and stored on every `llm_calls` row from PR C onward.
- Example profiles:
  - `estimator`: `claude-sonnet-5-5`, effort `medium`, `refusal_fallback: default`.
  - `estimator-tasks`: `claude-haiku-5-5`, effort `low`, `refusal_fallback: none`.
- `max_tool_iterations` and `max_input_tokens` are validated now but enforced from M5, when the tool loop exists. In M1, `request_timeout_s` is enforced.
- **[DECIDE] for the Owner:** the example chat profile enables `refusal_fallback: default`, following current API guidance. With it, a request declined in the `cyber` or `frontier_llm` categories may be answered by Claude Sonnet 5, and every such call records the served model. Set it to `none` if strict pinning matters more than recovering from refusals.

## Consequences

- Easier: a profile that the API would reject can't start the app, so mistakes show up at deploy time.
- Harder: the plan's §7.2 example is outdated. The plan changes only through a PR + ADR (§12.1); this ADR records the deviation, and the plan text stays as historical context until the Owner wants it edited.
- Effort levels need tuning. M6 evals set the values with evidence (ADR-0014).
- Follow-up: PR D maps `effort` to `output_config.effort` and `refusal_fallback: default` to `fallbacks: "default"`, sends no sampling parameters, and handles `stop_reason: "refusal"` with a clear message.
- How we would know this was wrong: evals show `effort` gives too little control over consistency, or refusal fallbacks answer with noticeably different behaviour. Either would be recorded in a new ADR.

## Evidence

- Claude API reference (bundled skill, cached 2026-11-03), checked 2026-12-11:
  - API version `2026-10-21`: "a Messages request that sends `temperature`, `top_p` or `top_k` returns a 400 error on every model".
  - Sonnet 5.5 and Haiku 5.5 reject non-default sampling values.
  - Effort levels are `low` to `max`; Sonnet 5.5 defaults to `high` and Haiku 5.5 to `medium`.
  - `fallbacks: "default"` on Sonnet 5.5 retries `cyber` and `frontier_llm` declines on Claude Sonnet 5.
  - Haiku 5.5 has no server-side fallback.
- PyPI: anthropic 2.20.0 (2026-12-10) is the current Python SDK.
