# ADR-0017: Python version and dev toolchain

- Status: Accepted
- Date: 2026-12-11T21:09Z
- Decided by: Agent-proposed; accepted when PR #1 was merged (`af60795`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #1 (squash commit `af60795`)

## Context

DEVELOPER_PLAN §6 asks for the latest stable CPython that all dependencies support, recorded in an M0 ADR, with versions verified rather than assumed. M0 also needs a minimal toolchain so that tests, lint, type checks and the pre-commit hooks run from day one (DEVELOPER_PLAN §11.1). Every dev dependency is a new dependency and needs a justification (DEVELOPER_PLAN §2.3, §12.2).

## Options considered

Python version:
1. **3.15** (3.15.2 is the newest stable build offered by uv on 2026-12-11) — the latest; every compiled package the plan needs publishes CPython 3.15 wheels. Cons: the newest feature release, so a dependency added later might lag.
2. **3.14** (3.14.10) — one more year of ecosystem maturity. Cons: not the latest supported version, which is what the plan asks for.
3. **3.13** — preinstalled on many systems. Cons: two releases behind, shorter remaining support.

Build backend:
1. **`uv_build`** — from the same project as uv, which the plan already uses; no extra tool. Cons: younger than the alternatives.
2. **hatchling** — mature and widely used. Cons: one more tool for no gain at this size.

How ruff and mypy run in pre-commit:
1. **Local hooks running `uv run --locked ruff|mypy`** — versions come from `uv.lock`, so pre-commit, CI and the editor agree; mypy sees the project's dependencies. Cons: needs `uv sync` before hooks run.
2. **Upstream mirror hook repos** — self-contained. Cons: a second version pin to keep in step; mypy runs without the project's dependencies.

## Decision

- **Python 3.15** (`requires-python = ">=3.15,<3.16"`, `.python-version` = `3.15`). uv installs it on first use. The Docker base image (M2) uses the matching `python:3.15` slim image, pinned by digest (**verify** at M2).
- **uv ≥ 0.13.14** (`[tool.uv] required-version`), **`uv_build==0.13.14`** as the build backend. The project version stays `0.0.0` until release-please manages it (M2, ADR-0010).
- **Dev dependency group**, exact versions, full tree in `uv.lock`:

| Package | Version | Licence | Why |
|---|---|---|---|
| pytest | 9.2.0 | MIT | Test runner (plan §6) |
| pytest-cov | 7.1.0 | MIT | Coverage gate in the test run (coverage 7.18.0, Apache-2.0) |
| ruff | 0.17.7 | MIT | Lint + format (plan §6) |
| mypy | 2.4.1 | MIT | Type checking, `strict` for the whole package (plan §2.3) |
| pre-commit | 4.7.0 | MIT | Hook runner (plan §6) |

- Hypothesis and pytest-asyncio are **not** added yet. They arrive with the first code that needs them (M5 engine properties, M1 async API), to avoid dependencies ahead of need.
- **Pre-commit hook repos are pinned by full commit SHA** with a `# frozen: vX.Y.Z` comment, like GitHub Actions (plan §2.3): `pre-commit/pre-commit-hooks` v6.0.0 and `gitleaks/gitleaks` v8.30.1. ruff and mypy run as local hooks from `uv.lock`.
- A local `no-email-addresses` hook (pygrep, no dependency) rejects email addresses other than GitHub noreply and reserved example domains (plan §2.2).
- mypy runs `strict = true` for everything; ruff selects `E,W,F,I,N,UP,B,S,C4,DTZ,SIM,PT,PGH,RUF`. `PGH` rejects blanket `noqa` / `type: ignore`; mypy's `ignore-without-code` requires error codes on ignores.
- Coverage: 80 % overall floor in `pyproject.toml`. The 95 % gate for `estimator.engine` is added to CI in M2.

## Consequences

- Easier: one command (`uv sync --locked`) gives every contributor and CI the same interpreter and tools. Hook versions cannot drift from the lockfile.
- Harder: each dependency added later must ship CPython 3.15 support. Upgrading to 3.16 (expected late 2027) is a deliberate PR with its own ADR.
- Follow-up: M1 adds the runtime dependencies (FastAPI, Uvicorn, pydantic-settings, SQLAlchemy, psycopg, structlog, the Anthropic SDK), each justified in its PR. M2 pins `astral-sh/setup-uv` by SHA and runs the same commands in CI. Renovate or a manual PR keeps these pins current.
- How we would know this was wrong: a required library has no working 3.15 release, or 3.15 causes failures that 3.14 does not. The fix would be a superseding ADR that moves to 3.14.

## Evidence

Checked 2026-12-11 (UTC):

- `uv python list` (uv 0.13.14): newest stable CPython builds 3.15.2 and 3.14.10.
- PyPI JSON API, latest releases and wheels. CPython 3.15 wheels exist for every compiled package the plan needs: pydantic-core 2.50.5, psycopg-binary 3.3.10, SQLAlchemy 2.1.10, greenlet 3.5.6, uvloop 0.24.0, httptools 0.9.0, mypy 2.4.1, coverage 7.18.0, Hypothesis 6.173.1. Pure-Python packages declare open-ended `requires-python` ranges that include 3.15: FastAPI 0.167.0, pydantic 2.14.4, pydantic-settings 2.16.4, Alembic 1.20.1, psycopg 3.3.10, Procrastinate 3.12.0, anthropic 2.20.0, structlog 26.1.0, Uvicorn 0.56.0. M1's CI run confirms them in practice.
- Release dates (PyPI): pytest 2026-10-27, pytest-cov 2026-03-21, ruff 2026-12-10, mypy 2026-10-28, pre-commit 2026-10-12, coverage 2026-11-29. All actively maintained.
- `gitleaks/gitleaks` tag `v8.30.1` was moved after release, from `8d1f98c7` (2026-02-21) to its child `83d9cd68` (2026-03-12). The only change is `.goreleaser.yml` (verified with `git diff --stat`). We pin the current target. This is the kind of tag change that SHA pinning protects against.
- Local test run: `uv run pytest`, `uv run ruff check`, `uv run mypy` and `uv run pre-commit run --all-files` pass on CPython 3.15.2.
