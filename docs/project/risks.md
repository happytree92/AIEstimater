# Risks

Reviewed at the start of every milestone. Last reviewed: 2026-12-23, at the end of milestone 1.

## It is six months from now and this failed. Why?

1. It still took longer than writing the quote by hand.
2. We kept fixing rules one sentence at a time and never tested with a real AI.
3. A wrong price or part went to a customer, and trust was gone.
4. We added clever features before ordinary jobs worked.

## Register

| ID | Risk | Likely | Impact | Owner | What we do | Early warning |
|---|---|---|---|---|---|---|
| R1 | The app stays slower than doing it by hand | Medium | High | Owner | Time every live run. Milestone 2 before new features. | More than three messages for a small job |
| R2 | A wrong number reaches a customer | Medium | High | Agent | Code prices everything. Suggestions are marked and accepted. Live tests count wrong numbers. | One misread message |
| R3 | A part from the wrong vehicle is suggested | High | High | Agent | Vehicle fields, and a different year is said out loud (2.3) | "Same vehicle" on a different year |
| R4 | Rules grow into word lists again | Medium | Medium | Agent | Two rounds of fixes, then stop. The score counts refusals too. | A third round on one rule |
| R5 | Loading real invoices takes days | High | Medium | Owner | Get one real export's column names early. Load in bulk. | More than 10 % need a look |
| R6 | Records are lost | Low | High | Owner | Rehearse backup and restore on the real server | A runbook that says "never rehearsed" |
| R7 | A customer's details leak | Low | High | Owner | Invented data only until milestone 5 | A real name in a test or a log |
| R8 | An outside source changes or says no: AI model, cart page, repair data | Medium | Medium | Agent | Each has a fallback: typing it in. Pin the model and re-run the live tests before changing it. | A reader starts refusing pages |
| R9 | Two agents build the same thing, or build off the roadmap | Medium | Medium | Owner | One milestone at a time. A draft pull request claims the work. | A pull request with no milestone |
| R10 | Only one person can run the app | High | Medium | Owner | One-page Portainer guide (1.3), and recovery notes (5) | A question the guide doesn't answer |
| R11 | The account's usage limit stops the agents mid-work | High | Low | Agent | Commit and push often, wake up every hour as well as after each step, run fewer agents at once | Several agents fail in the same minute |

## Short experiments

Code from an experiment is thrown away. Only the answer is kept.

| Question | Answer | When |
|---|---|---|
| Can an AI read ordinary replies? | Yes. Two models read all 120 correctly. The app's own rules took 38. | 2026-12-22 |
| Does a real AI pick sensible parts for big jobs? | Yes, but prices were missing, so none reached a total. | 2026-12-23 |
| Can a pasted cart page be read exactly? | Yes. The Owner's own sample was read to the cent, as a page and as copied text. | 2026-12-29 |
| What does a QuickBooks Online export hold about the vehicle? | Almost nothing, in the scrubbed files seen so far. Part names often tell the model. | Before milestone 5. Useful for 2.3. |
