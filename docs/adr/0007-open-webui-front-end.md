# ADR-0007: Open WebUI as the front end, pinned and hardened

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Agent-proposed, Owner-approved (the Owner delegated the choice)
- PR: #1

## Context

Users estimate through a chat UI (DEVELOPER_PLAN §1.1). Building a custom web front end is a non-goal (DEVELOPER_PLAN §1.2). The UI needs single sign-on through Microsoft Entra ID, streaming replies and conversation history. The planning session recorded a notable 2026 security-advisory record for Open WebUI, so the choice comes with a risk to manage.

## Options considered

1. Open WebUI — Python stack (ADR-0004), single container, can use our Postgres, supports OpenAI-compatible model connections and OAuth/OIDC sign-in. Cons: large surface area (tools, functions, connections) and a recent advisory record.
2. Another prebuilt chat UI — may be smaller. Cons: different language or database; SSO and OpenAI-compatible connections not assured.
3. A custom front end — full control and minimal surface. Cons: explicitly out of scope for v1; ongoing UI maintenance.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Use Open WebUI from the official image, pinned to an exact release and digest. It connects only to `estimator-api` (ADR-0008) and holds no provider keys.

Harden it per DEVELOPER_PLAN §8.2 (every variable name is verified for the pinned version): persistent config off so env vars and git stay the source of truth; sign-in through Entra ID with local sign-up off and access restricted on the Entra side; direct connections, user-added tool servers, community sharing, the Ollama connection and non-admin workspace tools/functions disabled; `WEBUI_SECRET_KEY` set from secrets.

Patching rule: subscribe to Open WebUI's GitHub security advisories and merge security releases within 7 days. Other upgrades follow `docs/runbooks/upgrade-open-webui.md`.

## Consequences

- Easier: no front-end code to write. The UI can be swapped later because the estimator is just an OpenAI-compatible model (ADR-0008).
- Harder: every Open WebUI upgrade needs release-note review, a backup, re-recorded contract fixtures (`tests/contract/`) and a smoke test. Renovate never auto-merges it (DEVELOPER_PLAN §9.3).
- Follow-up: M1 runs it locally and records contract fixtures. M3 applies the hardening and writes the upgrade runbook. M7 reviews its settings again.
- Isolation: no host ports (ADR-0012); its own Postgres role and database (DEVELOPER_PLAN §8.1).
- How we would know this was wrong: security releases arrive faster than the 7-day rule can absorb, or hardening settings cannot be enforced from env vars for the pinned version.

## Evidence

DEVELOPER_PLAN §1.1, §1.2, §3.1, §7.1, §8.1, §8.2, §9.3. Advisory record as recorded in the planning session.
