# ADR-0037 — Correcting private invoice reviews

- Status: Accepted
- Date: 2026-12-22T02:01Z
- Decided by: Owner (scope), Main (implementation)
- PR: pending

## Context

The owner chose invoice reclassification, reprocessing and import repairs
for 0.8.1. ADR-0034 preserves source evidence. Import verification and
eligibility for reuse are separate decisions.

## Options considered

Reimporting a duplicate would break document uniqueness. Replacing the
only review would lose corrections. Keeping prior reviews as private
events lets the active row retain its document and chain constraints.

## Decision

Keep original PDFs and exported revisions immutable. Allow admins to run
the existing bounded parser on stored PDFs or start from reviewed fields.
On confirmation, lock the unapproved pair and check its version. Archive
the previous review and units in an append-only event. Update the active
review, increment the version and require fresh pair approval. Derive hour
indices only from explicit labour classifications. Recheck the edition
before applying suggestions. Use existing JSON storage, with no migration.

## Consequences

Each correction costs one private history event. Prior editions remain
outside search and model context. Fresh extraction clears classifications
because indices can move. Failed writes roll back the archive too. Avoid
mixed-version writers and back up the private database before rollback.
