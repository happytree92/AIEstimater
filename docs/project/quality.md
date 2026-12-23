# Testing, releasing and running

## Who decides

| Decision | Who |
|---|---|
| Goal, order, "done when", release, money, access, data kept or deleted | Owner. In an unattended run, the lead publishes the releases of milestones 1 to 3 ([`team.md`](team.md)). |
| How it is built, within the ADRs | Agent, recorded in an ADR or the decision register |
| Whether a change is safe to merge | An independent review and test, then the Owner. In an unattended run, the rules in [`team.md`](team.md). |

## What we test

| Kind | Covers | Runs |
|---|---|---|
| Unit | Pricing, reading files, rules | Every pull request |
| Integration, with PostgreSQL | Tools, storage, the chat with a scripted AI | Every pull request |
| Contract | What Open WebUI sends | Every pull request |
| Reply score (1.1) | Understood and misread, on 120 ordinary messages. A script plays the AI, so it tests the app, not the AI. | Every pull request |
| [**Live conversations**](live-conversations.md) | Ten chats with the real AI, small and big | The Owner's session, after every milestone |
| Accessibility | Our pages and the PDF, with axe and a keyboard | Milestone 4, then each release that changes a page |
| Speed | Large parts lists and job history | Milestone 5 |

All data is invented. Coverage finds gaps. It is not a goal.

### Live results to beat (0.10.0, 2026-12-23)

| | Result |
|---|---|
| Small jobs with a correct total | 4 of 4, in 16 messages |
| Big jobs with a total | 0 of 4 |
| Prices and hours refused | 18 of 29 |
| Numbers hidden, none found wrong | 33 in these ten, 62 in all |
| Wrong prices or made-up amounts | 0 |

## How bad is a bug?

| | Meaning | Rule |
|---|---|---|
| **S1** | A wrong price on a quote, lost records, or a leak | Fix now. Blocks a release. |
| **S2** | An ordinary quote can't be finished | Blocks a release unless the Owner accepts it in writing. For an unattended run, see [`team.md`](team.md). |
| **S3** | There is a way around it | Ships, with a planned fix |
| **S4** | Looks or wording | Ships |

## Before a release

- [ ] CI is green, and no S1 or S2 is open
- [ ] Two independent reviews of the release are written in the pull request (D-069)
- [ ] Upgrade notes say what changes and how to go back
- [ ] Going back one version was tried with invented data
- [ ] After a milestone: the live conversations are no worse
- [ ] The Owner says go

## Running it

| | Target (proposed) |
|---|---|
| Replies that fail | Fewer than 1 in 100 |
| Quotes lost | None |
| Backup | Every day, with one copy off the server |
| Most work we may lose | One day |
| Time to restore | One hour |
| Restore rehearsed | Every three months, starting in milestone 5 |
| AI spending | A limit set on the key |

For one user, the alert is a message to the Owner when the app is down or a backup fails. Milestone 5 adds it. Procedures are in [`runbooks/`](../runbooks/README.md).
