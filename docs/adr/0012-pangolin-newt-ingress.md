# ADR-0012: Ingress through Pangolin with a Newt tunnel; no published host ports

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

Users reach Open WebUI from their browsers. The Owner already runs a Pangolin server. The aim is that nothing on the VPS listens publicly, which keeps the attack surface small and fits the Open WebUI risk noted in ADR-0007.

## Options considered

1. Pangolin with a Newt container on the VPS making an outbound tunnel — no inbound ports; reuses infrastructure the Owner already runs. Cons: depends on the Owner's Pangolin server being up.
2. A reverse proxy on the VPS with published ports 80/443 — standard and self-contained. Cons: the VPS listens publicly; TLS and exposure are ours to manage on that host.
3. Expose Open WebUI's port directly — simplest. Cons: unacceptable exposure.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Run the `newt` container (official image, pinned) on the VPS. It opens an outbound tunnel to the Owner's Pangolin server. The Pangolin resource targets `http://open-webui:8080` over the shared Docker network. **No host ports are published in production** (DEVELOPER_PLAN §3.1). Only `newt` can reach `open-webui`; only `open-webui` can reach `estimator-api`.

Use separate Docker networks where practical: edge (newt ↔ open-webui), app (open-webui ↔ api) and data (api, worker, migrate, open-webui ↔ postgres) (DEVELOPER_PLAN §8.1).

## Consequences

- Easier: the VPS firewall can close all inbound traffic except management (DEVELOPER_PLAN §11.2). Sign-in is still handled by Open WebUI with Entra ID (ADR-0007).
- Harder: availability depends on the Pangolin server and the tunnel. Debugging access issues spans two hosts.
- Follow-up: M3 adds the Newt service to the production Compose and its secrets to `secrets/newt.enc.env`. The Owner creates the Pangolin site and resource. A second resource for an upload page is open (DEVELOPER_PLAN §13 Q6); the default is CLI/admin API only.
- The automated reviewer flags any widened network exposure (DEVELOPER_PLAN §14.4 item 7).
- How we would know this was wrong: a production `compose.yaml` needs a published port to work, or tunnel outages become a regular cause of downtime.

## Evidence

DEVELOPER_PLAN §3.1, §5.2, §8.1, §11.2, §13 Q6, §14.4.
