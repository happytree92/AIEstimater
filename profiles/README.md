# Profiles (examples)

A profile is a YAML file that pins one "model" the API exposes: the exact model ID, prompt file, effort, refusal behaviour, allowed tools and limits (DEVELOPER_PLAN §7.2, ADR-0008, ADR-0020). The file name must be `<id>.yaml`.

This directory holds **generic examples only**:

| Profile | Model | Purpose |
|---|---|---|
| `estimator` | `claude-sonnet-5-5` | The chat model users select in Open WebUI |
| `estimator-tasks` | `claude-haiku-5-5` | Open WebUI's background calls (titles, tags, follow-ups); no tools |

Real profiles live in the private deploy repo and are mounted read-only at `ESTIMATOR_CONFIG_DIR`. The schema and the versioning rules are in [`docs/prompts-and-profiles.md`](../docs/prompts-and-profiles.md).
