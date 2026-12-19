# Engine quality review: `estimator.engine` at `f9beb5e`

- **Date:** 2026-12-18
- **Companion to:** [`2026-12-18-code-review.md`](2026-12-18-code-review.md). It doesn't repeat CR-L6, CR-L7 or CR-L18.
- **Stance:** read-only. Nothing in the repository was changed.

## What was run

- **Toolchain:** uv 0.13.14 and Python 3.15.2, installed into a throwaway environment outside the repository, then `uv sync --locked`.
- **Existing engine tests:** 20 passed. Coverage of `estimator.engine` is 98.6 %. The one uncovered line, `preview.py:97`, is the overflow guard: the engine's own tests never exercise it.
- **Our own tests:** throwaway Hypothesis tests, kept outside the repository. They compare real engine output against an exact `Fraction` reference model of the "manual-1" contract in `docs/data-model.md`. The mix covers all six line kinds, markup, labour, fractional quantities, mixed taxable flags and tax from 0 to 100 %.
- **Results:** 3,000 small-value and 20,000 large-value examples agree with the contract. Order independence, add-then-remove and re-pricing idempotence hold on 1,000 examples each.

## Verdict

**The arithmetic is correct to its own contract. The contract, the API and the tests are the problem.**
- The engine faithfully computes a rounding policy that over-charges on large quantities.
- It has no provenance and no "needs manual price" path.
- Its property tests are vacuous: they test identities, not the engine.
- Several numbers the user acts on are computed outside it.

The engine is about 107 statements, which makes the 98 % coverage figure flattering, not reassuring.

---

## High

### EN-H1: Double rounding on cost-plus lines (a business-level pricing error)

**Where:** `engine/preview.py:120-124`, documented in `docs/data-model.md:100-101`.

**Problem:** the unit price is rounded to cents, *then* multiplied by quantity. The rounding error grows linearly with quantity.

**Verified:**

| Input | Engine | Exact | Error |
|---|---|---|---|
| cost 1.00, markup 12.5 %, qty 1000 (feet of hose or wire) | **1130.00** | 1125.00 | +0.4 % |
| cost 0.01, markup 49.9999 %, qty 99,999,999.9999 (worst case found) | 1,000,000.00 | 1,499,999.00 | −33 % |

**Fix:** this is **[Owner]** business policy, so get the Owner's decision before changing it. Either:
- round once, on `cost × (1+m) × qty`, or
- keep sub-cent precision for computed units (NUMERIC(12,4)) and round only the amount.

Record the choice in an ADR and bump `ENGINE_VERSION`.

### EN-H2: Provenance, MIN_SAMPLES and price statistics don't exist (plan §7.4–7.5, ADR-0005)

**What exists:** the only provenance is a `basis` enum.
- **Mislabelled prices.** Catalogue prices copied in by `suggest.resolve` (`suggest.py:219-225`) and by `assistant.py:163-170` are labelled `basis="owner"`. The record claims the owner set a price that came from an import.
- **No sources on hours.** `HoursRange` carries no source IDs.
- **Provenance built outside the engine.** The provenance strings are put together in I/O code (`build.py:111-136`).

**What's missing:**
- `get_price_stats`: no median, p25, p75, n or outlier rule.
- `MIN_SAMPLES` and "needs manual price". The hours minimum is a hard-coded `len(jobs) < 2` that returns `None` silently.

`historical_hours` says "No trimming", which contradicts §7.4's "outliers removed (rule documented)". And `engine/__init__.py` says "Every value carries provenance", which is false.

**Fix:**
- Add a `Provenance` type on every `PricedLine` and `HoursRange`: source kind (`owner`, `catalogue(id, imported_at)`, `history(pair_ids, n, rule)`, `cost_plus`).
- Add a configurable `MIN_SAMPLES` that produces a `needs_manual_*` issue.
- Correct the docstring today.

### EN-H3: The property tests are vacuous

**Where:** `tests/unit/engine/test_preview.py:116-128`.

**Problems:**
- **Add-then-remove** builds `draft(*added.lines[:-1])`, which is the same lines again. `preview(added)` is never called.
- **Idempotence** re-prices cent prices at quantity 1, which is the identity function.
- **Order independence** compares totals of integer cents only, which is trivially commutative. Per-line results are never compared by `line_id`.
- **The generator is too narrow.** It only produces `part` lines with quantity 1, taxable, at 5 % tax. Markup, labour, fractional quantity, non-taxable lines and customer-supplied lines are never generated.

**Fix:**
- Commit a reference-model test: an exact `Fraction` implementation of the documented contract, compared against the engine.
- Make the strategies generate all line kinds, markup, fractional quantities, mixed taxability and tax from 0 to 100 %.
- Compare per-line results by `line_id`.

### EN-H4: The hours confirmation gate is bypassed

**Where:** `workspace/static/revisions.js:113-117`.

**Problem:** choosing a historical-median suggestion adds a labour line with `hours_confirmed: true`. The engine's "confirm hours" gate exists so that a human confirms the hours. Here one dropdown choice turns a statistic into a priced quantity.

**Fix:** add the line with `hours_confirmed: false` and make the owner confirm it explicitly. Or record "confirmed from suggestion" as a separate provenance, so the record shows how the hours were confirmed.

---

## Medium

| ID | Where | Problem | Scenario | Fix |
|---|---|---|---|---|
| EN-M1 | `preview.py:133-137, 162-163` | Overflow raises a bare `ValueError` partway through. One bad line loses the whole preview, including the other lines' issues | A line at 9,999,999,999.99 × 2 next to an unpriced line: `/progress` returns 400 and the UI shows nothing. Callers catch `ValueError`, which also swallows pydantic errors | Make overflow a line issue (`amount_out_of_range`) with `totals=None`, or raise a typed `EngineRangeError(line_id)` |
| EN-M2 | `preview.py:76-97` | `unit_price` and `unit_cost` together are accepted and the cost is discarded. The catalogue always supplies both, so the markup path never runs for catalogue items | The owner edits the cost and expects the price to change. Nothing happens | Reject the combination, or return `ignored_fields` |
| EN-M3 | `history.py:123` | `variance = invoice.total − estimate.total` is computed in I/O code under the ambient context. No version, no provenance, and the sign convention is defined only here | It drives ranking and history display | Move it into the engine (`compare_outcome()`) |
| EN-M4 | `history.py:41-45` | `check_sum` checks the lines against the subtotal only. **The total is never validated**: `Reviewed` has no tax field | An invoice with total ≠ subtotal + tax is accepted, and the variance is computed on an unchecked total | Add tax to `Reviewed`, and have the engine validate `subtotal + tax == total` |
| EN-M5 | `history.py:219-232` | `increases()` sums quantities, grouped by a whitespace-normalised description, not the `description_key` used everywhere else. The result is shown to the user | The same work groups differently on different screens | Move it into the engine and use one key function |
| EN-M6 | `build.py:111-136` | The sample definition (which invoice rows count as hours) and the provenance live in I/O code. Jobs with `estimate_id=None` are never de-duplicated | The same job can be counted twice in the hours median | Pass typed observations with source IDs into the engine |
| EN-M7 | `engine/__init__`, data model | `ENGINE_VERSION` is a default field value that can be overridden. `Preview.model_validate({"engine_version": "evil-9", …})` is accepted. There is no DB column, no replay and no check on load | Old snapshots get re-rendered under new rules without anyone noticing | Make it `Literal[ENGINE_VERSION]` on output, add a stored column and a version registry for replay |

## Low

| ID | Where | Problem | Fix |
|---|---|---|---|
| EN-L1 | `preview.py:133-134`, `comparison.py:26` | `quantize(CENT)` relies on the *ambient* rounding mode. The precision is 38 in one module and 32 in the other, with no explanation | Pass `rounding=ROUND_HALF_UP` explicitly, and use one `ENGINE_CONTEXT` |
| EN-L2 | `preview.py:53-59` | A `Decimal("-0")` passes `ge=0` and gives `"-0.00"` amounts and tax | Normalise negative zero |
| EN-L3 | `preview.py:162-163` | A non-zero line can round to an amount of 0.00 with no issue (quantity 0.004 × 1.00) | Add a `rounds_to_zero` issue |
| EN-L4 | `preview.py:135` | The range bound applies to the unit price. A small-amount line is rejected if its computed unit is ≥ 1e10. Markup can go up to 9,999.9999 % | Lower the markup ceiling, or document it |
| EN-L5 | `comparison.py:15-39` | `historical_hours` has no input validation: negatives are accepted (`[-5,-3]` gives −4) and NaN crashes. `observations` is a mutable list inside a "frozen" result. A median with five decimal places returns `None` and drops everything | Typed `Quantity` inputs, a tuple, and a `needs_manual_hours` result with a reason |
| EN-L6 | `preview.py:112-130` | `PricedLine` has no quantity, kind or taxable flag, and `Totals` omits `tax_percent`. Every renderer zips results with the inputs by position (`pdf.py:86`, `routes.py:305`, `history.py:115`) | Echo the inputs and an input digest in `Preview` |
| EN-L7 | (undocumented policy) | Tax is not additive across splits. At 2.6316 %, lines of 0.04, 0.05 and 0.10 give 0.00 + 0.00 tax separately and 0.01 combined. This is expected with round-once, but undocumented and untested | Document it in `data-model.md` and add a test |
| EN-L8 | `assistant.py:190-205` | Re-implements the engine's readiness rules, and has already drifted (it also flags `not line.quantity`) | Use the engine's `issues` |
| EN-L9 | `app.js:352` | Shows the raw input `money(d.hourly_rate)`: `$95.5` while the engine and PDF show `$95.50` | Render the engine's `unit_price` |
| EN-N1 | `engine/preview.py` | Types, validation, money policy and the algorithm all live in a module named `preview`. `comparison` imports `CENT` from it, and `Record` is a meaningless name | Split into `money.py`, `types.py` and `pricing.py` |

## Checked and sound

- **Arithmetic:** per-line amounts, subtotal, tax and total match the documented contract. `total == subtotal + tax` holds, the exponent is always −2, and results don't depend on line order.
- **Context isolation:** a fresh `localcontext` is used, so an altered ambient context (precision 3, ROUND_DOWN, an Inexact trap) doesn't leak in.
- **Input models:** frozen models with `extra=forbid`. Floats and JSON numbers are rejected, and so are NaN and Infinity.
- **Purity:** no clock, I/O or randomness.
- **Other paths:**
  - `pdf.py` formats engine values without recomputing them.
  - The partial subtotal re-runs the engine.
  - Revision totals are read from the frozen snapshot.

## Suggested order

1. **The Owner decides the rounding policy (EN-H1).** That's also the moment to decide on discounts and credits (CR-L18).
2. **Quick fixes:** EN-H4 (one line of JS) and the `__init__` docstring.
3. **Commit the reference-model tests (EN-H3) before any engine change,** so EN-H1 shows up as a deliberate, versioned diff.
4. **Provenance types and MIN_SAMPLES (EN-H2).**
5. **Move variance, totals validation, increases and hours sampling into the engine** (EN-M3 to EN-M6).
6. **Typed errors and version enforcement** (EN-M1, EN-M7).
