# ADR-0033 — Private estimating workspace

- Status: Proposed
- Date: 2026-12-14
- Decided by: Owner (scope), implementation proposed
- PR: pending
- Changes the exclusive use of Open WebUI in ADR-0007. Retains existing chat.

## Context

The owner needs editable itemized drafts, an inventory import, customer
PDFs and a history that survives pricing changes. Shop data stays outside
Git. The owner and administrator work behind the existing private gateway.

## Options considered

1. Store only chat messages. This loses the authoritative set of line edits.
2. Use mutable drafts and append frozen exports. This takes extra space and
   preserves exactly what the customer received.

## Decision

Choose option 2. Use PostgreSQL JSONB for validated snapshot documents,
a monotonically increasing generation for conflict detection, and one
stored PDF per exported revision. Keep calculations in ADR-0005's engine.
No destructive production migration. Roll back using the previous image
while keeping revision 0002 and its data.

Serve a small same-origin workspace using native browser modules, separate
from the Open WebUI chat and its internal key. No added frontend build
service. Revisit a component framework when editing complexity warrants it.
Owner access is opt-in. A distinct admin password enables settings and import.
Require HTTPS through the private gateway in production. Sessions are local
to one process and lost at restart. Keep one application worker.

For PDF output use ReportLab 5.1.3 (BSD). Its maintained Python package
includes fonts and table pagination without a browser image. The dev-only
types-reportlab stubs support strict checking. Use pypdf 7.3.1 (BSD-3-Clause)
in tests to verify extracted text independently of the writer. The lock
records the exact wheels and versions.

## Consequences

Back up the private database including PDFs. Test recovery before a live
pilot. The catalogue is separate from history. An import never reprices a
saved draft. The retained documents contain personal data. Never include
them, derived text or settings in fixtures, pull requests or support logs.
