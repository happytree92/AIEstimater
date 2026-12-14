# ADR-0034 — Confirm historical work before using it

- Status: Proposed
- Date: 2026-12-14
- Decided by: Owner (scope), implementation proposed
- PR: pending

## Context

The estimator needs original quotes, final invoices and records of work
added after quoting. A paid invoice may have a zero balance. Wording
differences can look like extra work. A draft may change after export.

## Decision

Use the final invoice total before payments. Pair one invoice with one
original estimate PDF or one immutable export revision. Run the existing
pinned pypdf reader locally as a runtime dependency. A Linux subprocess
limits parser memory and time. Never invoke OCR, a model or an external
document service for extraction. Require an administrator to confirm a pair.
Check the subtotal against the sum of the line amounts for each document.
Keep corrections alongside the original bytes and require an explanation.

Keep evidence and drafts in separate tables in the private database for the
pilot. Tag each comparison with its source and never mutate a snapshot.
Dedicated database isolation remains a future deployment decision. Rank
matches by local word overlap across labels and line descriptions. Treat
an unmatched invoice description as a question. The estimator must choose
a line type and supply new quantities and prices before charging.

## Consequences

The evidence table and its backups contain private records. Do not use
production backups for development. Keep real inputs out of Git and logs.
Limit the pilot to text PDFs, one final invoice per pair and supported
positive quantities and nonnegative amounts. Split payments, multiple
invoices for a job, credits and scanned forms need separate handling.
A confirmed record is append-only through the API. An operator should
verify both documents before accepting them. Local search is intended for
small histories. It cannot establish compatibility or distinguish a change
of scope from an omission.
