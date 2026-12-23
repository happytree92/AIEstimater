# Prompts and profiles

A **profile** is what Open WebUI sees as a model. It pins the Claude model, the system prompt, how hard the model thinks, its tools and its limits (DEVELOPER_PLAN §7.2, ADR-0008, ADR-0020). Profiles and prompts are configuration in git: the generic examples are in this repo; the real ones are in the private deploy repo.

## Where they live

```
<ESTIMATOR_CONFIG_DIR>/
├── profiles/
│   ├── estimator.yaml          # file name must be <id>.yaml
│   └── estimator-tasks.yaml
└── prompts/
    ├── estimator.v4.md
    └── estimator-tasks.v2.md
```

- **Local development:** `ESTIMATOR_CONFIG_DIR` defaults to the current directory, so the examples at the repo root are used.
- **Production:** the deploy repo's `config/` is mounted read-only and `ESTIMATOR_CONFIG_DIR` points at it (M3).

Profiles load once at startup. To change one, edit it and restart `estimator-api`. An invalid profile stops startup with an error naming the file.

## Schema

| Field | Type | Required | Notes |
|---|---|---|---|
| `id` | string | yes | Lowercase letters, digits and `-`. It is the model name in Open WebUI. |
| `version` | integer ≥ 1 | yes | Bump on **any** change to the profile or its prompt. |
| `display_name` | string | yes | Shown in Open WebUI's model picker. |
| `enabled` | bool | no (`true`) | Disabled profiles aren't listed or served. |
| `model` | string | yes | Exact Claude model ID, such as `claude-sonnet-5-5`. `*-latest` aliases are rejected. |
| `max_tokens` | integer 1–128000 | yes | Output cap, including thinking. |
| `effort` | `low` \| `medium` \| `high` \| `xhigh` \| `max` | yes | Thinking depth and spend. Replaces `temperature`, which the API now rejects. |
| `refusal_fallback` | `none` \| `default` | no (`none`) | `default` lets the API retry a safety-classifier refusal on Anthropic's recommended model. Not available for Claude Haiku 5.5. |
| `system_prompt` | path | yes | Relative to the config dir, and must stay inside it. |
| `tools` | list of names | no (`[]`) | Each must be a registered tool (`estimator.tools`, ADR-0039). Any tool turns on the quote loop. |
| `limits.max_tool_iterations` | integer 0–50 | yes | Tool rounds per reply. After the last one the model must answer. |
| `limits.request_timeout_s` | number 0–600 | yes | Per-request timeout for the model call. |
| `limits.max_input_tokens` | integer | yes | Input budget, checked in bytes for profiles with tools. |

Unknown keys are errors, so an outdated field such as `temperature` fails at startup instead of when a user sends a message.

## The server owns the prompt

Open WebUI can send its own system prompt, tools and sampling settings. `estimator-api` drops them and uses the profile's values (DEVELOPER_PLAN §7.1). The chat endpoint (M1 PR D) enforces this.

## Versioning rules

1. Never edit a prompt file in place once it is in use. Copy it to `<id>.v<N+1>.md`, edit the copy, point the profile at it and bump `version`.
2. Any change to a profile or prompt changes its **hash**: a SHA-256 over the profile file and its prompt file. The hash is logged at startup and stored on every `llm_calls` row. This lets any answer be traced to the exact configuration that produced it.
3. Changes to profiles, prompts or model IDs that ship to production need an ADR with the eval results (ADR-0014, DEVELOPER_PLAN §12.2). The eval harness arrives in M6. Until then, say in the PR how the change was checked.
4. Changing `model` is a model upgrade. Read the model's migration notes and run the evals before shipping.

## Suggested replies

Open WebUI shows a few suggested replies under each chat message. A click sends one as the shop owner's own message, so each must be something the chat can do. Code owns the list: `SUGGESTED_REPLIES` in `src/estimator/orchestrator/replies.py`. The task model only picks from it. Anything else it writes is dropped, and if nothing is left, the first three on the list show. An empty list stays empty: before there is a quote, none of them does anything.

A reply never holds a price, hours or a quantity, never accepts a quote, and never takes a price off a line. To change the list, change the code and the same words in a new version of the `estimator-tasks` prompt. A test compares the two, and another plays each reply against the tool behind it.

## The two example profiles

| Profile | Model | Effort | Refusal fallback | Used for |
|---|---|---|---|---|
| `estimator` | `claude-sonnet-5-5` | `medium` | `default` | Chats the user starts with "Estimator" |
| `estimator-tasks` | `claude-haiku-5-5` | `low` | `none` | Open WebUI's background calls (titles, tags, follow-ups), set as its task model |

The refusal fallback on `estimator` is the Owner's call; see ADR-0020.
