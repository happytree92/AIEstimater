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
| GitHub token for doco-cd | `bootstrap/git-token.txt` on the server (not in git) | New token, same scope (`deploy.md` §1.1) → replace the file → `docker restart doco-cd-doco-cd-1` → revoke the old one. |
| The age key | `bootstrap/age-key.txt` on the server, `.sops.yaml` | New key with `age-keygen` → put its public key in `.sops.yaml` → `sops updatekeys secrets/*.enc.env` on a machine with the old key → merge → replace the server's file → `docker restart doco-cd-doco-cd-1` → update the offline copy. If the old key leaked, rotate every secret above too: the old encrypted files are in git history. |

### Changing a database password

```bash
docker compose -p estimator exec postgres psql -U postgres -c "ALTER ROLE estimator_app PASSWORD 'NEW-VALUE'"
```

Then merge the PR with the new value at once: until then, the service using that role cannot log in after its next restart. Run the command in a shell that doesn't keep history (for example, start the line with a space where `HISTCONTROL=ignorespace` is set).

## After each rotation

- Run the smoke test (`deploy.md` §2).
- Delete every plaintext copy (`secrets/new/`, editor backups).
