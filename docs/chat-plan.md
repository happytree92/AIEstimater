# AI Estimator development plan

> **Replaced by [`GOAL.md`](../GOAL.md) on 2026-12-22 (ADR-0040).** Kept for reference. Don't plan work from this page.

Version 0.7.0 separates import and approval, supports revision branches and
records proposal versions. 0.7.1 focuses on research validation and diagnostics.
0.8.0 brings conversational research and local evidence together. 0.8.1
covers invoice reclassification, reprocessing and fixes. Browser setup is deferred.

## Chat first

1. Keep one stable job ID across revisions. Load the selected revision's
   decisions, open questions, exclusions, owner corrections and accepted lines
   locally. A correction supersedes an earlier answer. Forking an older revision
   uses its ancestors only. A copy starts a fresh conversation.
2. Require explicit owner confirmation of the accepted estimate revision and
   approved final invoice before another job can use the pair. Start existing
   pairs pending. Apply one eligibility rule to templates, hours, missing work,
   search and evaluation. Count one outcome per chain. Recheck on use. Rejection
   or withdrawal removes eligibility immediately, including cached suggestions.
   Keep private audit records separate from retrieval. Never train on chats.
3. Keep historical imports distinct from app revisions. Show the source,
   vehicle applicability, date and reason for each proposed change. Ask the
   owner about conflicts before export. Keep pricing and totals deterministic.
4. Translate provider responses into a versioned proposal format. Record
   provider, model, adapter, prompt and rule versions with the proposal.
   Model confidence cannot promote evidence. Reject invalid responses and
   stale edits. Failed calls leave the draft intact. Retrying an accepted edit
   must never apply it twice. Keep private records local.
5. After the chat rework, replay fixed synthetic cases across model versions.
   Check missed work, unsupported additions, isolation and exact totals.
   Compare against a pinned baseline before switching defaults. Keep rollback
   available. Measure owner corrections and time to export privately.

## Browser setup before wider testing

Use a single-use setup code supplied on the host. Allow one administrator
to set separate passwords, shop details and optional provider settings.
Store password hashes and protect provider keys server-side. Keep local-only
operation available. Existing installations must skip enrollment. Test
concurrent setup attempts, restart and recovery.

Keep QuickBooks as the accounting authority with CSV handoff. Preserve
stable revision IDs for later sync. Defer customer links and signatures.
