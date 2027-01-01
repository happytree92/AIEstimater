# ADR-0052: The chat gives the PDF through a private link that works for 24 hours

- Status: Accepted
- Date: 2027-01-01
- Decided by: Owner (the kind of link, D-119), Agent-proposed (how)
- PR: pending

## Context
Milestone 4: after the owner's yes the PDF is there, without a second sign-in. The chat and the workspace have separate sign-ins, and the chat can't hand one over. On a phone the second sign-in costs the most time.

## Options considered
1. A link to the workspace's page. It asks for the password.
2. One sign-in for both. It changes how everybody signs in, and is more than this needs.
3. Attach the file in the chat window. Open WebUI would keep a copy that we can't delete.
4. **A signed link that opens one PDF for 24 hours.** Chosen by the Owner.

## Decision
- **The app writes the link** under a quote that is accepted and names a customer. The AI never sees it: a quote is taken out of the chat before a request is built.
- **The PDF is made with the reply**, not when the link is opened, so a preview of the link changes nothing. If nothing changed since the last PDF, the link opens that one. Otherwise there is a new revision, as with the button in the workspace.
- **The link holds** the number of the quote, the revision, the time it ends and a signature (HMAC-SHA-256). The key for it is derived from `ESTIMATOR_API_KEY`, so there is no new secret and nothing to store. A changed or ended link shows a short page without any details.
- **It opens that one PDF and nothing else.** Nothing may keep a copy (`no-store`), no search engine may list it, and the log has no link in it.
- **`ESTIMATOR_WORKSPACE_URL`** says where the browser finds the workspace.

## Consequences
- **Whoever gets the link can open that PDF until it ends.** The Owner accepted that. The chat says so under each link.
- One link can't be taken back alone. Deleting the customer kills it at once, and a new `ESTIMATOR_API_KEY` ends all of them.
- Every look at an accepted quote gives a new link, so "show the quote" is the way to a fresh one.
- On a phone the link works only if the workspace has an address that the phone can reach.
- No migration. 0.15.0 runs on the same database, and shows those PDFs among the revisions.
- We would know that this was wrong if links turn up where they don't belong, or if owners still open the workspace for the PDF.
