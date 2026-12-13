# Runbook: rotate secrets

The Owner runs this (ADR-0016). Design: plan §8.3, ADR-0030. Every secret lives in one of the deploy repository's `secrets/*.enc.env` files. To change one: decrypt, edit, re-encrypt, open a PR, merge. doco-cd redeploys what changed.

- **Last rehearsed:** never.

Edit an encrypted file in place, on a machine with the age key:

```bash
SOPS_AGE_KEY_FILE=bootstrap/age-key.txt sops secrets/<name>.enc.env
```

## When

- At once: a secret may have leaked (shown on screen, pasted somewhere, a laptop lost), or someone with access leaves.
- On expiry: the Entra client secret and the GitHub token have expiry dates; rotate them a week before.
- Yearly: everything else.

## Per secret

| Secret | File(s) | Steps |
|---|---|---|
| `ANTHROPIC_API_KEY` | `estimator.enc.env` | Create a new key (with its spend limit) → edit → merge → smoke test → delete the old key at Anthropic. |
| `ESTIMATOR_API_KEY` | `estimator.enc.env` **and** `OPENAI_API_KEYS` in `openwebui.enc.env` | Same value in both, in one PR. Both services restart. |
| `WEBUI_SECRET_KEY` | `openwebui.enc.env` | Everyone is signed out. |
| Entra client secret | `MICROSOFT_CLIENT_SECRET` in `openwebui.enc.env` | Create a new secret in the app registration → edit → merge → sign in → delete the old secret. |
| Newt credentials | `newt.enc.env` | Regenerate them on the Pangolin site → edit → merge. |
| A database password | `postgres.enc.env` and the URL that uses it (`deploy.md` §1.3 table) | The init script ran only once, so changing the file does not change the database. First run `ALTER ROLE` (below), then edit both files in one PR and merge. |
| `POSTGRES_PASSWORD` | `postgres.enc.env` | `ALTER ROLE postgres` (below), then edit and merge. |
| Bucket key | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` in `offsite.enc.env` | New key at the provider → edit → merge → watch the next nightly `offsite` run → delete the old key. |
| `RESTIC_PASSWORD` | `offsite.enc.env` | Don't just edit it: the repository is encrypted with it. Add a key with `restic key add`, update the file, check a run, then `restic key remove` the old one. Update your offline copy. |
| The pruning key (bucket key that can delete versions; never on the server) | your own machine | New key at the provider → test a `restic snapshots` with it → delete the old one. |
| GitHub token for doco-cd | `bootstrap/git-token.txt` on the server (not in git) | New token, same scope (`deploy.md` §1.1) → replace the file → `docker restart doco-cd-doco-cd-1` → revoke the old one. |
| The age key | `bootstrap/age-key.txt` on the server, `.sops.yaml` | See "Replacing the age key" below. |

### Changing a database password

Use psql's interactive `\password`, which asks for the new value twice and sends only its SCRAM hash, so the password reaches neither the process list, the shell history nor the server's statement log:

```bash
docker compose -p estimator exec postgres psql -U postgres
```

Then, at the `postgres=#` prompt, `\password estimator_app` (or the role you rotate), paste the new value twice, and `\q`.

Merge the PR with the new value at once: until then, the service using that role cannot log in after its next restart.

### Replacing the age key

`sops updatekeys` only re-wraps each file's existing data key, and later edits reuse it. If the old age key leaked, anyone holding it and the git history can recover that data key, so each file also needs a new data key (`sops rotate`), and then every secret in it must change.

1. On the server, create the new key and **add** it to the identity file, keeping the old one for now (age reads several identities from one file):

```bash
age-keygen >> bootstrap/age-key.txt
```

   Note the new public key it prints. Restart doco-cd so it reads both identities now, not only at its next start:

```bash
docker restart doco-cd-doco-cd-1
```

2. On **your own machine**, which holds the old key (not the server: its clone has a read-only token and cannot push): put the new public key in `.sops.yaml` (replacing the old one). Then, for each file, in **one** step, generate a new data key and swap the recipients:

```bash
SOPS_AGE_KEY_FILE=<your copy of the old key> sops rotate --in-place --add-age <new public key> --rm-age <old public key> secrets/<name>.enc.env
```

   One step, because the order matters: `sops rotate` must decrypt with the old key. Running `sops updatekeys` first would leave the file readable only by the new key, which exists only on the server, and the rotation could not follow. Checked with sops 3.13.3: afterwards the file has a new data key, decrypts with the new key only, and lists only the new recipient. Confirm both for each file:

```bash
grep -c '_map_recipient=' secrets/<name>.enc.env
```

```bash
grep -c '<new public key>' secrets/<name>.enc.env
```

   Both must print `1`.
3. Open a PR, check CI, merge. doco-cd decrypts with the new key, which the server already holds.
4. If the old key leaked: rotate every secret in the table above, in further PRs. The old encrypted files stay readable in git history to whoever holds the old key.
5. Remove the old key from `bootstrap/age-key.txt` (keep only the new one's three lines), `docker restart doco-cd-doco-cd-1`, and update your offline copy.

## After each rotation

- Run the smoke test (`deploy.md` §2).
- Delete every plaintext copy (`secrets/new/`, editor backups).
