# ADR-0038: Markup and card fee as shop settings

- Status: Accepted
- Date: 2026-12-22
- Decided by: Owner (settings they fill in, D-082), agent-proposed (options and storage)
- PR: pending

## Context

Special-order parts are priced at supplier cost plus markup. A card fee applies
whenever a customer pays by card. The Owner wants to enter both percentages in
the app rather than share them. What the fee applies to, and whether it is
taxed, depends on the shop and its accountant.

## Options considered

1. Type both by hand on each estimate. No change, but slow and easy to forget.
2. Add the fee as an ordinary line with a fixed price. Simple, but wrong as soon
   as another line changes.
3. Settings, with the fee worked out by the engine. Needs an engine version and
   a storage change.

## Decision

Option 3. The markup is a starting value on parts outside the inventory. The
Owner can change it on each line. The fee is chosen per estimate and copied into
it. The engine works out sales tax, then the fee, then tax again if the fee is
taxed. Defaults are the total with sales tax, and a taxed fee, matching how a
fee line behaves today. `ENGINE_VERSION` becomes `manual-2`.

Migration 0009 adds a nullable column. Earlier versions reject unknown keys in
the existing settings, so storing them there would stop a rollback.

## Consequences

- Easier: consistent prices, and one tick for the most commonly forgotten fee.
- Harder: a draft that uses the fee cannot be opened by an earlier version.
- The app does not know how a customer will pay. Someone must tick the box.
- We would know this was wrong if the fee often had to be corrected by hand, for
  example because only part of a bill is paid by card.
