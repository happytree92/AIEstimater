# Runbooks

Step-by-step procedures the Owner runs. Agents write them; agents never run them (ADR-0016). Each runbook has a "Last rehearsed:" date. The deploy files they refer to are in the private deploy repository (ADR-0030, ADR-0031).

| Runbook | Milestone |
|---|---|
| [`deploy.md`](deploy.md): First deploy of a server, later deploys, smoke test, daily checks | M3 |
| [`rollback.md`](rollback.md): Revert a deploy | M3 |
| [`restore-backup.md`](restore-backup.md): Restore a database from a local or off-site backup; prune off-site | M3 |
| [`rotate-secrets.md`](rotate-secrets.md): Change any secret | M3 |
| [`upgrade-open-webui.md`](upgrade-open-webui.md): Upgrade Open WebUI safely | M3 |
| [`user-access.md`](user-access.md): Add, remove and review users | M3 |
| [`../portainer.md`](../portainer.md): Install, update, back up, restore and go back with Portainer, for the shop owner. Last rehearsed: 2026-12-23, with invented data | 1 |
| `incident-first-steps.md` | not yet scheduled (listed in DEVELOPER_PLAN §5.1, not in a milestone) |
