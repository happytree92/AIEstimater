# ADR-0006: Structured line items first; text search before embeddings

- Status: Proposed
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Agent-proposed; Owner confirmation pending (needed before M4)
- PR: #1

## Context

Estimates are priced from historical invoice lines (ADR-0005). Finding comparable past work needs two things: structured, typed line items to compute statistics on, and a way to match a free-text description to past lines and catalog items (the `search_similar_jobs` and `get_price_stats` tools, DEVELOPER_PLAN §7.4). The `pgvector/pgvector` image is already in the stack (ADR-0004), so vector search is available if needed.

## Options considered

1. Structured line items, matched with Postgres full-text search plus `pg_trgm`; embeddings deferred — no extra provider; data stays on the VPS; simple to test. Cons: weaker on synonyms and paraphrase.
2. Embeddings from a hosted provider, with vector similarity search — better semantic matching. Cons: another provider and key; invoice text leaves the VPS; similarity over vectors is the wrong tool for numbers.
3. Embeddings from a local model in the worker — semantic matching with data on the VPS. Cons: more CPU, memory and image size; added complexity before there is evidence it helps.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Proposed:

- Store invoices as structured line items (`invoice_lines`, linked to a catalog in `items` with aliases; DEVELOPER_PLAN §7.6). Prices and statistics come only from these structured rows, never from vector similarity.
- Match descriptions with Postgres full-text search plus `pg_trgm`.
- Defer embeddings until evals show text search is not enough. If they are added, they come from a local model run in the worker, not a hosted provider, and that change gets its own ADR.

## Consequences

- Easier: no embedding provider, no extra key, no invoice text sent out for indexing. Matching is deterministic and easy to unit test.
- Harder: catalog quality matters. Aliases on `items` and the Owner's taxonomy (DEVELOPER_PLAN §13 Q1) do much of the work that embeddings would otherwise do.
- Follow-up: the Owner confirms this before M4, when the schema is built. M5 implements matching inside the tools. M6 evals measure line-item recall and precision, which is the evidence for or against adding embeddings.
- How we would know this was wrong: M6 eval recall on line items stays below threshold because of paraphrase or synonym misses that aliases cannot fix.

## Evidence

DEVELOPER_PLAN §4, §6, §7.4, §7.6, §7.9, §13 Q1.
