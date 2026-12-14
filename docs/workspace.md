# Estimate workspace

## Local setup

Follow the [quickstart](../README.md#quickstart). Before starting Compose,
set `ESTIMATOR_WORKSPACE_PASSWORD` in the ignored local environment file
to enable the workspace. Use `ESTIMATOR_ADMIN_PASSWORD` for administrative
access. Generate separate random values of at least 16 characters each.
Omit unused variables. Never reuse service credentials.

Open <http://127.0.0.1:8000/workspace/>. Enter the administrator password to
configure the PDF header, hourly rate, tax percentage and technical guidance.
The owner password allows estimating. Access uses a password per role.
Sessions last up to eight hours in one API process and end on restart.
Keep development local with synthetic data. A private pilot needs HTTPS,
the external access gateway, a single worker and tested database recovery.

## Estimate a job

1. In administration, preview a UTF-8 inventory CSV and confirm import.
   Required headers are QuickBooks Item ID, Item Name, Sales Price and Taxable.
   Imports update matching IDs and retain omitted records. An import leaves
   saved quotes unchanged.
2. Start an estimate, enter the vehicle and job scope, then search inventory
   or add lines manually. Research is optional. Review source links, fitment,
   open questions and alternatives before selecting suggestions.
3. Verify quantities, prices, taxability and hours. Enter cost and markup when
   needed. Resolve missing decisions before export. The pricing engine computes
   the totals. Download the PDF and send it separately.
4. Reopen a draft to revise it. Each export preserves the PDF and the estimate
   as they stood then. Download earlier revisions from the history.

## Data boundaries

Research sends vehicle text, the job brief and configured guidance to the
model provider with public web search available. Use technical details only.
Omit names, contact details, vehicle identifiers and confidential information.
Basic filters cannot detect every identifier. The app does not attach customer
fields or the catalogue. Model suggestions cannot supply numeric pricing inputs.
Check evidence yourself. Search results may be missing or incomplete.

Private drafts, inventory, settings and exports live in the application database.
Keep them and all backups outside Git. Historical PDF imports, actuals and
customer sharing links are unavailable in this preview.
