# Runbook: restore a backup

The Owner runs this (ADR-0016). Design: ADR-0031. Restore is rehearsed before v1.0.0 and every quarter after it (plan §8.1).

- **Last rehearsed:** never on a server. The procedure was tried in the agent's cloud session (2026-12-12, ADR-0031 Evidence).

## What exists

| Copy | Where | Kept |
|---|---|---|
| Dump before each deploy, and nightly at 02:17 UTC | the `backups` volume on the server: `/backups/<db>/<db>-<UTC time>.dump` | 14 days (`BACKUP_KEEP_DAYS`) |
| Off-site snapshot of `/backups`, nightly at 02:47 UTC | the restic repository in the bucket, encrypted | until you prune (§4) |

Each dump is a `pg_dump --format=custom` file of one database: `estimator` or `openwebui`.

## 1. Pick the dump

- The newest dump before the problem started. For a failed irreversible migration: the dump taken just before that deploy.
- List the local dumps:

```bash
docker run --rm -v estimator_backups:/backups:ro alpine ls -l /backups/estimator /backups/openwebui
```

- If the server or its disk is gone, take them from the off-site copy (§3).

## 2. Restore on the server

1. Stop the services that write, so nothing changes during the restore. Do not stop postgres:

```bash
docker compose -p estimator stop open-webui estimator-api
```

2. Also stop doco-cd, so it doesn't start them again:

```bash
docker stop doco-cd-doco-cd-1
```

3. Restore one database. `estimator` is shown here; for `openwebui`, use its dump and database. This drops and recreates the database from the dump, as the superuser. Set `F` to the dump's file name:

```bash
docker run --rm --network estimator_data -v estimator_backups:/backups:ro --env-file <(sops --decrypt /opt/estimator-deploy/secrets/postgres.enc.env) -e F=estimator/estimator-YYYYMMDDTHHMMSSZ.dump pgvector/pgvector:1.0.0-pg18 sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h postgres -U postgres -d postgres --clean --if-exists --create "/backups/$F"'
```

   (`--env-file <(…)` needs bash, and `SOPS_AGE_KEY_FILE=/opt/estimator-deploy/bootstrap/age-key.txt` set for `sops`.) The dump keeps owners and grants, so the roles `estimator`, `estimator_app`, `openwebui` and `backup` must exist; they do, unless the data volume is new (§3).

4. Start doco-cd again; it brings the services back:

```bash
docker start doco-cd-doco-cd-1
```

   If it does not, wait for the next poll or start them by hand:

```bash
docker compose -p estimator start estimator-api open-webui
```

5. Run the smoke test (`deploy.md` §2), and check that the newest `llm_calls` rows are from before the dump's time.

## 3. Restore from the off-site copy (new server, or local dumps lost)

1. Deploy the stack first (`deploy.md`): an empty data volume gets the roles from the init script. Then stop the writers as in §2.1 and §2.2.
2. Fetch the dumps from restic into the `backups` volume. The `offsite` service has the bucket settings; `restic restore` puts the files under `/restore/backups/...`:

```bash
docker compose -p estimator --profile offsite run --rm --no-deps -v estimator_backups:/restore --entrypoint restic offsite restore latest --host estimator --target /restore
```

   Then pick the dump under `/backups/backups/<db>/` in §2.3 (the snapshot's path is `/backups`, restored under the target).

3. Continue with §2.3 to §2.5.

Without `RESTIC_PASSWORD` (from the offline copy, or from `offsite.enc.env` with the age key) the off-site data cannot be read.

## 4. Pruning the off-site history (by hand, with a separate key)

The server never deletes off-site data (ADR-0031). A few times a year, from your own machine, with a bucket key that can delete (not the server's):

```bash
restic -r <RESTIC_REPOSITORY> forget --host estimator --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
```

Then `restic -r <RESTIC_REPOSITORY> check`. The bucket's version expiry removes the deleted objects for good after its delay.

## Rehearsal (quarterly)

On the local target, or on a scratch machine:

1. Restore both databases from the newest off-site snapshot (§3) into a fresh stack.
2. Sign in, open an old chat, and count the `llm_calls` rows.
3. Record the date above and any step that did not work as written.
