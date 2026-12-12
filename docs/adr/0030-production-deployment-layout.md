# ADR-0030: Production deployment layout: two targets, doco-cd outside the stack, per-service secrets

- Status: Proposed
- Date: 2026-12-12T18:10Z
- Decided by: Agent-proposed, Owner-approved (on merge of the deploy repository's PRs #1 and #2)
- PR: this PR; deploy repository PRs #1 and #2

## Context

ADR-0011 and ADR-0012 fix the shape: a private deploy repository polled by doco-cd, SOPS and age for secrets, Renovate for updates, and ingress through a Newt tunnel to the Owner's Pangolin server with no published host port. M3 turns that into files. Four facts shape the details:

- **Two targets** (D-050). Testing starts on a local ARM64 machine behind the Owner's own reverse proxy, with no tunnel. Then comes a VPS with Newt and Pangolin.
- **doco-cd applies what it polls** (0.99.1). On a deploy it starts the long-running services, and Compose starts their one-shot `service_completed_successfully` dependencies along the way. Services that carry only a job label are created and left for its scheduler (`internal/docker/compose.go`, `getStartServicesForDeploy`). It runs as root with the Docker socket mounted.
- **Roles** (plan §8.1, D-052). `migrate` owns the schema and grants the runtime role data access only.
- **Sign-in** (plan §8.2, D-051). The Owner alone at first, through Microsoft Entra ID.

## Options considered

1. **doco-cd inside the stack it deploys.** One Compose project, and Renovate updates doco-cd like any other image. Cons: a deploy can recreate the agent in the middle of applying it, and a bad doco-cd update deploys itself.
2. **doco-cd as its own Compose project, started by hand** (chosen). A deploy never touches the agent, and its update is a deliberate step. Cons: one manual command per doco-cd update.
3. **One secrets file for the whole stack.** Simpler to edit. Cons: every container sees every secret, including the Anthropic key and the database superuser password.
4. **One secrets file per service** (chosen). Each container sees only its own. Cons: a database password appears twice, in `postgres.env` and in the URL of the service that uses it. The templates say which.
5. **One Compose file per target.** Cons: the shared services drift apart. A base file plus one small overlay per target keeps a single definition (chosen).

## Decision

- **Layout** (deploy repository):
  - `compose.yaml` holds postgres, `backup`, `migrate`, estimator-api and Open WebUI.
  - `compose.vps.yaml` adds Newt and an `edge` network, with no host port.
  - `compose.local.yaml` adds one Open WebUI port, on `127.0.0.1` by default.
  - `.doco-cd.vps.yml` and `.doco-cd.local.yml` choose the files. doco-cd's poll config chooses the target.
- **doco-cd** runs from `bootstrap/compose.doco-cd.yaml`, a Compose project of its own, started by hand.
  - It only polls: no published port, and its webhook and REST API are off.
  - It reads the deploy repository with a fine-grained token: that repository only, Contents and Metadata read-only.
  - The age key and the token are Compose secrets read from git-ignored files on the server.
  - Its socket mount gives it control of the host. That is the one host-level privilege in the design.
- **Secrets:** one SOPS-encrypted dotenv file per service, `secrets/<service>.enc.env`, each with a committed template that holds placeholders only.
  - `scripts/check_encrypted.py` runs in pre-commit and CI. It refuses plaintext values, other files in `secrets/`, decrypted copies and age keys.
  - Identifying values (domains, tenant IDs) also live only in encrypted files.
- **Database roles**, created on first start by `postgres/init/10-roles.sh`:
  - `estimator` owns the schema and is used only by `migrate`.
  - `estimator_app` is the runtime role; `migrate` grants it data access after each upgrade (D-052).
  - `openwebui` owns its own database.
  - `backup` holds `pg_read_all_data` (ADR-0031).
  - `CONNECT` is revoked from `PUBLIC` on both databases.
- **Hardening:**
  - `migrate`, estimator-api, `backup` and `offsite`: read-only root filesystem, every capability dropped.
  - Every service: `no-new-privileges`.
  - Networks: `data` is internal; `app` carries Open WebUI ↔ API traffic and the API's route to Anthropic; `edge` carries Newt ↔ Open WebUI; `egress` is for `offsite` only.
- **Open WebUI signs in through Entra ID only.**
  - `ENABLE_SIGNUP`, `ENABLE_LOGIN_FORM` and `ENABLE_PASSWORD_AUTH` are false; `ENABLE_OAUTH_SIGNUP` is true; new accounts are `pending`.
  - The first account to sign in becomes admin (`utils/oauth.py` at v0.14.0), so the Owner signs in first.
  - Entra admits only users assigned to the app ("Assignment required"), at first the Owner alone.
- **Images:** pinned by version and digest. CI checks every image's digest and that the VPS target publishes no port. Renovate proposes updates as PRs, and nothing merges itself (D-051).
- **Image trust:** the estimator image is public (D-050), so the server needs no registry token. Checking signatures at deploy time remains a v1.x stretch goal (plan §8.4). The deploy runbook has the Owner verify the release's signature and attestation by hand before merging a bump.

## Consequences

- Easier: a deploy is a merge, and a rollback is a revert (ADR-0011). Both targets share one definition. A leaked container environment exposes only that service's secrets.
- Harder: a doco-cd update is a manual step. Rotating a database password touches two files (`rotate-secrets.md`). The first account to sign in becomes admin, so the first sign-in must be the Owner's.
- **The first deploy needs the release that contains app PRs #13 and #14.** `0.1.0` has no arm64 image and does not grant the runtime role.
- Not verified here: doco-cd itself (it needs the token and the age key) and Newt (it needs a Pangolin site). Loading the deploy files with doco-cd's own code was refused in this session, so `.doco-cd.*.yml` follows the 0.99.1 documentation without being parsed by doco-cd. The first deploy on the local target is the test.
- How we would know this was wrong: a deploy recreates services it should not, doco-cd cannot decrypt a secrets file, or a container needs a secret from another service's file.

## Evidence

- The whole stack ran in the cloud session (local target, throwaway secrets, the app image built from #14's branch); deploy repository PR #2 lists the checks.
  - Every service was healthy.
  - `estimator_app` got DML on `llm_calls`, only SELECT on `alembic_version`, and "permission denied for schema public" on `CREATE TABLE`.
  - `openwebui` could not connect to `estimator`.
  - Open WebUI's `/api/config` listed only the `microsoft` provider, with sign-up and the login form off.
- doco-cd 0.99.1 source and documentation (tag `v0.99.1`, commit `525441a`), read 2026-12-12: `Deploy-Settings.md`, `Poll-Settings.md`, `Advanced/Encryption.md`, `Advanced/Pre-Post-Deployment-Scripts.md`, `internal/docker/compose.go`, `internal/stages/stage_1_init.go` (it maps its data mount to the host path, so relative bind mounts work).
- Open WebUI v0.14.0 source, read 2026-12-12: `backend/open_webui/config.py`, `env.py`, `utils/oauth.py`, `routers/auths.py`, `main.py` (the callback route is `/oauth/{provider}/login/callback`).
