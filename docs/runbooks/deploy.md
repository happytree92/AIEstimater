# Runbook: deploy

The Owner runs this; agents never do (ADR-0016). It covers the first deploy of a server (the local test machine or the VPS, D-050) and every later deploy. Design: ADR-0011, ADR-0012, ADR-0030, ADR-0031.

- **Last rehearsed:** never (first run pending).
- **A deploy is a merge to the deploy repository's `main`.** doco-cd polls it every two minutes and applies it. Order on the server: postgres → `backup` (dumps both databases) → `migrate` → estimator-api → Open WebUI.

## 1. Before the first deploy

### 1.1 Accounts and keys

1. **Image release:** the estimator image pinned in the deploy repository must be a release that contains app PRs #13 (arm64) and #14 (runtime role grants). `0.1.0` has neither.
2. **Anthropic key for production**, with a spend limit (plan §8.3).
3. **Microsoft Entra ID app registration** (single tenant):
   - Redirect URI (Web): `https://<your host>/oauth/microsoft/login/callback`.
   - Create a client secret and note its expiry date in your calendar.
   - Enterprise application → Properties → **Assignment required: Yes**. Users and groups: assign **only yourself** for now (D-051).
4. **VPS target only:** in Pangolin, create a site (it gives the Newt ID and secret) and a resource for your host that targets `http://open-webui:8080`.
5. **Local target only:** a reverse proxy on the same machine that terminates HTTPS for your host and forwards to `http://127.0.0.1:3000`. If the proxy runs on another machine, see `compose.local.yaml`.
6. **Off-site bucket** (VPS target; local when you want it), at a provider other than the server's (ADR-0031):
   - versioning on (or object lock in compliance mode), old versions expiring after 90 days;
   - **the server's key:** this bucket only; list, read, write and delete current objects; **no** deleting object versions, **no** changing versioning, lifecycle, object lock or the bucket policy;
   - **check it** with that key and any S3 client: upload a test object, overwrite it, then try to delete the first version by its version ID, and try to change the lifecycle rules. Both must be refused. If your provider can't express these rights, use compliance-mode object lock, or note the gap;
   - a second key that can delete versions, kept off the server, for pruning (`restore-backup.md` §4).
7. **GitHub token for doco-cd:** fine-grained, resource owner `happytree92`, only the `estimator-deploy` repository, Contents read-only and Metadata read-only. Note its expiry date.

### 1.2 The server

1. Docker Engine with the Compose plugin, the system clock on NTP.
2. `git`, plus `age` and `sops` (only to create the key; the secrets can be written on another machine).
3. As root, clone into a directory only root can read (use the token as the password):

```bash
git clone https://github.com/happytree92/estimator-deploy.git /opt/estimator-deploy
```

```bash
chmod 700 /opt/estimator-deploy
```

   The runbooks run their commands from the clone's root, `/opt/estimator-deploy`.
4. Create the age key in the clone's `bootstrap/` directory:

```bash
age-keygen -o bootstrap/age-key.txt
```

```bash
chmod 600 bootstrap/age-key.txt
```

5. Copy the printed public key (`age1…`). Store a copy of `age-key.txt` offline (a password manager): without it no secret can be decrypted, and the restic password (below) is inside those secrets.
6. Write the GitHub token to `bootstrap/git-token.txt`, `chmod 600`.

### 1.3 The secrets (on any machine with `sops`)

1. In `.sops.yaml`, replace `REPLACE-WITH-THE-SERVERS-AGE-PUBLIC-KEY` with the public key.
2. For each template in `secrets/*.env.example` (skip `newt` on the local target, and `offsite` until the bucket exists), write the real file under `secrets/new/` (git-ignored). Generate every password and key with `openssl rand -hex 32`. Keep these pairs equal:

| In `postgres.env` | Must equal |
|---|---|
| `ESTIMATOR_DB_PASSWORD` | the password in `migrate.env`'s `ESTIMATOR_DATABASE_URL` |
| `ESTIMATOR_APP_DB_PASSWORD` | the password in `estimator.env`'s `ESTIMATOR_DATABASE_URL` |
| `OPENWEBUI_DB_PASSWORD` | the password in `openwebui.env`'s `DATABASE_URL` |
| `BACKUP_DB_PASSWORD` | `PGPASSWORD` in `backup.env` |

   Also: `ESTIMATOR_API_KEY` in `estimator.env` equals `OPENAI_API_KEYS` in `openwebui.env`. `WEBUI_URL`, `CORS_ALLOW_ORIGIN` and the host in `MICROSOFT_REDIRECT_URI` are your public `https://` address.

3. Store `RESTIC_PASSWORD` offline as well: without it the off-site backups cannot be read.
   Initialize the restic repository once, from your own machine (the server never creates it, so a mistyped address fails instead of starting an empty repository): `restic -r <RESTIC_REPOSITORY> init`, with the same password and the server's key in `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.
4. Encrypt each file, then delete the plaintext (`secrets/README.md` in the deploy repository):

```bash
sops --encrypt --filename-override secrets/<name>.enc.env secrets/new/<name>.env > secrets/<name>.enc.env
```

5. **Local target without a bucket:** check that `profiles: [offsite]` is commented out in `.doco-cd.local.yml`. **VPS target:** `secrets/offsite.enc.env` must exist.
6. Open a PR with `.sops.yaml` and the `*.enc.env` files. CI's encryption check must pass. Merge it.

### 1.4 Check the release image

On any machine with `cosign` and `gh`, for the digest pinned in `compose.yaml` and its tag `vX.Y.Z`:

```bash
cosign verify ghcr.io/happytree92/estimator@<digest> --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity-regexp '^https://github\.com/happytree92/AIEstimater/\.github/workflows/publish\.yml@refs/(heads/main|tags/vX\.Y\.Z)$'
```

```bash
gh attestation verify oci://ghcr.io/happytree92/estimator@<digest> --repo happytree92/AIEstimater --signer-workflow happytree92/AIEstimater/.github/workflows/publish.yml
```

Both must succeed. A release made by release-please signs with `…publish.yml@refs/heads/main`; a manual re-run for a tag signs with `@refs/tags/vX.Y.Z`.

### 1.5 Start doco-cd

On the server, in the clone, after `git pull`:

```bash
DEPLOY_TARGET=local docker compose -f bootstrap/compose.doco-cd.yaml up -d
```

Use `DEPLOY_TARGET=vps` on the VPS. Then follow its log until the first deploy finishes:

```bash
docker logs -f doco-cd-doco-cd-1
```

## 2. Smoke test (every deploy)

1. `docker compose -p estimator ps -a`: postgres, estimator-api and open-webui are `healthy`. `backup` and `migrate` are `Exited (0)`.
2. `docker logs estimator-backup-1`: two `backup.dumped` lines with today's time.
3. Open `https://<your host>`: the page offers only "Continue with Microsoft". **On the first deploy, sign in at once:** the first account becomes admin.
4. Choose "Estimator", send "Hello". A streamed answer arrives. The newest row in `llm_calls` has `status` `ok`:

```bash
docker compose -p estimator exec postgres psql -U postgres -d estimator -c "select ts, profile_id, status, latency_ms from llm_calls order by id desc limit 3"
```

5. Sign out, and check that a browser without your Microsoft session gets no further than the sign-in page.
6. Record the date in "Last rehearsed" above.

## 3. Later deploys

1. Renovate (or an agent) opens a PR in the deploy repository. Read it: for an estimator bump, the app's release notes, and §1.4 for the new digest; for Open WebUI, `upgrade-open-webui.md`.
2. Merge. Within two minutes doco-cd dumps, migrates and restarts what changed.
3. Run §2.
4. **doco-cd itself:** when Renovate bumps `bootstrap/compose.doco-cd.yaml`, merge, then on the server `git pull` and rerun §1.5's `up -d`.

## 4. Daily checks (until monitoring exists)

- `docker logs --since 26h estimator-backup-1` shows two `backup.dumped` lines.
- `docker logs --since 26h estimator-offsite-1` ends with a snapshot table (when `offsite` is on).
- `docker logs --since 26h doco-cd-doco-cd-1` shows no failed deploy or job.

If something fails: `rollback.md`.
