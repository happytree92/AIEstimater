# ADR-0031: Backups: a pre-migrate dump, nightly dumps, and encrypted restic copies to an S3 bucket whose history the server's key cannot delete

- Status: Proposed
- Date: 2026-12-12T18:10Z
- Decided by: Owner (D-048, D-049); details agent-proposed, Owner-approved on merge of the deploy repository's PR #3
- PR: this PR; deploy repository PR #3
- Supersedes: "`migrate` dumps both databases" in plan §3.1, §8.1 and §9.3

## Context

Plan §8.1 asks for encrypted nightly backups of both databases, kept off-site, and a dump before every deploy. The Owner chose two things:

- **D-048:** a separate one-shot `backup` service on the server's own PostgreSQL image, with `migrate` waiting for it.
- **D-049:** an S3-compatible bucket at another provider, encrypted before upload.

Three facts shape the rest:

- doco-cd can run a Compose service on a cron schedule, as a job (0.99.1, `Advanced/Job-Scheduling.md`).
- Whoever controls the server should not be able to erase the off-site history.
- restic, the obvious encrypting uploader, must delete its own lock files, so a key that cannot delete may not work with it.

The raw-document volume (plan §8.1) arrives with M4 and is added then.

## Options considered

For the off-site copy:

1. **restic** (chosen). It encrypts on the client, deduplicates, takes snapshots, checks itself, works with any S3-compatible store, is one static binary and has an official multi-arch image. BSD-2-Clause. Cons: one more image, and its own repository format.
2. **rclone plus a separate encryption step** (`age` or rclone's crypt remote). Cons: two tools to get right, no deduplication or snapshots, and pruning by hand.
3. **pgBackRest or WAL-G** (physical backups and point-in-time recovery). Cons: much more to run and learn than nightly dumps of two small databases need.

For keeping the history safe from the server:

1. **A key that cannot delete.** Cons: restic needs to remove its lock files, so it may fail with some providers.
2. **The server never deletes, and the bucket keeps what is deleted** (chosen). No `forget` or `prune` runs on the server, and the bucket keeps old object versions or uses object lock. The Owner prunes by hand with a separate key. Cons: storage grows until the Owner prunes.

## Decision

- **`backup` service** (deploy repository, `backup/dump.sh`):
  - It runs on the same pinned PostgreSQL image as the server, as the role `backup`, which is in `pg_read_all_data` and can change nothing.
  - It writes one `pg_dump --format=custom` file per database, under a temporary name. It checks the file with `pg_restore --list`, then renames it to `/backups/<db>/<db>-<UTC timestamp>.dump`, mode 600.
  - `migrate` depends on it (`service_completed_successfully`), so no migration runs without a fresh dump.
  - It also runs nightly at 02:17 UTC as a doco-cd job.
- **Local retention:** after both dumps succeed, local dumps older than `BACKUP_KEEP_DAYS` (default 14) are deleted. They are plaintext on the server's own disk, the same trust boundary as the database.
- **`offsite` service** (`backup/offsite.sh`): restic 0.18.1, from restic's own image `ghcr.io/restic/restic`.
  - It runs nightly at 02:47 UTC as a doco-cd job.
  - It encrypts on the server, then uploads `/backups` to the bucket.
  - It never creates the repository: when it is missing (restic exit code 10) the run fails with a message, so a mistyped `RESTIC_REPOSITORY` cannot start an empty one. The Owner initializes it once by hand (`deploy.md` §1.3).
  - **It never runs `forget` or `prune`.**
  - It sits behind the Compose profile `offsite`: on for the VPS target, and off for the local target until a bucket exists.
- **Bucket:** at a provider other than the server's.
  - Versioning is on (or object lock in compliance mode), with old versions expiring after a period the Owner sets (default: 90 days).
  - **The server's key** reaches only this bucket and may list, read, write and delete *current* objects (restic removes its own lock files). It may **not** delete object versions, and may not change versioning, lifecycle rules, object lock or the bucket policy. With those rights withheld, whoever takes the server can hide the newest objects but cannot destroy older versions or shorten how long they are kept.
  - **The rights are checked before relying on them** (`deploy.md` §1.1): with the server's key, deleting a specific object version and changing the lifecycle configuration must both fail. If the provider cannot express this, use compliance-mode object lock instead, or record the gap as a risk.
  - The restic password has an offline copy kept by the Owner: without it the backups cannot be read.
  - Pruning is a manual step with a separate key (`restore-backup.md`).
- **Restore** is rehearsed before v1.0.0 and every quarter after it (plan §8.1), and recorded in `restore-backup.md`.

## Consequences

- Easier: every deploy has a dump taken just before it. Nightly copies leave the server encrypted, and once the key's rights are checked as above, nothing on the server can destroy their history.
- Harder: off-site storage grows until the Owner prunes. A deploy's pre-migrate dump goes off-site only with the next nightly run, because doco-cd does not start job-only services on a deploy.
- Must do: the Owner creates the bucket, the key and the restic password before the VPS's first deploy, and rehearses a restore (M3 Definition of Done). Backup failures are visible only in container logs until monitoring exists; check them in the deploy runbook's daily checks.
- Not backed up: the `openwebui-data` volume. Open WebUI keeps its users, chats and settings in its PostgreSQL database (`DATABASE_URL`), which is dumped; the volume holds files users attach in chats, and caches. Attached files would be lost with the server's disk; whether that is acceptable is the Owner's call (HANDOFF §3). If it is not, or once knowledge collections are used, add the volume (and, from M4, the raw-document volume, plan §8.1) to `/backups`.
- How we would know this was wrong: restic cannot work with the chosen provider's key and bucket settings, the server's key can delete a version, or a restore rehearsal fails.

## Evidence

Run in the cloud session (deploy repository PR #3):

- The full stack ran with `offsite` writing to a local restic repository. `backup` dumped both databases before `migrate`, and `offsite` created the repository and saved a snapshot.
- Restarting `backup`, as the doco-cd job does, made new dumps and removed only files older than 14 days.
- `restic restore latest`, then `pg_restore` of the newest `estimator` dump into a new database, gave back `llm_calls` and `alembic_version` at `0001`.

Sources read 2026-12-12:

- doco-cd 0.99.1 `Advanced/Job-Scheduling.md` and `internal/docker/compose.go`.
- restic's `docker.yml` release workflow and `docker/Dockerfile.release` at `v0.18.1`.
- restic's exit codes: 10 means the repository does not exist (restic 0.17 and later).
