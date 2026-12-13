# Runbook: restore a backup

The Owner runs this (ADR-0016). Design: ADR-0031. Restore is rehearsed before v1.0.0 and every quarter after it (plan §8.1).

- **Last rehearsed:** never on a server. The procedure was tried in the agent's cloud session (2026-12-12, ADR-0031 Evidence).

## What exists

| Copy | Where | Kept |
|---|---|---|
| Dump before each deploy, and nightly at 02:17 UTC | the `backups` volume on the server: `/backups/<db>/<db>-<UTC time>.dump` | 14 days (`BACKUP_KEEP_DAYS`) |
| Off-site snapshot of `/backups`, nightly at 02:47 UTC | the restic repository in the bucket, encrypted | until you prune (§4) |

Each dump is a `pg_dump --format=custom` file of one database: `estimator` or `openwebui`.

## 0. Set up the shell (every section below uses it)

As root on the server, in bash:

```bash
cd /opt/estimator-deploy && git pull
```

```bash
export SOPS_AGE_KEY_FILE=/opt/estimator-deploy/bootstrap/age-key.txt
```

The images, exactly as deployed (never a bare tag: an older `pg_restore` cannot read a newer dump):

```bash
PG_IMAGE=$(grep -oE 'pgvector/pgvector:[^ ]+@sha256:[0-9a-f]{64}' compose.yaml | head -1); RESTIC_IMAGE=$(grep -oE 'ghcr\.io/restic/restic:[^ ]+@sha256:[0-9a-f]{64}' compose.yaml | head -1); echo "$PG_IMAGE"; echo "$RESTIC_IMAGE"
```

Both lines must print an image with `@sha256:`.

## 1. Pick the dump

- The newest dump before the problem started. For an irreversible release: the dump taken just before that deploy.
- List the local dumps (no network):

```bash
docker run --rm --network none -v estimator_backups:/backups:ro "$PG_IMAGE" ls -l /backups/estimator /backups/openwebui
```

- If the server or its disk is gone, fetch them from the off-site copy first (§3).

## 2. Restore on the server

**After an irreversible release** (`rollback.md` §3), keep this order: stop doco-cd, stop the writers, restore, **then** merge the revert of the release, then start doco-cd. Restoring first and reverting before anything restarts means neither version ever runs against the other's schema.

1. Stop doco-cd first, so it neither restarts services nor runs the nightly jobs:

```bash
docker stop doco-cd-doco-cd-1
```

2. Stop the services that write. Leave postgres running:

```bash
docker compose -p estimator stop open-webui estimator-api
```

3. End every other session on the database you restore (`estimator` here; for `openwebui`, change both names in this step and the next), so it can be dropped:

```bash
docker compose -p estimator exec postgres psql -U postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'estimator' AND pid <> pg_backend_pid()"
```

4. Restore. This drops the database and recreates it from the dump, as the superuser, and stops at the first error. Set `F` to the dump's path under the volume, for example `estimator/estimator-20261212T021700Z.dump` (or `backups/estimator/...` after §3):

```bash
docker run --rm --network estimator_data -v estimator_backups:/backups:ro --env-file <(sops --decrypt secrets/postgres.enc.env) -e F=estimator/estimator-YYYYMMDDTHHMMSSZ.dump "$PG_IMAGE" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h postgres -U postgres -d postgres --clean --if-exists --create --exit-on-error "/backups/$F"'; echo "exit: $?"
```

   **It must print `exit: 0`.** If not, do not start anything: read the error, fix it (most often a session still connected; repeat step 3), and run step 4 again. The dump keeps owners and grants, so the roles `estimator`, `estimator_app`, `openwebui` and `backup` must exist; they do, unless the data volume is new (§3).

5. Check what came back (for `estimator`):

```bash
docker compose -p estimator exec postgres psql -U postgres -d estimator -c "SELECT version_num FROM alembic_version" -c "SELECT count(*), max(ts) FROM llm_calls"
```

   The revision is the one from before the problem, and the newest `ts` is from before the dump's time.

6. After an irreversible release only: merge the revert of that release now (`rollback.md` §1, steps 1 and 2).

7. Start doco-cd again; it brings the services back on its next poll:

```bash
docker start doco-cd-doco-cd-1
```

8. Run the smoke test (`deploy.md` §2).

## 3. Restore from the off-site copy (new server, or local dumps lost)

1. Deploy the stack first (`deploy.md`), so the init script creates the roles in an empty data volume. **Straight away** do §2.1 (stop doco-cd), then §2.2. If doco-cd kept running, its nightly jobs would dump the new, empty databases and upload them as the newest snapshot.
2. List the snapshots and choose one. restic reads the bucket settings and password from the decrypted `offsite.enc.env`, and runs on Docker's default network, which exists on a fresh server:

```bash
docker run --rm --env-file <(sops --decrypt secrets/offsite.enc.env) -e RESTIC_CACHE_DIR=/tmp/restic-cache "$RESTIC_IMAGE" snapshots --host estimator
```

   Pick the newest snapshot taken **before** the loss: check its time, because a snapshot made by the new server holds empty dumps. If the list is empty or ends too early, the newest objects may have been hidden: see §3a. Then set `SNAP=<its ID>`.
3. Fetch that snapshot into the `backups` volume:

```bash
docker run --rm -v estimator_backups:/restore --env-file <(sops --decrypt secrets/offsite.enc.env) -e RESTIC_CACHE_DIR=/tmp/restic-cache "$RESTIC_IMAGE" restore "$SNAP" --host estimator --target /restore; echo "exit: $?"
```

   It must print `exit: 0`. The dumps are now under `backups/<db>/` in the volume (the snapshot's path, `/backups`, restored under the target). List them with §1's command, adding `/backups/backups/estimator`.

4. Continue with §2.3 to §2.8, with `F=backups/estimator/<file>`.

Without `RESTIC_PASSWORD` (from `offsite.enc.env` with the age key, or your offline copy) the off-site data cannot be read.

## 3a. Recover older versions after a compromised server (bucket history)

A compromised server's key can overwrite or delete the *current* objects (ADR-0031). restic then sees a damaged or empty repository, while the bucket still keeps the older **versions**, until they expire: **90 days** by default (deploy runbook §1.1). Act well within that window, from a clean machine, never the old server. Whoever took the server also holds its bucket key and `RESTIC_PASSWORD`, so nothing below uses either of them from `offsite.enc.env`.

0. **Cut the old server off first:** power it off or isolate its network, and **disable its bucket key at the provider**. Until then it could write a validly encrypted, forged snapshot into the copy below, or put delete markers on it.
Everything up to step 4 runs on the **clean machine**. The pruning key can delete bucket history, so it never touches the new server.

1. Choose a time `T` before the compromise, in UTC, for example `2026-12-01T00:00:00`, and a colon-free name for the copy, `R="recovered-$(printf %s "$T" | tr -d :)"`. Run the next steps with `TZ=UTC` and AWS CLI v2, whose timestamps compare correctly as text.
2. With the **pruning key** (it can list and read versions), copy every object as it was at `T` to the new prefix, leaving out restic's `locks/`. With the AWS CLI (any S3-compatible provider; set `E` to its endpoint, `B` to the bucket, `P` to the repository's prefix, e.g. `estimator`):

```bash
aws s3api list-object-versions --endpoint-url "$E" --bucket "$B" --prefix "$P/" --output json > versions.json
```

```bash
jq -r --arg t "$T" --arg locks "$P/locks/" '([.Versions[]? | . + {m: false}] + [.DeleteMarkers[]? | . + {m: true}]) | map(select(.LastModified <= $t and (.Key | startswith($locks) | not))) | group_by(.Key)[] | max_by(.LastModified) | select(.m | not) | [.Key, .VersionId] | @tsv' versions.json | while IFS="$(printf '\t')" read -r key vid; do aws s3api copy-object --endpoint-url "$E" --bucket "$B" --key "$R/${key#"$P"/}" --copy-source "$B/$key?versionId=$vid" < /dev/null > /dev/null || echo "FAILED $key"; done
```

   For each key, this takes the newest version at or before `T`, and skips keys deleted by then. Your provider's console or tool may offer the same as "restore to a point in time".
3. Point restic at the copy, check it, and list its snapshots. Read the secrets without echo or shell history, from your offline copy, never from the server's files:

```bash
read -rs AWS_ACCESS_KEY_ID; read -rs AWS_SECRET_ACCESS_KEY; read -rs RESTIC_PASSWORD; export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD RESTIC_REPOSITORY="s3:$E/$B/$R"
```

```bash
restic check
```

```bash
restic snapshots --host estimator
```

   `check` must report no errors. Choose the snapshot as in §3 step 2, and set `SNAP=<its ID>`.
4. Restore it **on the clean machine** into a local directory, then forget the secrets:

```bash
restic restore "$SNAP" --host estimator --target ./restore; echo "exit: $?"
```

```bash
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD RESTIC_REPOSITORY
```

   It must print `exit: 0`. The dumps are under `./restore/backups/`.
5. Copy only the dumps to the new server (after §3 step 1: doco-cd stopped), for example with `scp -r ./restore/backups root@<new server>:/root/restore-dumps`, then on the server put them into the `backups` volume:

```bash
docker run --rm --network none -v estimator_backups:/restore -v /root/restore-dumps:/src:ro --entrypoint sh "$PG_IMAGE" -c 'mkdir -p /restore/backups && cp -a /src/. /restore/backups/'; echo "exit: $?"
```

   It must print `exit: 0`. Delete both copies once §2 is done (`rm -r ./restore` on the clean machine, `rm -r /root/restore-dumps` on the server).
6. **Keep doco-cd stopped**, and before it makes any backup:
   - give the new server a **new bucket key**, with the rights in deploy runbook §1.1;
   - start a **new restic repository** for it (deploy runbook §1.3, a new prefix, a new password). Changing the password of the old repository (`restic key add` / `key remove`) is not enough, because it keeps the same master key, which the attacker may have saved.
   - Keep the recovered prefix as read-only history until it is no longer needed.
7. Continue with §2.3 to §2.8, with `F=backups/estimator/<file>`.
8. Then do a **full rotation** (`rotate-secrets.md`): whoever had the old server had every secret on it, so rotate the age key, the database passwords, the Anthropic key, the Entra client secret, the Newt secret and the GitHub token.

## 4. Pruning the off-site history (by hand, with a separate key)

The server never deletes off-site data (ADR-0031). A few times a year, from your own machine, with a bucket key that can delete (not the server's):

```bash
restic -r <RESTIC_REPOSITORY> forget --host estimator --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
```

Then `restic -r <RESTIC_REPOSITORY> check`. The bucket's version expiry removes the deleted objects for good after its delay. Keep this pruning key off the server, and rotate it like the others (`rotate-secrets.md`).

## Rehearsal (quarterly)

On the local target, or on a scratch machine:

1. Restore both databases from an off-site snapshot (§3) into a fresh stack: stop doco-cd straight after the first deploy, and choose the snapshot by its time, not `latest`.
2. Sign in, open an old chat, and count the `llm_calls` rows.
3. Once a year, also rehearse §3a: copy the versions as of a past time to a scratch prefix, run `restic check` on it, then delete the scratch prefix with the pruning key.
4. Record the date above and any step that did not work as written.
