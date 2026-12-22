# ADR-0036 — Service measurements for owner review

- Status: Accepted
- Date: 2026-12-19
- Decision by Owner on scope, implementation by Main

## Context

A list of stock descriptions leaves the owner to research service quantities,
application and time. The founding plan puts research in the conversation
and arithmetic in the engine. ADR-0005 protects financial calculations.

## Decision

Allow structured technical observations in the workspace OpenAI research
turn. Each needs a matching public search URL and a supported unit. A URL
match establishes provenance only. The owner checks the actual source,
application and values before using them in a priced preview. Applying the
preview remains a separate decision. Keep the numeric prose guard, financial
inputs, approval checks and export rules. Never infer hours from prices.

## Consequences

Use local prices for unique code matches with compatible units. Keep
historical hours separate from published times. Keep components and web
research isolated as in ADR-0035. Unsupported measurements remain manual.
No database change. Existing clients default to the previous contract.
