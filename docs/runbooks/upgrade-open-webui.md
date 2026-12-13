# Runbook: upgrade Open WebUI

The Owner runs this (ADR-0016); an agent prepares the PR. Design: plan §8.2. Renovate opens the PR in the deploy repository, labelled `open-webui`. It never merges itself (D-051).

- **Last rehearsed:** never.
- **Security releases are merged within 7 days** (plan §8.2). Watch Open WebUI's GitHub security advisories.

## 1. Read before merging

1. Read the release notes of every version between the pinned one and the new one. Look for:
   - renamed or removed environment variables, especially those in the deploy repository's `compose.yaml` and the sign-in ones;
   - database migrations, especially any that cannot be undone;
   - changes to OAuth or Microsoft sign-in, and to the OpenAI-compatible connection;
   - the "Tether" feature (`docs/open-webui.md`).
2. Check every variable in `compose.yaml` against the new version's source (`backend/open_webui/config.py` and `env.py`), as `docs/open-webui.md` does for 0.14.0. An unknown variable is ignored without a warning, so a renamed one silently turns a protection off.
3. In the app repository, an agent re-records the contract fixtures against the new version (`tests/contract/README.md`) and updates `docs/open-webui.md` and the local `compose.yaml`, in their own PR. That PR must be green before the deploy PR is merged.

## 2. Upgrade

1. Merge the deploy PR. `backup` dumps both databases before anything restarts, so there is a copy of the `openwebui` database from just before the upgrade.
2. Run the smoke test (`deploy.md` §2). Also check that:
   - the sign-in page offers only Microsoft;
   - `/api/config` (in the browser) still shows `enable_signup: false` and `enable_login_form: false`;
   - Admin → Settings → Connections shows only the estimator-api connection.

## 3. If it goes wrong

- Revert the deploy PR (`rollback.md` §1).
- **If the new version migrated its database and the old one won't start on it,** restore the `openwebui` dump from just before the upgrade (`restore-backup.md` §2, database `openwebui` only). Chats saved since then are lost.
