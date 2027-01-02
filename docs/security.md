# Security

This page holds the security checklists for the project. The full baseline is [DEVELOPER_PLAN §8](DEVELOPER_PLAN.md#8-security-baseline). The threat model is in §4.

**Reporting a vulnerability:** do not open a public issue. Use GitHub private vulnerability reporting (the repository's **Security** tab → **Report a vulnerability**). See [`SECURITY.md`](../SECURITY.md).

## 1. GitHub settings checklist (Owner applies)

The agent cannot change GitHub settings (ADR-0016). Apply these to the app repo, tick them off, and record the date. GitHub's menus change: if a setting has moved, **verify** against current GitHub docs.

Applied on: _not yet_

### 1.1 Account

- [ ] Two-factor authentication is on for the project handle.
- [ ] The account's commit email is private (Settings → Emails → "Keep my email addresses private"), so only the noreply address is used.
- [ ] Optional: "Block command line pushes that expose my email" is on.

### 1.2 Branch protection for `main`

Use a ruleset: Settings → Rules → Rulesets → New ruleset → **Import a ruleset** → [`.github/rulesets/main.json`](../.github/rulesets/main.json). It sets every rule below except the approvals note; `tests/unit/test_workflows.py` checks that it requires exactly the `ci.yml` jobs. If the file changes, edit the ruleset on GitHub to match (or delete and import it again).

- [ ] Require a pull request before merging.
- [ ] Required approvals: see the note below.
- [ ] Dismiss stale approvals when new commits are pushed.
- [ ] Require status checks to pass: the four `ci.yml` jobs, **Lint, types, tests and migrations**, **Secret scan (gitleaks, whole history)**, **Image build and vulnerability scan** (ADR-0024) and **Image build (linux/arm64)** (ADR-0029). They appear in the list after the workflow has run once.
- [ ] Require branches to be up to date before merging.
- [ ] Require linear history.
- [ ] Block force pushes.
- [ ] Restrict deletions.
- [ ] Do not allow bypassing the rules (or allow only the Owner, for emergencies, and record each use).

> **Note on approvals.** GitHub does not let anyone approve their own pull request. If agent PRs are opened through the Owner's own account, "required approvals ≥ 1" would block every merge. Two options:
> 1. Require a PR with **0** required approvals. Only the Owner has write access, so only the Owner can merge; the Owner reviews before merging. (Simplest.)
> 2. Give the agent its own machine account with write access, and require 1 approval. The Owner's approval is then enforced by GitHub. (Stronger, one more account to manage.)
>
> Record the choice here: _not yet decided_

### 1.3 Tags

- [ ] A tag ruleset for `v*` blocks deletion and updates (release tags are immutable; DEVELOPER_PLAN §2.1 rule 7): import [`.github/rulesets/release-tags.json`](../.github/rulesets/release-tags.json). Tag creation stays allowed for the release App.

### 1.4 Code security

- [ ] Dependabot alerts on.
- [ ] Secret scanning and push protection on (free on a public repository). gitleaks in pre-commit and in CI stays on as well.
- [ ] Private vulnerability reporting on.

### 1.5 Actions

Settings → Actions → General:

- [ ] Allow only actions you select: GitHub-owned actions plus this allowlist, which grows per workflow:
  - `astral-sh/setup-uv@*` (`ci.yml`)
  - `anchore/scan-action@*` (`ci.yml`)
  - `googleapis/release-please-action@*` (`release-please.yml`)
  - `docker/setup-buildx-action@*`, `docker/login-action@*`, `docker/metadata-action@*`, `docker/build-push-action@*` (`publish.yml`)
  - `sigstore/cosign-installer@*` (`publish.yml`; `actions/attest-build-provenance` is GitHub-owned)
  - `anthropics/claude-code-action@*` (`review.yml`), and `oven-sh/setup-bun@*`, which that action runs inside itself (pinned by SHA in its `action.yml`). GitHub checks every action when a job starts, even steps that would be skipped, so without this entry the review job fails at setup.

  Workflows pin each action by full commit SHA (ADR-0024).
- [ ] Require actions to be pinned to a full-length commit SHA, if offered (**verify**).
- [ ] Workflow permissions: default `GITHUB_TOKEN` to **read-only**. Each workflow asks for what it needs (DEVELOPER_PLAN §9.1).
- [ ] "Allow GitHub Actions to create and approve pull requests": keep it **off**. It is one switch: it would also let any workflow with `pull-requests: write` approve PRs, which could satisfy a required approval. release-please uses a GitHub App token instead (§1.6, ADR-0025, D-043), and has no fallback that would need this setting.
- [ ] No self-hosted runners (DEVELOPER_PLAN §8.4).
- [ ] Require approval for workflow runs from outside contributors: **Require approval for all external contributors** (Settings → Actions → General → Approval for running fork pull request workflows from contributors). `review.yml` and `evals.yml` also skip forks, and fork pull requests get no secrets.

### 1.6 Secrets

- [ ] Separate Anthropic keys for dev, CI review, CI evals and production, each with a spend limit (DEVELOPER_PLAN §8.3).
- [ ] The CI review and CI eval keys are the only Anthropic keys stored as repository secrets (ADR-0027):
  - `ANTHROPIC_API_KEY_REVIEW`: used by `review.yml`. Without it, the review is skipped with a notice.
  - `ANTHROPIC_API_KEY_EVALS`: reserved for `evals.yml` (the harness arrives in M6).
  - `OPENAI_API_KEY_EVALS` is for local runs only ([evals](../evals/README.md)). Don't add it to GitHub.
  - Optional repository variable (not a secret) `REVIEW_MODEL`: the review model; default `claude-sonnet-5-5`.
- [ ] **Release App (ADR-0025):** create a GitHub App with contents, pull requests and issues set to read and write (no webhook), install it on this repository only, then add its client ID as the repository **variable** `RELEASE_APP_CLIENT_ID` and its private key as the **secret** `RELEASE_APP_PRIVATE_KEY`. The workflow mints a one-hour token per run (`actions/create-github-app-token`, GitHub-owned). Release PRs then get CI and must pass the required checks like any other PR. Until the App is configured, the release job only posts a notice; it never falls back to `GITHUB_TOKEN`.

### 1.7 Visibility

- [ ] The repository is **public** under PolyForm Strict 1.0.0, with a fresh history (ADR-0028). The first repository is kept **private** as `AIEstimater-archive`: its pull-request references still hold commits with tool attribution and old session IDs, so it must never be made public.
- [ ] The release image's package on GHCR: decide whether it is public (anyone can pull) or private (the VPS logs in with a read-only token). It follows the repository's visibility only if linked; **verify** after the first release.
- [ ] Before any change of visibility, run the anonymity check again: every commit on every ref, every file version, issue and PR text, and gitleaks over the history (audit log part 24).

## 2. Repository guardrails (in place from M0)

| Control | Where | Catches |
|---|---|---|
| gitleaks | pre-commit; CI (`ci.yml`, every commit in the history) | Secrets in staged changes; secrets anywhere in the history |
| ruff, mypy, pytest, Alembic round trip | CI (`ci.yml`) | Lint, type and test failures; migrations that don't downgrade |
| Grype image scan | CI (`ci.yml`) | Fixable high or critical vulnerabilities in the image |
| `detect-private-key` | pre-commit | Private key blocks |
| `no-email-addresses` | pre-commit | Email addresses other than GitHub noreply and reserved example domains |
| `check-added-large-files` | pre-commit | Accidentally committed data dumps (> 500 KB) |
| `no-email-addresses-in-commit-message` | commit-msg | The same email check, on the commit message |
| `no-attribution-links-in-commit-message` | commit-msg | Tool attribution trailers, session links and attribution footers (D-035) |
| `.gitignore` | repo root | `.env*`, `data/`, dumps, keys |
| Pinned hook repos | `.pre-commit-config.yaml` | Moved or poisoned tags (pinned by commit SHA) |

`uv run pre-commit install` installs both hook types (`default_install_hook_types`). A clone set up before D-035 has only the pre-commit hooks: run it again to add the commit-msg hooks.

These checks reduce risk; they do not replace review. Names, company details and real customer data are only caught by people and by the automated reviewer (DEVELOPER_PLAN §14.4).

## 3. Open risks

| Risk | Found | Status |
|---|---|---|
| Open WebUI 0.14.0 "Tether" lets signed-in users add their own models, with no setting found to disable it. This weakens "estimator-api is the only model connection" (ADR-0008). | 2026-12-11, M1 research (`docs/open-webui.md`) | **Open: Owner decision before milestone 5 ends.** Options: egress rules for `open-webui`, an older release, or an upstream switch. |
| `llm_calls` stores full prompts and answers. | 2026-12-11, M1 PR C | **Closed 2027-01-01 (D-118, ADR-0051):** names and contact details are taken out before they are stored, and rows older than 90 days are deleted. |
| The code that finds customer names can miss an unusual one. | 2027-01-01, ADR-0051 | Accepted. "customer: …" always works. |
| In the dev stack, `open-webui` can reach the internet through the `app` network. Production must restrict its egress (relevant to the Tether risk above). | 2026-12-11, M1 PR E | Dev only; to be handled in the M3 production Compose file. |

## 4. Threat model

Reviewed 2026-12-23, for 0.10.0, 2026-12-24, for 0.12.0, 2026-12-28, for 0.13.0, and 2026-12-31, for 0.14.0. New in 0.12.0: past invoices from a CSV file (administrators only, invented invoices only until milestone 5, a saved one can be deleted since 0.16.0) and the owner's yes before a PDF (ADR-0044). New in 0.13.0: quotes use those invoices, so their descriptions and part numbers can reach the AI. New in 0.14.0: a web search in a request of its own, whose text code writes from the vehicle and the work, and whose results are data (ADR-0047). Still open: a name that is on no quote can go out if the AI writes it into the work. Repeat it when a new source, a new way in or real records are added. **What we protect:** customer details, the shop's prices and history, the AI key, and the trust that a quote is right.

Boundaries: browser to gateway, gateway to the chat and the workspace, the app to the database, the app to the AI provider, and code from GitHub to the server.

| Threat (STRIDE) | In place | Still to do, before real records (milestone 5) |
|---|---|---|
| **Someone else signs in** (spoofing) | Two separate workspace passwords. Five wrong ones block that address for 15 minutes (ADR-0051). The chat has its own accounts, and new ones wait for approval. Ports are local only. | Set and test access limits at the gateway and in the app |
| **A quote or record is changed** (tampering) | Code sets every price. Exports are frozen, and need the owner's yes. The app's database role can't change tables. | – |
| **Text in an invoice, page or cart steers the AI** (tampering) | Tool results count as data. The AI can't set a price. Web pages are read in a request of their own, without the quote's tools. Code drops most findings about money or time. A link is only a page found in the same search; open it to check. Code takes every address, image and HTML tag out of the AI's own text, so a page can't make it send data out or show a false link (ADR-0047). | Test with hostile text for each new source (3.0a, 6, 7 and 8) |
| **A pasted link makes the app open something else** (tampering, disclosure) | Only a link in the owner's latest message counts. Code takes the cart ID out of it and builds the address: one page on one host, once for each paste, no redirect, no login or cookie, 20 seconds, 2 MB unpacked, HTML only. Nothing on the page is run. `ESTIMATOR_OPEN_CART_LINKS=false` turns it off (ADR-0049). Tests: other hosts, redirects, size, time, and links in older turns or from the AI. | The host name is resolved without a check of the address behind it |
| **A VIN tells more than it should** (disclosure) | The app sends a VIN to one fixed address of NHTSA, and only with a right check digit: no cookie, no redirect, 10 seconds, small answers only. The AI, `llm_calls` and the logs never hold it, and the app doesn't save it. `ESTIMATOR_LOOK_UP_VINS=false` turns it off (ADR-0054). | The chat window keeps the message with the VIN |
| **Somebody else opens a quote's PDF** (disclosure) | A signed link with an end: 24 hours, one export, not in the logs (ADR-0052). | Whoever has the link can open it until then. There is no way to take one link back; a new API key ends all of them |
| **A repair page reaches an AI** (disclosure) | Code reads it in memory, in the workspace. Nothing stores or logs it (ADR-0053). | Ticked rows are part of the quote, which the chat's AI sees. A page attached in the chat goes to the AI |
| **A pasted cart reaches the AI, the stored calls or the logs** (disclosure) | Before a request is built, code replaces the cart text or the link with a fixed note, in every turn, also for titles, suggested replies and refused carts. Prices, the link and personal details stay out of `llm_calls` and the logs, also the HTTP library's. Tests search all of them after whole chats. | A piece without a mark of the supplier's page isn't noticed: a brand and number cut before "Info", amounts without their row, a subtotal alone, or parts typed or copied into a table of your own. Owners send such lists as well. The workspace's assistant and suggestions refuse a cart or its link. The chat window keeps the paste until the chat is deleted |
| **Nobody can say how a price came about** (repudiation) | Each line shows its source, and every AI call is recorded | Tie each quote to the signed-in user |
| **Customer details leak** (disclosure) | Invented data only. Code takes the customer's name, phone number, e-mail address, VIN and street address out of every chat message before it is sent or stored. AI messages go after 90 days, and an administrator can delete a customer (ADR-0051). Logs hold no chat text. Privacy checks run on every commit. From a QuickBooks file, descriptions and part numbers can reach the AI and another customer's quote, so they have to be checked for names. Its customer and price columns, notes and invoice numbers don't go to the AI. A web search from the chat holds only the vehicle, the work and a fixed question, in the owner's own words and a closed list of shop words. None goes out with any part of the name of a customer in that chat, a phone number, an e-mail address or a VIN. License plates, street addresses and names that aren't on the quote are not recognized as such (ADR-0047). | Decide what may go to the AI provider, how long it's kept, and how it's deleted |
| **The app or the budget is used up** (denial of service) | – | A spending limit on the AI key, set by the Owner. A cap in the app. Memory limits on the containers. |
| **A container gets more rights than it needs** (elevation) | The app doesn't run as root. The database has no way to the internet. | Drop the rights that the containers don't use |
| **A bad dependency or image** (supply chain) | Everything is pinned, scanned, signed and built in CI | Turn on the GitHub settings in §1.4. Verify signatures when deploying. |

- **Standard:** OWASP ASVS 5.0, level 1 now. Level 2 for sign-in, sessions, access and data protection before real records (proposed).
- **Laws:** one shop in one country, not sold as a product. The EU Cyber Resilience Act and Accessibility Act don't apply unless that changes. The Owner checks local privacy rules before milestone 5.

## 5. Later sections

- Open WebUI hardening checklist: M3 (DEVELOPER_PLAN §8.2).
- Network, Postgres roles and backups: M3 (DEVELOPER_PLAN §8.1).
- Supply chain (image signing, provenance, scanning): M2 (DEVELOPER_PLAN §8.4).
- Threat model: done, see §4.
