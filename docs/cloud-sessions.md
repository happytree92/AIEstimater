# Working in a cloud session

Notes for agents in a cloud container, moved out of `HANDOFF.md` on 2026-12-22.

## Tools

- **uv** must be 0.13.14 or later. If the preinstalled one is older, run `pip install --user --upgrade uv==0.13.14`. If uv warns about `UV_NATIVE_TLS`, set `UV_SYSTEM_CERTS=1` instead.
- **gitleaks** (pre-commit) builds from source with Go. If Go is missing, pre-commit tries to download it.
- **PostgreSQL for integration tests** refuses to run as root. Start one as the `postgres` user:

  ```bash
  su postgres -s /bin/bash -c "/usr/lib/postgresql/16/bin/initdb -D /var/lib/postgresql/estimator-test/data -A trust -U postgres && /usr/lib/postgresql/16/bin/pg_ctl -D /var/lib/postgresql/estimator-test/data -o '-p 55432 -c listen_addresses=127.0.0.1 -k /var/lib/postgresql/estimator-test' -l /var/lib/postgresql/estimator-test/server.log -w start"
  ```

  Then `createdb` `estimator_test` and set `ESTIMATOR_TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:55432/estimator_test`.
- **Docker:** start the daemon with `dockerd &`. Builds go through the proxy and must trust its CA. Use `--network host --build-arg HTTPS_PROXY=$HTTPS_PROXY`, and pass the CA bundle as the build secret the Dockerfile reads: `--secret id=buildca,src=<the proxy's CA bundle>`. Docker Hub can rate-limit anonymous pulls (429). Retry later.
- **GHCR images** need `pkg-containers.githubusercontent.com` in the environment's allowed hosts (D-028).
- **No real provider key in the container.** To exercise the full path, point `ANTHROPIC_BASE_URL` at a small stub that answers `POST /v1/messages` with a Messages API event stream (D-027). Bind it to `0.0.0.0` when it runs in a container. `tests/unit/orchestrator/test_llm.py` shows the format.

## GitHub

- The API may allow only repository-scoped endpoints, and `gh pr` or `gh issue` may be refused. Use `gh api repos/happytree92/AIEstimater/...`.
- PRs opened by an agent show the Owner's handle as author, so the Owner can't formally approve them (`security.md` §1.2).
- **Creating a PR through the API can append a footer with the session link,** which D-035 forbids. Edit the description right after creating it (`gh api -X PATCH .../pulls/N -F body=@file`). An edit leaves only the generic footer, which is accepted (D-038).
- **Stacked PRs:** when the bottom one is squash-merged, check that `main`'s tree equals its head (`git rev-parse origin/main^{tree} <head SHA>^{tree}`). Then on the next branch run `git merge -s ours --no-edit origin/main`, push, and retarget its PR to `main`. A plain merge conflicts. Never rebase or force-push (D-016).
- **The gitleaks `v8.30.1` tag was moved once** (ADR-0017). Always pin by SHA.
