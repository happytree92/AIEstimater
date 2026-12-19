# Ideas, round 2: grounded in the engine review and external examples

- **Date:** 2026-12-19
- **Builds on:** [`2026-12-18-engine-review.md`](2026-12-18-engine-review.md) (`EN-…`), [`2026-12-18-external-examples.md`](2026-12-18-external-examples.md) (A1–C6) and round 1 ([`2026-12-18-roadmap-ideas.md`](2026-12-18-roadmap-ideas.md)).

**How this round differs from round 1:** round 1 was broad. This round keeps only ideas that pass three filters:
1. **They fix something real.** Each one closes a finding from one of the reviews, or copies a pattern from a proven system.
2. **They fit the house rules.** No new service and no LLM framework; plain Python and Postgres; small PRs.
3. **They can be tested deterministically,** with no live model needed.

**Tags:**
- **Size:** S means about 1 day. M means about 1 week.
- **[Owner]:** a business rule the Owner must decide first. The idea says only what to ask, not the answer.
- **ADR:** needs a decision record.

---

## 1. Make the engine trustworthy before making it smarter

### 1.1 A reference-model test suite (S)
- **What:** an exact `Fraction`-based implementation of the documented pricing contract, kept in `tests/unit/engine/reference.py`. Hypothesis compares it with the engine across every line kind, markup, fractional quantities, mixed taxability and tax from 0 to 100 %.
- **Why:** EN-H3. The current property tests compare values with themselves. The engine reviewer already built this reference model as a throwaway test and it ran cleanly, so it is close to ready.
- **Payoff:** every later engine change shows up as a deliberate, visible diff against the reference.

### 1.2 Golden pricing fixtures (S)
- **What:** about 30 hand-written YAML cases (input draft, then the expected lines and totals), each named after the rule it pins. Examples: `cost_plus_large_qty`, `tax_half_cent_boundary`, `nontaxable_labour`.
- **Why:** this pattern comes from A1's `golden.jsonl` and GOBL's regime tests. A non-developer can read and review these files, which the Owner can't do with Hypothesis strategies.

### 1.3 One money module (S)
- **What:** split `preview.py` into three modules:
  - `money.py`: `CENT`, one `ENGINE_CONTEXT`, `quantize` with an explicit `ROUND_HALF_UP`, and normalising `-0`.
  - `types.py`
  - `pricing.py`
- **Why:**
  - EN-L1, EN-L2 and EN-N1.
  - GOBL keeps all rounding in its single number type (A2).
  - It also stops `comparison.py` borrowing constants from `preview`.

### 1.4 Named rounding policy plus an ADR (S, [Owner])
- **What:** make the rounding rule an explicit, named policy in code (for example `round_unit_then_multiply` vs `round_amount_once`), not an accident of the code order. Version it in `ENGINE_VERSION`.
- **Why:** EN-H1, where 1,000 ft at a $1.00 cost with 12.5 % markup is billed at $1,130 instead of $1,125. Odoo and Invoice Ninja show that every serious system makes this a named setting (B3, A6).
- **Ask the Owner:** "On a marked-up part, should the price be rounded per unit or on the line total?"

### 1.5 The engine checks itself (S)
- **What:** after computing a preview, the engine recomputes the totals from its own output lines and asserts they are equal. In tests, the check also runs in reverse (GOBL's `Invert()` idea).
- **Why:** this is cheap insurance against a future refactor breaking the engine. A mismatch raises a typed engine error instead of producing a wrong quote.

### 1.6 Typed errors and issues, never a bare `ValueError` (S)
- **What:**
  - Out-of-range or rounds-to-zero becomes a per-line issue, and the other lines still render.
  - A real engine fault raises an `EngineError(line_id, code)`.
- **Why:** EN-M1 and EN-L3. ERPNext's `MultiplePricingRuleConflict` shows the house style: name the failure and never guess.

### 1.7 Engine output echoes its inputs (S)
- **What:** `PricedLine` carries the quantity, kind and taxable flag. `Totals` carries `tax_percent`. `Preview` carries an input digest (SHA-256 of the canonical JSON) plus a locked `engine_version`.
- **Why:**
  - EN-L6 and EN-M7. Renderers stop zipping results with inputs by position.
  - The digest makes any frozen revision re-checkable later.

---

## 2. One source of truth for money (the ARK Core lesson)

ARK Core (A4) has a simple rule: *"Nothing else is financial authority."* We should adopt it as a written rule, and then enforce it.

### 2.1 Move the stray calculations into the engine (M)
Each of these becomes a pure engine function, with tests:

| Today | Becomes |
|---|---|
| `history.py:123`: variance | `engine.compare_outcome(estimate_totals, invoice_totals)`, with a documented sign |
| `history.py:41-45`: checks only the lines against the subtotal | `engine.validate_document(lines, subtotal, tax, total)`, which checks all three (EN-M4) |
| `history.py:219-232`: quantity increases | `engine.quantity_changes(quoted, billed, key=description_key)` |
| `build.py:111-136`: hours sampling | `engine.hours_observations(...)`, with source IDs and de-duplication (EN-M6) |
| `assistant.py:190-205`: readiness rules | Reads the engine's `issues` directly (EN-L8) |

### 2.2 An "authority" test (S)
- **What:** a unit test that scans `src/estimator/` (excluding `engine/`) for arithmetic on money-named variables: `+`, `-`, `*` or `sum(` next to `amount`, `price`, `total`, `subtotal`, `tax`, `hours` or `variance`. It fails the build unless an allowlisted comment explains the exception.
- **Why:** this stops the drift EN-M3 to EN-M6 found from coming back. It is crude, but it catches the common case.

### 2.3 Invoice snapshots are immutable, corrections are additive (M, ADR)
- **What:**
  - An approved estimate/invoice pair is never edited.
  - A correction is a new linked record: a void with a reason, or a superseding pair.
  - It also fixes CR-M8 (a wrongly paired invoice can never be re-paired) in a way auditors would accept.
- **Why:** ARK Core and GOBL both make corrections additive, never in-place.

---

## 3. Provenance: show where every number came from

### 3.1 A `Provenance` type (M)
- **What:** a small tagged union on every priced line and hours range:
  - `Owner(entered_at)`
  - `Catalogue(import_id, row, imported_at)`
  - `CostPlus(cost_source, markup)`
  - `History(pair_ids, n, rule, window)`
  - `ConfirmedSuggestion(from=History…, confirmed_by)`
- **Why:**
  - EN-H2, which includes catalogue prices currently mislabelled as `owner`.
  - EN-H4: a suggestion that was confirmed records that origin, instead of pretending a human typed it.

### 3.2 A "why this number" drawer in the workspace (S)
- **What:** click any amount to see its provenance. For example: "From catalogue import of 3 Dec, row 412", or "Median of 4 approved jobs: #0412, #0533…".
- **Why:** round 1 idea D7, now with a data model behind it. Every commercial product (B4) puts this explanation on screen because it builds the estimator's trust.

### 3.3 `MIN_SAMPLES` with an explicit "needs manual" result (S)
- **What:**
  - Under the threshold, the engine returns `needs_manual_hours` or `needs_manual_price` *with the reason and n*. Today the result is silently `None`.
  - The threshold is configuration, not hard-coded as `< 2`.
- **Why:** plan §7.4.5 and EN-L5. Tractable routes low-confidence cases to a human in the same way (B4).

---

## 4. The auto-shop domain model (a checklist from MOTOR, Tekmetric and Odoo)

These are the features a shop estimator expects. Each one is a pure engine feature with property tests. **All of them need the Owner's rules first.**

### 4.1 Parts markup matrix (M, [Owner])
- **What:** cost bands mapped to multipliers, in two modes: *simple* (the whole cost × its band's multiplier) and *compound* (each slice of cost × its own band's multiplier), as Tekmetric does it (B1).
- **Property tests:**
  - **Simple mode:** the price never falls when the cost rises, *except* where the Owner accepts it at a band edge.
  - **Compound mode:** the price is continuous across band edges.
- **Ask the Owner:** "Do you mark up by a matrix today? Simple or compound? What are the bands?"

### 4.2 Formula order, written down (S)
- **What:** document and implement one fixed order, the way Odoo does (B3) and ERPNext does with its named stages (A3):
  1. base cost
  2. markup or matrix
  3. rounding
  4. price ending (for example `.99`)
  5. min/max margin clamp
  6. line amount
  7. tax
  8. total
- **Why:** today the order is implicit in the code.

### 4.3 Labour operations shaped like a labour guide (M, [Owner])
- **What:** a labour line carries:
  - an `operation_id`
  - a source (shop-defined for now; licensed guides stay out of the repo)
  - base hours
  - `included_operations`
  - linked `additional_operations`
  - a pay type (customer or warranty)
- **Why:** this mirrors the MOTOR and Mitchell1 premise (B2). The "additional operations" list *is* the missed-work feature, so it can be structured data instead of prose.
- **Ask the Owner:** "Should overlapping jobs get an hours deduction (for example pads and rotors together)? Do warranty and customer-pay rates differ?"

### 4.4 Canned jobs from approved history (M)
- **What:** after N approved pairs share an operation, propose a canned job: a bundle of parts and labour, priced at today's catalogue prices, never at old ones.
- **Why:** this is Tekmetric's Smart Jobs (B1), built from our own confirmed history instead of hand entry.

### 4.5 Optional or alternative lines excluded from totals (S, ADR)
- **What:** a line flagged `alternative` or `recommended` is shown and priced but excluded from the total until the customer accepts it.
- **Why:** this is how ERPNext handles alternative items (A3). It is the minimum version of round 1's good/better/best (C4).

### 4.6 Discounts, core charges and credits (S, [Owner])
- **What:** negative lines as their own kinds, each with an explicit tax treatment.
- **Why:** this is still the blocker for reconciling real invoices (CR-L18).
- **Ask the Owner:** "Is a core charge taxable? Does a discount reduce the taxable amount?"

---

## 5. The numbers guard, redesigned (from C1–C4)

### 5.1 Stage 1: restructure the guard, then fix it (M)
- **What:** split `numbers_guard.py` into a pipeline of named validators, following Guardrails AI's structure (C3). Each validator has its own corpus tests and an on-fail action:
  - `CurrencySymbolValidator`
  - `MoneyContextValidator`, with context-word scoring the way Presidio does it (C3)
  - `UnitAllowlist`, which keeps torque, psi, volt and mm values
  - `SpelledNumberValidator`
- **Why:** this fixes CR-H1 and CR-M1 without the bigger redesign, and makes every rule testable on its own.

### 5.2 Stage 2: grounding instead of blanket stripping (S, after M5)
- **What:** once the engine output for the turn exists, keep any number that exactly equals an engine value, and strip the rest.
  - If more than *k* numbers had to be stripped, replace the prose with a deterministic template: A1's "template, then refuse" chain.
- **Why:** this is plan §7.4.3 as written. A1 shows it working in about 100 lines.

### 5.3 Stage 3: placeholders (M, ADR)
- **What:** the profile instructs the model to write `{{line:3.amount}}` or `{{total}}`, and code fills in the values. The guard's job shrinks to "no raw money in the prose, and every placeholder resolves".
- **Why:** this is the Dual LLM / CaMeL pattern (C1), which closes the bypass class for good.
- **Gate:** only adopt it if an eval shows the model uses placeholders reliably (5.6).

### 5.4 Strict tool schemas (S)
- **What:** set `strict: true` on every tool definition, and every tool schema has `additionalProperties: false`. A test asserts that no tool schema has a numeric money field.
- **Why:** C2. The "tools never accept a price" rule is then enforced while the model generates, not only after it.

### 5.5 Research returned through a schema, not a digit ban (S)
- **What:**
  - Research output is defined by a JSON schema with **no numeric fields**.
  - Part numbers go into a `pattern`-restricted string field.
  - Free text passes through the Stage 1 validators, not "reject any digit".
  - If citations are needed, use two calls: one to search with citations, then a strict-schema call to extract. The API rejects both features in one call.
- **Why:** this fixes CR-H2 using the C2 constraints.

### 5.6 Deterministic eval scorer (S)
- **What:** a plain-Python scorer in `evals/` asserts that every number in the final rendered output is an engine value or an allowlisted unit value. It runs on synthetic golden cases in CI. Inspect (C4) can host it later if the harness outgrows a script.
- **Why:**
  - ADR-0014's gate needs a pass/fail measure, and this is one an LLM judge can't fake.
  - The research found LLM judges unreliable on numbers (C4, C6).

---

## 6. Frozen revisions you can prove (from GOBL's envelope)

### 6.1 A digest for every export (S)
- **What:** store SHA-256 of the canonical revision JSON plus its `engine_version` when it is exported. Print a short form on the PDF footer, for example "Rev 3 · a1b2c3d4".
- **Why:** if a customer disputes a quote, the shop can prove which revision was sent and that nothing changed since.

### 6.2 Replay check (S)
- **What:** an admin command, or a test over the synthetic set, that re-runs the stored engine version on every frozen revision and confirms the totals still match.
- **Why:** this catches silent engine drift (EN-M7) before a customer does.

### 6.3 An engine version registry (M, ADR)
- **What:** keep old engine versions importable (`engine/v_manual_1.py`) so old quotes always re-render under the rules they were made with. A new version never rewrites an old quote.
- **Why:** this is the companion to 1.4. The rounding fix must not change quotes that were already sent.

---

## 7. Import quality (from the invoice-extraction research and Tractable)

### 7.1 Reconcile before review (S)
- **What:** run the 2.1 `validate_document` check, plus date and currency checks, automatically on import. Only failures, and lines with low extraction confidence, reach the human review queue, sorted by failure type.
- **Why:** the extraction papers report about 45 s of review per flagged document vs 120 s for fully manual review. Review effort goes where the errors are.

### 7.2 A data-hygiene pass over history (S)
- **What:** a report of near-duplicate jobs, pairs with extreme variance, and outlier hours per operation. The owner can exclude a pair from statistics without deleting it.
- **Why:** Tractable's main lesson is to clean the historical data first (B4). Also EN-M6, where the same job can be counted twice.

### 7.3 Make flags actionable, and measure them (S)
- **What:** every missed-work or variance flag has a one-click action (add the line, dismiss with a reason). Track the acceptance rate per flag type, and retire flag types under about 10 %.
- **Why:** B4's cautionary data point is that adjusters ignored 22 % flag rates. Noisy flags train users to ignore them.

---

## Suggested first five (about two weeks, no Owner input needed)

1. **1.1 Reference-model tests** and **1.2 golden fixtures.** Pin today's behaviour first.
2. **1.3 Money module,** **1.6 typed errors** and **1.7 echoed inputs.** Clean structure, no behaviour change.
3. **EN-H4 fix** plus **3.1 Provenance** (the `ConfirmedSuggestion` variant first).
4. **5.1 Guard restructure** with the corpus, and **5.4 strict tool schemas**.
5. **5.5 Research schema.** It unblocks the 0.8.0 research work.

**Questions for the Owner, in parallel:** the rounding policy (1.4), the markup matrix (4.1), labour overlap and pay types (4.3), and discounts and cores (4.6). Each answer unlocks one well-scoped engine PR.
