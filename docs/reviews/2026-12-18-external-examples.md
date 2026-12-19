# External examples to benchmark against

- **Date:** 2026-12-18
- **Purpose:** the Owner picks a few of these, and the code structure is then reviewed against them.

## How this was gathered

- **Sources:** web research. GitHub pages were read directly.
- **Blocked hosts:** arxiv.org, aclanthology.org, support.tekmetric.com, help.cccis.com, docs.gobl.org and engineering.ramp.com were blocked from this session's network, so those entries rest on search snippets and are marked as such.
- **Numbers quoted:** figures are the authors' own claims and were not reproduced.
- **Licences:** several projects are GPL or AGPL. **Compare ideas only and copy no code.**

## Part A: Systems built like ours

### A1. print-quote-agent (the closest architectural twin)
- **Link:** https://github.com/cmzaia/print-quote-agent. MIT licence, Python with uv, Hypothesis and Docker.
- **What it is:** a conversational print-shop quoting agent. It states the rule: *"the LLM extracts and orchestrates; it never does arithmetic."*
- **Structure:**
  - The `cost_engine/` package (rates in YAML, models, engine) is separate from the `agent/` package (graph, tools, guardrail, render).
  - Money is integer cents.
  - The line-item block is always rendered by code.
- **Grounding check:** `check_grounding` pulls every number out of the final answer and requires each to appear in the tool results. If any number is ungrounded, the prose is replaced by a deterministic template. If that also fails, it refuses to quote.
- **Evals:** 60 golden cases, with an eval command that fails CI below thresholds.
- **Benchmark for:** the engine/agent split, the numbers guard (CR-H1) and the eval gate.
- **Caveats:**
  - A portfolio-scale project with 0 stars.
  - Its eval scores come from a fake provider; the README says the real-model run wasn't done.
  - Uses LangGraph, which ADR-0009 rules out. Compare its structure only.

### A2. GOBL by Invopop (a money and invoice calculation library)
- **Link:** https://github.com/invopop/gobl. Apache-2.0, Go, about 325 stars, in production use.
- **Money type:** `num.Amount` is an exact fixed-point number. Rounding modes are named (`precise` vs `currency`, half away from zero).
- **Totals:**
  - `Invoice.Calculate()` always rebuilds totals from the inputs; totals are never stored as input.
  - Rounding residue is recorded explicitly instead of being hidden.
  - `Invert()` recalculates and fails if the result doesn't match, a self-consistency check.
- **Envelope:** a signed "envelope" with a digest makes a document tamper-evident.
- **Benchmark for:** the money and rounding policy (EN-H1, EN-L1), derived totals, and frozen quote revisions and PDF exports.
- **Caveat:** Go, invoicing only. Some semantics come only from doc comments.

### A3. ERPNext pricing rules and the totals pipeline
- **Links:**
  - https://github.com/frappe/erpnext/blob/develop/erpnext/controllers/taxes_and_totals.py
  - https://github.com/frappe/erpnext/blob/develop/erpnext/accounts/doctype/pricing_rule/utils.py
  - GPL-3.0.
- **Totals:** a fixed, named calculation pipeline: item values, then net total, then taxes, then inclusive-tax adjustment, then rounding.
- **Tax:** typed tax charge kinds, and a flag for per-row vs whole-document rounding.
- **Pricing rules:** ranked by priority. A tie is a hard error (`MultiplePricingRuleConflict`), never a silent pick.
- **Other patterns:**
  - "Alternative" items are excluded from totals: a pattern for good/better/best options.
  - A manual rate edit back-solves the discount instead of being overwritten.
- **Benchmark for:** the engine's stage ordering, the tax model and rule-conflict handling.
- **Caveat:** it uses floats, which is exactly what we must not copy. It is also tightly coupled to the Frappe framework.

### A4. ARK Core (open-source auto repair shop system)
- **Links:**
  - https://github.com/EdwardSoaresJr/ark-core
  - Docs: `docs/ARK-FINANCIAL-AUTHORITY-V2.md`
  - AGPL-3.0, PHP, release candidate 1.0.0-rc.1.
- **Financial authorities:** three. The estimate is the living contract, the ledger is append-only, and the invoice is an immutable snapshot. *"Nothing else is financial authority."*
- **Approval:** the only gate that changes the contract. Corrections are made by credit memo or a revised invoice, never by regenerating.
- **Money and calculation:** integer cents, line-level HALF_UP rounding. Named calculators (`EstimateTotalsCalculator`, `EstimateSnapshotBuilder`, `BalanceDueCalculator` as the "sole balance path").
- **Labour data:** a "Labor Matrix" with no bundled licensed labour data.
- **Benchmark for:** the same domain. Single-authority rules map onto our frozen revisions, the approval of pairs, and the numbers computed outside the engine (EN-M3 to EN-M6).
- **Caveat:** very low adoption. Only the docs were reviewed, not the calculator source.

### A5. OpenConstructionERP (same stack, opposite AI policy)
- **Link:** https://github.com/datadrivenconstruction/OpenConstructionERP. AGPL-3.0, FastAPI with Pydantic v2 and Postgres, about 1.7k stars.
- **Structure:**
  - Hierarchical bill of quantities.
  - Modules for `cost_match`, `assemblies`, `estimate_checks` and `estimate_archive`.
- **AI policy:** the model *drafts rates*, which are then replaced with prices from the cost database.
- **Benchmark for:** FastAPI module boundaries, and as a **counter-example**: the model produces numbers, and the module sprawl runs to 100+ modules.
- **Caveat:** no documented rounding or versioning.

### A6. Invoice Ninja totals (a rounding cautionary tale)
- **Link:** https://github.com/invoiceninja/invoiceninja, `app/Helpers/Invoice/InvoiceSum.php`.
- **Design:** per-line maths and document-level maths are kept separate. The project's forum shows the classic one-cent mismatch between per-line and per-document tax rounding.
- **Benchmark for:** EN-L7 (tax isn't additive across splits). Only lightly verified.

## Part B: Domain standards (a spec checklist rather than code)

### B1. Tekmetric parts and labour markup (snippets only)
- **Parts markup matrix:** simple (the whole cost × the multiplier of its band) vs compound (each slice of cost × its band's multiplier). The vendor's example: $25 cost gives $62.50 simple vs $77.50 compound.
- **Other features:** separate labour markup, canned jobs ("Smart Jobs") and a labour guide.
- **Use for:** a parts-markup matrix feature in the engine, with property tests at band boundaries. This needs **[Owner]** rules.

### B2. MOTOR / Mitchell1 flat-rate labour premise
- **Links:** https://www.motor.com/products-services/data-products/estimated-work-times, and https://mitchell1.com/shopconnection/estimate-guide-faqs/
- **The premise:**
  - Every operation has explicit INCLUDED / NOT INCLUDED lists.
  - Overlapping operations get deducted.
  - Additional operations are listed separately "to avoid underbilling", which is the missed-work idea.
  - Warranty and customer-pay times differ.
- **Use for:** the shape of the labour line: operation ID and source, included operations, overlap, linked additional operations, pay type.
- **Caveats:** the data is licensed and must never enter the repository. The overlap model is an **[Owner]** decision.

### B3. Odoo pricelist formulas (docs only)
- **The formula order:** base, then discount or markup, then round off, then an extra fee, then a min/max margin clamp. The ".99 ending" is done as round to 10, then −0.01.
- **Rounding:** "round per line" vs "round globally".
- **Use for:** documenting the engine's own formula order, which EN-H1 needs anyway.

### B4. CCC, Mitchell and Tractable (commercial collision estimating; marketing only)
- **Links:**
  - https://cccis.com/insurance-carriers/claims-solutions/apd/repair-management/estimating-solutions
  - https://mitchell.com/solutions/auto-physical-damage/intelligent-solutions/review
  - https://tractable.ai/products/ai-review
- **Pattern:** AI makes a *preliminary* line-level estimate. A separate **rules-based** audit (Mitchell Estimate Advisor) runs alongside an **ML review** that flags lines. Confidence decides what goes to human review, and historical data is cleaned up first.
- **Cautionary data point:** a 2019 trade report says adjusters often ignored the flags. Make missed-work prompts actionable, not noisy.

## Part C: Patterns for "the LLM never writes a number"

### C1. Typed placeholder rendering: Dual LLM "symbolic variables" (Willison) and CaMeL (Google DeepMind)
- **Links:** https://simonwillison.net/2023/Apr/25/dual-llm-pattern/ and https://arxiv.org/abs/2503.18813
- **Pattern:** the model writes `{{estimate.total}}` and code fills in the value. The guard then becomes "no raw amounts in the prose, and every placeholder resolves".
- **Benchmark for:** a structural replacement for the regex guard (CR-H1 and CR-M1). It also gives torque specs their own unit type, so they stop being stripped.
- **Caveats:** research or design-sketch maturity. It needs evals of how accurately the model uses placeholders.

### C2. Anthropic strict tool use, structured outputs and citations
- **Links:**
  - https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use
  - https://platform.claude.com/docs/en/build-with-claude/structured-outputs
  - https://platform.claude.com/docs/en/build-with-claude/citations
- **Tool schemas:** with `strict: true`, "no price field" is enforced while the model generates, not only checked afterwards.
- **Research mode:** a JSON schema with no numeric fields replaces the reject-any-digit rule (CR-H2).
- **Citations:** these give checkable sources (CR-L12).
- **Caveats:**
  - **Structured outputs and citations can't be combined in one call:** the API returns a 400. Research would need two steps.
  - Web search errors come back as HTTP 200 with the error in the body.
  - Check the API features against the pinned SDK version.

### C3. Guardrails AI validators and Microsoft Presidio recognizers (copy the shape, not the library)
- **Links:** https://guardrailsai.com/hub and https://microsoft.github.io/presidio/analyzer/adding_recognizers
- **Guardrails AI:** named, composable validators, each with its own on-fail action (strip, fix, refuse).
- **Presidio:** regex plus *context-word scoring*, and negative context for unit tokens, which keeps torque, psi and voltage values intact.
- **Benchmark for:** restructuring `numbers_guard.py` into a pipeline of tested validators.
- **Caveat:** each brings a heavy dependency. Copy the shape, not the library.

### C4. Deterministic eval scorers: Inspect (UK AISI) or promptfoo
- **Links:** https://inspect.aisi.org.uk and https://www.promptfoo.dev/docs/configuration/expected-outputs/python/
- **Pattern:** a plain-Python scorer asserts that every number in the output is an engine value or a whitelisted unit. An LLM judge is the wrong tool for this.
- **Benchmark for:** the `evals/` harness and the ADR-0014 eval gate.
- **Caveat:** Inspect fits this Python/uv repository best. promptfoo brings in Node.

### C5. Ramp (candidate-list guards) and dbt (semantic layer)
- **Links:**
  - Ramp: https://engineering.ramp.com/post/how-to-build-agents-users-can-trust (couldn't be fetched; summary at https://www.zenml.io/llmops-database/building-trustworthy-ai-agents-for-automated-expense-management)
  - dbt: https://docs.getdbt.com/blog/semantic-layer-vs-text-to-sql-2026
- **Ramp:** rejects any ID the model returns that isn't in the supplied candidate list. It never asks the model for numeric confidence, and uses fixed thresholds for when a human reviews.
- **dbt:** the model chooses named metrics and the layer computes the numbers. dbt reports large accuracy gains on a small benchmark; it is the vendor.
- **Benchmark for:** validating IDs in tool calls, and the shape of the tool registry.

### C6. Public validation that the approach works (no code)
- **Intuit TurboTax:**
  - A deterministic tax engine computes the figures and Claude explains them.
  - Intuit hasn't published how it stops the model restating figures.
- **Shopify Sidekick:** builds "ground truth sets" sampled from production and labelled by several experts, and calibrates its LLM judges against them. A recipe for evals once real conversations exist.
- **PAL** (https://arxiv.org/abs/2211.10435) is the academic basis for "the LLM writes the program, the interpreter computes".

## Recommended picks

| Rank | Pick | What it would be compared against |
|---|---|---|
| 1 | **A1 print-quote-agent** | The overall engine/agent/guard/eval structure |
| 2 | **A2 GOBL** | Money type, rounding policy, derived totals, frozen revisions |
| 3 | **C1 placeholders + C2 strict tools/citations** | The numbers guard and the research path |
| 4 | **A4 ARK Core + B2 MOTOR** | The auto-shop domain model: single financial authority, labour lines |
| 5 | **A3 ERPNext** | Calculation stage ordering, tax model, rule conflicts |
