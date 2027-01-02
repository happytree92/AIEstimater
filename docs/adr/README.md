# Architecture Decision Records

Every significant decision is recorded here as an ADR (ADR-0001). To add one, copy [`0000-template.md`](0000-template.md) to `NNNN-kebab-title.md` with the next free number, fill in every section, link the PR, and add a row to the index below in the same PR. Write an ADR for a new dependency, service or provider; a schema or data-model decision; a security posture change; any deviation from `docs/DEVELOPER_PLAN.md`; a choice between real alternatives; or a production change to profiles or models (with eval results). Accepted ADRs are immutable: to change one, write a new ADR marked "Supersedes ADR-NNNN" and set the old one's status to "Superseded by ADR-MMMM" (DEVELOPER_PLAN §12.2). Timestamps are ISO 8601 in UTC.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-record-decisions-as-adrs.md) | Record decisions as ADRs; keep the work log private | Accepted |
| [0002](0002-two-repositories.md) | Two repositories — public-ready app repo, private deploy repo | Accepted |
| [0003](0003-single-vps-docker-compose.md) | Single VPS running Docker Compose | Accepted |
| [0004](0004-python-fastapi-postgresql.md) | Python, FastAPI and PostgreSQL (with pgvector available) | Accepted |
| [0005](0005-deterministic-pricing-engine.md) | A deterministic pricing engine owns every number | Accepted |
| [0006](0006-structured-line-items-and-text-search.md) | Structured line items first; text search before embeddings | Proposed |
| [0007](0007-open-webui-front-end.md) | Open WebUI as the front end, pinned and hardened | Accepted |
| [0008](0008-estimator-as-openai-compatible-model.md) | Expose the estimator to Open WebUI as an OpenAI-compatible model | Accepted |
| [0009](0009-no-third-party-llm-gateway.md) | No third-party LLM gateway; a thin in-app profile layer | Accepted |
| [0010](0010-release-chain.md) | Release chain — Conventional Commits, release-please, SemVer, signed images | Accepted |
| [0011](0011-gitops-deploy.md) | GitOps deploy — deploy repo, doco-cd, SOPS/age, Renovate | Accepted |
| [0012](0012-pangolin-newt-ingress.md) | Ingress through Pangolin with a Newt tunnel; no published host ports | Accepted |
| [0013](0013-postgres-backed-job-queue.md) | Background jobs in worker mode with a Postgres-backed queue | Accepted (queue library: Proposed) |
| [0014](0014-eval-suite-gates-model-changes.md) | An eval suite gates every change to prompts, profiles, models and the orchestrator | Accepted |
| [0015](0015-single-tenant.md) | Single-tenant — one instance per organization | Proposed |
| [0016](0016-no-agent-production-access.md) | Agents have no production access; the Owner runs production from runbooks | Proposed |
| [0017](0017-python-version-and-dev-toolchain.md) | Python version and dev toolchain | Accepted |
| [0018](0018-handoff-audit-log-and-decision-guide.md) | Handoff file, audit log and decision guide in the app repo | Accepted |
| [0019](0019-web-stack-and-configuration-contract.md) | Web stack dependencies and the configuration contract | Accepted |
| [0020](0020-profile-schema-effort-and-refusal-fallback.md) | Profile schema: `effort` instead of `temperature`, and opt-in refusal fallback | Accepted |
| [0021](0021-database-access-and-llm-calls-schema.md) | Database access stack and the `llm_calls` schema | Accepted |
| [0022](0022-chat-completions-behaviour.md) | Chat completions: provider calls, errors, refusals and recording | Accepted |
| [0023](0023-container-image-and-dev-stack.md) | Container image and the local development stack | Accepted |
| [0024](0024-ci-workflow.md) | The CI workflow: what it runs, and how it scans | Accepted |
| [0025](0025-release-automation-tokens-and-triggers.md) | Release automation: release-please's token, and what starts publishing | Accepted |
| [0026](0026-image-publishing-and-signing.md) | Publishing the release image, and when to sign it | Accepted |
| [0027](0027-claude-review-workflow.md) | The Claude review workflow, and the evals placeholder | Accepted |
| [0028](0028-public-repository-fresh-history-and-licence.md) | A public repository with a fresh history, under PolyForm Strict 1.0.0 | Accepted |
| [0029](0029-multi-platform-release-images.md) | Multi-platform release images, built on native runners | Proposed |
| [0030](0030-production-deployment-layout.md) | Production deployment layout: two targets, doco-cd outside the stack, per-service secrets | Proposed |
| [0031](0031-backups.md) | Backups: a pre-migrate dump, nightly dumps, and encrypted restic copies to an S3 bucket whose history the server's key cannot delete | Proposed |
| [0032](0032-manual-preview.md) | Price a manual draft before automating research | Proposed |
| [0033](0033-private-workspace.md) | Private drafts and frozen exports | Proposed |
| [0034](0034-confirmed-job-history.md) | Confirm historical work before using it | Proposed |
| [0035](0035-component-review.md) | Controlled component review | Accepted |
| [0037](0037-invoice-reviews.md) | Correcting private invoice reviews | Accepted |
| [0038](0038-markup-and-card-fee.md) | Markup and card fee as shop settings | Accepted |
| [0039](0039-chat-quote-tools.md) | The chat builds quotes with tools | Accepted, changed in part by ADR-0042 |
| [0040](0040-chat-on-openai.md) | The chat can run on OpenAI | Accepted |
| [0041](0041-goal-and-roadmap.md) | One goal, three measures and one roadmap | Accepted |
| [0042](0042-suggested-values.md) | Suggest likely values, let the AI read, and have the owner accept | Accepted, partly built |
| [0043](0043-vehicle-fields.md) | Keep the vehicle as four fields, entered by the owner | Accepted |
| [0044](0044-accepting-a-quote.md) | What counts as the owner's yes to a quote | Accepted |
| [0045](0045-past-invoices-from-quickbooks.md) | Load past invoices from one file into a table of their own | Proposed |
| [0046](0046-rates-and-fit-in-the-chat.md) | A rate for one quote, what the past job had, and a fit that waits | Proposed |
| [0047](0047-research-in-the-chat.md) | The chat looks things up on the web, in a request of its own | Proposed |
| [0048](0048-own-job-lists.md) | Keep a corrected parts list and start the next quote from it | Proposed |
| [0049](0049-open-a-pasted-cart-link.md) | Open a cart link that the owner pastes, and nothing else on that site | Proposed |
| [0050](0050-sections-options-and-versions.md) | Sections, "if needed" lines, versions and a budget as optional fields | Proposed |
| [0051](0051-customer-privacy.md) | The customer's name stays here, old messages go, and a customer can be deleted | Accepted |
| [0052](0052-pdf-link-in-the-chat.md) | The chat gives the PDF through a private link that works for 24 hours | Accepted |
| [0053](0053-repair-page-read-here.md) | A repair-information page is read on the owner's server and not kept | Accepted |
| [0054](0054-engine-facts-with-a-source.md) | Engine facts come from the VIN, the shop's manuals or a linked page | Accepted |
| [0055](0055-the-chat-is-the-only-assistant.md) | The chat is the only assistant | Accepted |
