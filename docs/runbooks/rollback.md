# Runbook: rollback

The Owner runs this (ADR-0016). Design: ADR-0011, plan §9.4.

- **Last rehearsed:** never. A rehearsed rollback is part of M3's Definition of Done.

## When

A deploy broke something: the smoke test in `deploy.md` §2 fails, a service is unhealthy, or users see errors that the previous version did not have.

## 1. Roll back the version (the normal case)

Expand/contract migrations (CLAUDE.md, plan §2.3) mean version N−1 runs on schema N. So no database step is needed.

1. In the deploy repository, revert the PR that caused it (GitHub: the merged PR → "Revert"). This opens a revert PR.
2. Check that CI is green on the revert PR, then merge it.
3. Within two minutes doco-cd applies the previous version. The `backup` service dumps both databases first, and `migrate` runs again; it changes nothing, because the newer schema is already in place.
4. Run the smoke test (`deploy.md` §2).
5. Open an issue in the app repository with what broke, and keep the revert until a fixed release exists.

## 2. If doco-cd cannot apply anything

For example, a broken secrets file, or doco-cd itself fails after an update.

1. `docker logs --tail 100 doco-cd-doco-cd-1` shows why.
2. For a broken doco-cd update: in `bootstrap/compose.doco-cd.yaml` on the server, go back to the previous digest (`git log -p bootstrap/compose.doco-cd.yaml`), and run `docker compose -f bootstrap/compose.doco-cd.yaml up -d` with the same `DEPLOY_TARGET`. Then revert the bump in the repository.
3. To run the stack by hand while doco-cd is down, from a clone with decrypted secrets, is **not** recommended: the plaintext secrets would sit on disk. Fix doco-cd instead.

## 3. If the release was marked irreversible

A MAJOR release whose notes say its migration cannot be undone (plan §9.2): reverting the version is not enough, and the order matters.

1. Stop doco-cd and the writers (`restore-backup.md` §2.1, §2.2).
2. Restore both databases from the two dumps `backup` wrote **during that deploy**, just before `migrate` ran (`restore-backup.md` §2.3 to §2.5). Find them by name: `docker logs` of that deploy's `backup` container prints them (`backup.dumped`), and their UTC stamp is within a minute of the deploy in doco-cd's log. Don't take "the newest dump older than the deploy": that can be the previous night's dump, which lacks the day's data.
3. Only then merge the revert (§1 steps 1 and 2 here).
4. Start doco-cd and run the smoke test (`restore-backup.md` §2.7, §2.8).

Reverting first would run version N−1's `migrate` against a revision it does not know; restoring and then starting doco-cd before the revert would run release N's irreversible migration again.

## Rehearsal

On the local target:

1. Merge a harmless bump: for example, an older patch release of the estimator image, then the current one.
2. Revert it as in §1.
3. Check that `llm_calls` rows written before and after are all still there.
4. Record the date above.
