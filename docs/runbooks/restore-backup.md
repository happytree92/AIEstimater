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

## 3a. After a compromised server: recover the bucket history, in this order

A compromised server's key can overwrite or delete the *current* objects (ADR-0031). restic then sees a damaged or empty repository, while the bucket still keeps the older **versions** until they expire: **90 days** by default (deploy runbook §1.1). Whoever had the server also had everything on it: the age key (and so every file in `secrets/`), the GitHub token, and every secret those files hold. So nothing from the old server is trusted again, and the steps run strictly in this order. "Clean machine" means your own machine, never the old or the new server.

### A. Contain (first, before anything else)

1. Power the old server off, or cut its network.
2. At each provider, **revoke** the old server's credentials:
   - its bucket key;
   - the doco-cd GitHub token;
   - the Anthropic API key;
   - the Entra client secret;
   - the Newt credentials (on the Pangolin site).

   From here on, nothing the attacker copied can reach the bucket, the deploy repository, Anthropic, Entra or Pangolin.

### B. New trust roots

3. Create a **new GitHub token** for doco-cd (`deploy.md` §1.1, item 7). It is needed to clone the repository in the next step, and it goes on the new server only.
4. Set up the new server with `deploy.md` §1.2, using that token and creating **a new age key**. **Stop before §1.5**: doco-cd stays off.
5. On the clean machine, put the new server's public key in `.sops.yaml`, replacing the old one.

### C. Recover the data (clean machine; can run alongside B)

6. Prepare the shell: `umask 077`, `TZ=UTC`, AWS CLI v2, and in a clone of the deploy repository only §0's line that sets `RESTIC_IMAGE` and `PG_IMAGE` by digest (the rest of §0 is for the server). Then set these values:
   - `T`, a time before the compromise, in UTC as `YYYY-MM-DDTHH:MM:SS`, e.g. `2026-12-01T00:00:00`;
   - `R="recovered-$(printf %s "$T" | tr -d :)"`, a colon-free name for the copy;
   - `E` the provider's endpoint, `B` the bucket, `P` the repository's prefix (e.g. `estimator`).

   Then read the **pruning key** and `RESTIC_PASSWORD` from your offline copy, without echo or shell history:

```bash
read -rsp 'Access key ID: ' AWS_ACCESS_KEY_ID; echo; read -rsp 'Secret access key: ' AWS_SECRET_ACCESS_KEY; echo; read -rsp 'restic password: ' RESTIC_PASSWORD; echo; export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD RESTIC_REPOSITORY="s3:$E/$B/$R"
```

7. Copy every object as it was at `T` to the new prefix, leaving out restic's `locks/`:

```bash
aws s3api list-object-versions --endpoint-url "$E" --bucket "$B" --prefix "$P/" --output json > versions.json
```

```bash
jq -r --arg t "$T" --arg locks "$P/locks/" '([.Versions[]? | . + {m: false}] + [.DeleteMarkers[]? | . + {m: true}]) | map(select(.LastModified[0:19] <= $t and (.Key | startswith($locks) | not))) | group_by(.Key)[] | max_by(.LastModified[0:19]) | select(.m | not) | [.Key, .VersionId] | @tsv' versions.json | while IFS="$(printf '\t')" read -r key vid; do aws s3api copy-object --endpoint-url "$E" --bucket "$B" --key "$R/${key#"$P"/}" --copy-source "$B/$key?versionId=$vid" < /dev/null > /dev/null || echo "FAILED $key"; done
```

   For each key, this takes the newest version at or before `T` (comparing the first 19 characters, so either timestamp format works), and skips keys deleted by then. Your provider's console or tool may offer the same as "restore to a point in time".
8. Check the copy and choose a snapshot, with the pinned restic image:

```bash
docker run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e RESTIC_PASSWORD -e RESTIC_REPOSITORY "$RESTIC_IMAGE" check
```

```bash
docker run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e RESTIC_PASSWORD -e RESTIC_REPOSITORY "$RESTIC_IMAGE" snapshots --host estimator
```

   `check` must report no errors. Choose the newest snapshot before the compromise, and set `SNAP=<its ID>`.
9. Restore it into a local directory, then forget the secrets:

```bash
mkdir -p restore && docker run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e RESTIC_PASSWORD -e RESTIC_REPOSITORY -v "$PWD/restore:/restore" "$RESTIC_IMAGE" restore "$SNAP" --host estimator --target /restore; echo "exit: $?"
```

```bash
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD RESTIC_REPOSITORY
```

   It must print `exit: 0`. The dumps are under `./restore/backups/`. With rootful Docker on Linux they belong to root, so take them back before copying or deleting them:

```bash
sudo chown -R "$(id -u):$(id -g)" restore
```

### D. Every secret new, under the new age key (one PR)

10. Write **every** file in `secrets/` afresh from its template (`secrets/*.env.example`; `deploy.md` §1.3), with new values only, and encrypt each for the new key:
    - new database passwords, `ESTIMATOR_API_KEY` and `WEBUI_SECRET_KEY`;
    - a new Anthropic key, a new Entra client secret, new Newt credentials;
    - a **new bucket key** with the rights in `deploy.md` §1.1, and a **new restic repository** for the new server (`deploy.md` §1.3: a new prefix and a new password). Changing the old repository's password (`restic key add` / `key remove`) would not be enough, because it keeps the master key the attacker may have saved.

    Open the PR, check CI, merge. The old encrypted files stay in git history, but every value in them is revoked by now.

### E. Restore, and only then start doco-cd

11. Copy only the dumps to the new server (for example `scp -r ./restore/backups root@<new server>:/root/restore-dumps`), then delete the local copy at once (`rm -r ./restore`).
12. Start doco-cd (`deploy.md` §1.5) so it deploys the stack with the new secrets. **Straight away** stop it again with §2.1, then do §2.2.
13. Put the dumps into the `backups` volume, then delete the server copy:

```bash
docker run --rm --network none -v estimator_backups:/restore -v /root/restore-dumps:/src:ro --entrypoint sh "$PG_IMAGE" -c 'mkdir -p /restore/backups && cp -a /src/. /restore/backups/'; echo "exit: $?"
```

   Only once it has printed `exit: 0`, delete the server copy:

```bash
rm -r /root/restore-dumps
```
14. Restore with §2.3 to §2.8 and `F=backups/estimator/<file>` (then `openwebui`). §2.7 starts doco-cd again.
15. Go through every row of `rotate-secrets.md` and confirm it is done. The age-key and `RESTIC_PASSWORD` rows were covered by parts B and D (a new key and a new repository): don't run their procedures, which assume the old key and the old repository. Open WebUI's own API keys are off (`ENABLE_API_KEYS` defaults to false in 0.14.0 and compose doesn't set it); if they were ever turned on, delete every user's keys after the restore. Keep the recovered prefix as read-only history until it is no longer needed.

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
