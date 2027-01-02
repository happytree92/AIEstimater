# Data model

The schema lives in `src/estimator/db/models.py` and changes only through Alembic migrations in `src/estimator/db/migrations/versions/` (ADR-0021). This page grows with every migration (DEVELOPER_PLAN §12.1).

**Current revision:** `0014`. Private shop data is stored only in the application database. Original invoice ingestion remains separate.

```mermaid
erDiagram
    llm_calls {
        bigint id PK
        timestamptz ts "indexed; call start (UTC)"
        text purpose "chat (M1); extraction, eval later"
        text request_id "X-Request-ID of the API request"
        text profile_id
        int profile_version
        text profile_hash "SHA-256 of profile + prompt"
        text model_id "pinned model in the profile"
        text served_model "model that answered (may differ on refusal fallback)"
        text provider_request_id "Anthropic request-id"
        text user_ref "Open WebUI user id, if forwarded"
        text conversation_ref "Open WebUI chat id, if forwarded"
        bool stream
        text status "ok | refusal | error | timeout | cancelled"
        text stop_reason
        text error_type
        int input_tokens
        int output_tokens
        int cache_read_input_tokens
        int cache_creation_input_tokens
        int latency_ms
        int ttft_ms "time to first token (streams)"
        numeric est_cost "NUMERIC(12,6) USD, from M6"
        jsonb request "body sent to the provider, without encrypted reasoning"
        jsonb response "body or summary received"
        bigint estimate_id "FK to estimates added in M5"
    }
```

## `llm_calls`

One row per call to the model provider. It is the source of truth for cost, debugging and audit (DEVELOPER_PLAN §3.2 step 7, §7.8).

- **Written by:** `SqlLlmCallRecorder` after each call. A failed write is logged as `llm_call_record_failed` and doesn't fail the user's request.
- **Contains user content.** `request` and `response` hold the full prompt and answer bodies. They must never be copied into logs (§2.3).
- **Traceability:** `profile_id` + `profile_version` + `profile_hash` identify the exact configuration, and `served_model` the model that actually answered. `engine_version` is added by an expand migration when the engine exists (M5).
- **Status values** are application enums (`CallStatus` in `estimator.observability.llm_calls`). There is no database `CHECK` constraint, so new values need no migration.
- **Retention:** rows older than `ESTIMATOR_KEEP_AI_MESSAGES_DAYS` (90) are deleted at every start and once a day, and so are stored turns of the workspace's assistant, which was removed in 0.16.0 (`assistant_events`, kind `turn`). Deleting a customer deletes the rows of their chats (ADR-0051).
- **No customer names:** code takes names and contact details out before a request is built, so they aren't stored here.

## Money and rounding

- Money is never `float`. In Python it is `Decimal`, and in PostgreSQL `NUMERIC`.
- `llm_calls.est_cost` is an internal metric, not a price shown to users: `NUMERIC(12,6)` in US dollars. It is computed from token counts from M6.
- Prices, line totals, tax and estimate totals come with the M4 schema (`NUMERIC(12,2)` or integer cents, plan §7.6). For preview rounding see the manual calculation contract below.

## Migration rules

- **Expand/contract** (plan §2.3): app version N−1 must run on schema N. Add columns and tables first; remove or rename only in a later release, once no running version uses them.
- Every migration has a working `downgrade()`. CI runs `upgrade head → downgrade base → upgrade head` from M2. The integration tests already do this locally.
- `tests/integration/test_migrations.py` fails if a model changes without a matching migration.
- **Readiness** (`/readyz` → `migrations`): ready at this code's head revision, *or at a higher revision number than this code knows*. That is a newer schema, the rollback case (N−1 on N), and `migrate` leaves it alone. Any other unknown revision is damage: not ready. A known revision other than head means the schema is behind: not ready.
- Revision IDs are sequential four-digit numbers (`0001`, `0002`, …), so their order is obvious.

Commands:

```bash
uv run python -m estimator.db.migrate upgrade
```

```bash
uv run python -m estimator.db.migrate current
```

```bash
uv run alembic revision --autogenerate -m "short description"
```

Then rename the generated file and its `revision` to the next number (rollback depends on it), and review the generated operations by hand.

## Database roles (from M3)

Per plan §8.1: the `migrate` role owns the schema; the `api` and `worker` roles get DML only (`SELECT`, `INSERT`, `UPDATE`, `DELETE`); `openwebui` reaches only its own database.

How the app does its part (D-052):

- `migrate` logs in as the **owner** role (`ESTIMATOR_DATABASE_URL` in the `migrate` service). It creates and changes every table.
- `estimator-api` (and, from M4, the worker) log in as a **runtime** role (their own `ESTIMATOR_DATABASE_URL`).
- With `ESTIMATOR_DB_RUNTIME_ROLE` set on `migrate`, every `upgrade` ends by granting the runtime role `SELECT`, `INSERT`, `UPDATE` and `DELETE` on every table, `USAGE` and `SELECT` on every sequence, only `SELECT` on `alembic_version` (readiness reads it), and `USAGE` but not `CREATE` on the schema. Each upgrade first revokes everything the role held on the schema's tables and sequences, then grants that set again, in one transaction: new tables are covered, and a privilege granted by hand (`TRUNCATE`, `TRIGGER`, ...) does not survive the next deploy. The command refuses the role it runs as, a role that does not exist, a superuser, a role that is a member of the migrating role or of the owner of the database or the public schema (it would hold the owner's rights, which no `REVOKE` removes), and names PostgreSQL treats specially (`public`, `none`, `current_user`, `current_role`, `session_user`, `pg_*`).
- Creating the roles, their passwords and the two databases is the deploy repository's job (its PostgreSQL init script), not the app's. That script also revokes `CREATE` on the `public` schema from `PUBLIC`, which PostgreSQL 15 and later do by default but a database upgraded in place from 14 or earlier still grants.
- Tested on PostgreSQL in `tests/integration/test_runtime_role.py`: as the runtime role, a row is inserted, updated and deleted in `llm_calls`, while inserting into `alembic_version`, creating a table and altering one all fail; privileges granted earlier are reset; a missing role, a superuser and a member of the owner role or of the schema's owner are refused.

## Manual calculation contract (ADR-0032)

The preview has no database writes. Preserve the exact input, stable line
IDs, output and engine version together when adding revision storage.
The result records which rule supplied each price. Historical inference
and statistical provenance are out of scope for manual inputs.

For `manual-4`, use decimal strings. Percentages are percentage points.
Quantity is positive with up to four decimal places. Money is nonnegative
with two decimal places at most. Use round-half-up to cents, first on
cost times (1 + markup / 100), then on each quantity times its unit price.
Sum the rounded taxable lines and round the tax once. Total is subtotal
plus tax. Reject amounts outside NUMERIC(12,2). Missing and zero differ.
Hours typed on a line contribute to a total only once they are confirmed.

### Card fee (added in `manual-2`)

An estimate may carry a card fee: a percentage, a base (`total`, the subtotal
plus sales tax, or `subtotal`) and whether the fee itself is taxed. Work out
sales tax first, then the fee on the chosen base, rounded once to cents. The
base never includes the fee. If the fee is taxed, add it to the taxable amount
and work out sales tax again. The total is subtotal plus fee plus tax. The
subtotal stays the sum of the lines. Without a card fee, results match
`manual-1`.

### Suggested values (added in `manual-3`)

A line may carry `suggested_quantity` and `suggested_unit_price`. Each one counts
only where the real value is missing, and is priced and rounded in the same way.
A cost on the line decides the price, so a suggested price never replaces a missing
markup. A priced line and the totals say `suggested` when they rest on one. The
engine doesn't know where a value comes from. Without suggested values, results
match `manual-2`.

### Sections, "if needed" lines and a budget (added in `manual-4`)

These are inputs and results of the engine ([ADR-0050](adr/0050-sections-options-and-versions.md)).
Drafts and the workspace don't have them yet.

- A line may name its `section`, up to 160 characters. `sections` holds a name and a `subtotal` for
  each, in the order of their first counted line. It is the sum of the rounded lines, without tax
  and card fee, so the sections add up to the subtotal. Lines without a section are under "Other",
  together with a section of that name. If no counted line has a section, or there are no totals,
  there are no sections.
- A line with `if_needed` is priced like any other and keeps its issues and its `suggested` mark.
  It is in no section, subtotal, tax, card fee or total. It doesn't mark the totals as `suggested`,
  and they don't wait for its price. With only such lines, the totals are 0.00.
- `budget` changes no price. `budget_left` in the totals is the budget minus the total with tax and
  card fee. It is below zero if the total is over the budget.

`sections` and `budget_left` are left out when there are none. Without anything new, results match
`manual-3`. A stored export keeps the version and the amounts it was made with. Nothing prices
it again.

## Workspace (0002)

```mermaid
erDiagram
    estimates ||--o{ estimate_exports : freezes
    estimates {
        bigint id PK
        int generation
        int revision
        jsonb document
        timestamptz modified
    }
    estimate_exports {
        bigint estimate_id PK,FK
        int revision PK
        jsonb snapshot
        bytea pdf
        timestamptz created
    }
    shop_settings {
        int id PK
        jsonb preferences
        jsonb pricing "markup and card fee (0009)"
    }
    catalogue {
        text external_id PK
        jsonb details
        text lookup
    }
```

Decimal strings preserve exact unit rates and quantities inside JSON.
Each successful write advances the generation after locking the draft row.
Exports advance both generation and revision and freeze the document,
engine output, date, customer PDF and business header in one transaction. They also keep the
last valid day, the terms and whether part numbers showed. The logo is only in the PDF.
Changing the catalogue or settings never updates those records.

### Records from a newer version

After going back a version, the database can hold fields that the code doesn't
know. Every read of saved JSON into a model goes through `documents.saved`, which
ignores them at every level. Requests from the browser and tool calls from the
model stay strict. The browser gets only the fields this version accepts, because
it sends them back. A save writes this version's fields and drops the others from
that record. Exports freeze the draft as it was stored.

So a new field that changes a price, a quantity or the total must leave the old
field empty. The earlier version then asks, instead of showing another amount.
Three fields are the exception: in the chat, an empty `tax_percent`, `hourly_rate`
or markup on a line with a cost is filled from the shop settings (`Toolbox._filled`).
A later version can't use an empty one of these to mean something else.

`tax_percent` is null or absent in a draft that waits for its rate. The lines have
amounts and there are no totals. No total at 0 % is shown or saved.

## Reconciliations (migration 0003)

A confirmed pair includes an original estimate PDF or a composite reference
to an exported revision, the invoice PDF, SHA-256 fingerprints, a normalized
invoice number, confirmation timestamp and reviewed JSON. The JSON records
the searchable job label, correction note, both sets of lines and totals,
and signed difference (invoice minus estimate). Each line keeps the printed
item name or part number apart from its description. Older lines have no
`item`. Unique constraints prevent
reuse of identical documents, invoice numbers and exported revisions.
Unconfirmed previews do not create rows. A downgrade below 0003 removes
this evidence. Back up the database before any downgrade.

## Technical references (migration 0004)

Each confirmed upload stores a title, unique SHA-256 digest, original PDF
and ordered page text in a dedicated private table. Page citations use the
document ID, title and one-based PDF page. Estimators can search and
download. Only administrators can add references. The initial library is
append-only. Keep private backups before any downgrade below 0004.

## Approval and revision context (migration 0007)

A reconciliation with no approved chain is ineligible for reuse. Decision
version equal to the current review edition means pending. The original
edition is zero. A later decision with no chain means rejected. Each
correction records the previous JSON and hour indices as a private
`pair_revision` event. Active JSON carries the new edition and ordered
invoice categories. The current invoice reference remains unique.
The unique nullable chain stores an app job ID or a normalized import
reference in separate namespaces. Each decision also appends an event in
the same transaction. The owner and administrator share decision access.
Old binaries ignore the gate. Never run them alongside the upgraded app.

New export snapshots include private build decisions. New local turn records
identify the most recent export, generation, scope changes, evidence IDs
and schema versions. External turns additionally record requested and served
model information when available, profile version and a prompt fingerprint.
These fields do not enter the customer PDF or provider context.

The categories are `unknown`, `part`, `material`, `hours`, `service` and `fee`.
The import guesses them (`workspace/row_kinds.py`) and the administrator
corrects them. Only the corrected list is stored. A pair with an `unknown` row
or no categories can't be approved. Earlier versions could approve one, and it
stays approved. Its unsorted rows are counted when it is read, not stored.

## Pricing settings (migration 0009)

`shop_settings.pricing` holds the default markup, the card fee and the looks of the PDF (`logo`, `terms`,
`valid_days`, `show_codes`). They have
their own column because earlier versions reject unknown keys in the others.
Choosing the fee copies it into the draft, so a settings change never alters an
estimate. Drafts without a fee have no `card_fee` key and still open in earlier
versions. Drafts with one need this version. A downgrade drops these settings.

## Chat quotes (migration 0010)

`estimates.chat_ref` holds the Open WebUI chat ID that started a draft. The
newest draft with that ID is the chat's current quote. A line's optional
`source` says where the chat found its price. Editing the price in the
workspace removes it. Earlier versions cannot open drafts or exports that contain
it, so a downgrade below 0010 removes it from both. The downgrade also drops the chat links for
good: after upgrading again, an existing chat starts a new quote.

## Vehicle fields (migration 0011)

`reconciliations.car` holds the year, make, model and engine of a past job, as the
owner entered them. It is null until then, and is never filled from the label. A pair
made from one of our own exports takes the vehicle of that quote.

A draft or export holds the same four fields as `car`, next to `vehicle`, the text the
quote shows. `car` is left out when it is unknown. It is dropped when `vehicle` is typed
over and no longer reads as those four fields, so the two never disagree.
`estimator.workspace.vehicle.compare` is the only place that compares two vehicles.

0.10.1 runs on this schema and opens these quotes. It drops `car` from a draft it saves.
A downgrade below 0011 removes the fields from pairs, drafts and exports. The `vehicle` text stays.

## Suggested values and accepting (migration 0012)

A line in a draft may have `suggested`: likely values that nobody accepted yet
([ADR-0042](adr/0042-suggested-values.md), [ADR-0044](adr/0044-accepting-a-quote.md)).
It holds a `quantity` and a `unit_price`, the past job they come from (`source`), how
many similar jobs agree (`jobs`) and the vehicle of that job (`differs`, and `cars` as fields).
Two jobs are named if the hours are between theirs. The real fields stay empty meanwhile. It is
left out when there is none. `one_set` on the line marks a past price for a whole set. It stays
after the owner's yes, and a save clears that price if the quantity is not one.

- A price in the parts list is real. A charge on a past invoice and hours from a past job
  are suggested. So is a quantity that the AI picked, unless it is 1 or a number the user wrote.
- Code picks the past job, never the AI (`estimator.workspace.similar`). It does so when a line is
  added and again when the vehicle or the work is corrected in the chat, but not when only the
  customer's name is added. A value that the owner gave stays. A line that waits for the owner's
  price or cost gets none, which its `source` marks.
- The vehicle of the past job is compared with the quote's when the chat draws the quote. The
  comparison is never stored.
- `Entry.effective_quantity` is the only place that chooses between the two quantities.
  `Document.tidied` runs on every save. It drops a suggested value that can't count, because
  the real one is there or the kind of line has no price of its own.
- `needs_acceptance` is set when the page changes the vehicle of a quote from the chat or of a copy, and
  when the chat changes the lines, vehicle, rate, tax or card fee, and
  left out otherwise. Any other save in the workspace keeps the stored value, whatever the page sends.
- An "if needed" line has `if_needed` with the owner's `words`
  ([ADR-0050](adr/0050-sections-options-and-versions.md)). In a saved draft its `unit_price`,
  `unit_cost`, `markup_percent`, `usual_markup`, `source`, `said`, `cost_said`, `suggested` and `held`
  are inside `if_needed`, and so are the hours of a labor line. The usual fields are empty, so 0.14.0
  finds no price and asks. `Entry` moves them at every read and write, and the app itself sees them in
  the usual place. A comparison with an invoice doesn't count such a line as quoted.
- A line may have a `section`, without control characters. Names that differ only in case or spaces are
  stored as the first line spells them, and "Other" is stored as none. It is left out when empty. 0.14.0
  ignores it, shows the same total, and drops it when it saves. It is no part of what a yes is about.
- `budget` is what the customer wants to spend, and `version` the shop's own name for this version of the
  quote. Neither is on the PDF or part of what a yes is about. Both are left out when not set, and
  0.14.0 ignores them and drops them when it saves.
- `Document.accept` moves suggested values into the real fields, and `source` then says where
  they came from. `Document.for_customer` is the gate before a PDF, so an export never holds a
  suggested value or a mark.

A line may also have `said` and `cost_said`: which number in the chat its price or hours, and its
cost, were read from. Each holds the place of the message among the user's messages, the place of the
number in it, and whether the price is for each one. So one written price goes on one line, and
another quantity keeps only a price for each. If the value or the message is another one by now, the app
ignores them.

`web_number` on a line is a part number that only a web page named, without its dashes
([ADR-0047](adr/0047-research-in-the-chat.md)). The quote says so while the line still holds that
number. It is left out when there is none. The numbers come from the search's row in `assistant_events`:
`kind` is `attempt`, and `data` has `look_up: true`, the words of the job and how many messages the
owner had written (for the next search in the same chat), and the `findings` in plain letters and digits. That row also
counts for the two searches of a quote and for the monthly limit.

A row in `assistant_events` with the `kind` `customer` holds the name that a quote had before it was replaced or
taken off. A web search from the chat may not hold it.

`held` marks a line that waits because the app couldn't use a price or time of the owner's. It holds
their words, where they are in the chat, whether they speak of a selling price, so that a cost alone
doesn't settle them (`price`), and what the line said before (`kept`). The real fields are empty meanwhile. A real price or hours, also typed in the
workspace, ends it. `taken_off` on the draft lists lines that were removed while they waited, so that
they wait again if they come back. All of these are left out when empty. 0.10.1 and 0.11.0 ignore them, and
show a line that waits as missing.

`tax_labor` is in `shop_settings.pricing` and left out while it is on. It only sets `taxable` on new labor lines,
and only if the quote has no labor yet, or both kinds. The total comes from each line's own `taxable`, so
every version reaches the same one. A save of the settings in 0.10.1 or 0.11.0 drops it.

`concern` on a line holds one sentence on each line of text. The chat writes its own, about a past job or
the vehicle before, in front of what the AI or the owner wrote. The owner's yes in the chat is an ordinary
`decision`, with their words as the reason. `doubted` on the draft lists parts that were taken off
while a doubt was open, so that they are asked about again if they come back. It is left out when empty, and
older versions ignore it. A sentence from elsewhere, such as "check that it fits" for a part number found on the
web, is one more line of text in `concern`. So 0.10.1 and 0.11.0 hold back the PDF as well. Only a yes
in the chat or a reason on the page settles a concern: the page's accept button gets a 409 while one is open.

`markup_percent` on the draft is the markup that the owner gave in the chat for this quote only. Without
it the setting counts. The tax and labor rate already have their own fields. `declined` lists the parts
that the owner said no to, by number and name, so that the chat doesn't name them again. Both are left
out when empty. 0.10.1 to 0.13.0 ignore them, and drop them when they save. Costs that were priced with
the markup stay priced, because each line has its own `markup_percent`.

`usual_markup` on a line says that its markup is the one of the quote or the shop. A new markup for the
quote reaches such a line, also while it waits (`held.kept`). One that the owner typed for the line stays.
It is left out when not set, and 0.10.1 to 0.13.0 drop it. In a draft without it, a line with a `source`
follows the quote, because the chat set its markup. Any other line keeps its markup, and the reply says so.

`markup_said` on a line is a markup that the owner gave for that line alone: `percent` and their `words`. While the line has a cost and no price, `markup_percent` has the
same number. It stays while the line waits, and goes when another markup is typed in the workspace. It is
left out when not set. 0.14.0 ignores it and still reads `markup_percent`, so the total is the same. It
drops the field when it saves, and gives the line the usual markup if the cost comes only there.

`estimates.shown_generation` is the version of the quote that the chat drew last, written in the
same transaction. It is null for a quote that the chat hasn't shown since the upgrade.

0.10.1 runs on this schema. It ignores the new fields and asks for the missing values. It doesn't
know that a quote waits for acceptance, so check such a quote before you export it there. A draft
that it saves loses the new fields, and then counts as the owner's own. A downgrade drops only the column. The suggested values stay in the drafts, because taking them out
would let an unaccepted quote pass after the next upgrade. Versions before 0.10.1 can't open those
drafts.

## Past invoices (migration 0013)

`past_invoices` holds one row per invoice from a QuickBooks file
([ADR-0045](adr/0045-past-invoices-from-quickbooks.md)). They lend prices and hours to quotes. The
search, Job history and templates don't use them yet. The file itself and its customer columns are
never stored.

- `ref` is the number as the file writes it. It is unique without regard to capitals.
- `day`, `subtotal`, `tax` and `total` are a date and `NUMERIC(14,2)`. A total of zero or less is
  possible.
- `lines` is a list of `line`, `item`, `description`, `quantity`, `rate`, `amount`, `kind` and
  `flags` (`amount`, `negative`, `zero`, `removed`). The numbers are decimal strings, exactly as in
  the file. `kind` is what the version that loaded it guessed. A quote guesses again.
- `notes` are rows without numbers. `estimates` are the estimate numbers. `vehicle_text` is the
  text in the file, and `car` holds its four vehicle fields, or null.
- `flags` are `removed`, `vehicle` and `estimate`: something was replaced, the vehicle isn't clear,
  or another invoice has the same estimate. A later file can add `estimate` to a saved invoice.
- `off` means that the invoice doesn't count. It starts as true if there was nothing to pay. From
  then on only the owner changes it.
- `digest` tells whether a later file says something else. It can be compared only between rows with
  the same `reader_version`. Otherwise the day and the sums are compared.

An invoice can also be in `reconciliations`, if its pair came later. `history.past_jobs` is the one
place that reads both for a quote, and counts it once. For each message it reads the small columns of
all invoices, the lines of those on the same model, and of the others only rows with a part number that
the quote needs. `notes` are read only
to see whether the labor row says all of the work, and `vehicle_text` never. 0.11.0 runs on this schema and ignores the table. A downgrade below 0013 deletes the
imported invoices and nothing else.

## Job lists (migration 0014)

`job_lists` holds the lists that the owner saved from a corrected quote
([ADR-0048](adr/0048-own-job-lists.md)). Rows are only added. No row is ever changed.

- `name` is what the owner calls it, and `work` is the work of the quote, without the customer.
- `car` has `year`, `make`, `model` and `engine`.
- `lines` is a list of `kind`, `description`, `code`, `unit` and `quantity`. A quantity is a decimal string,
  or null if the owner never confirmed it. It is always null for labor and for anything counted in
  hours. There is no price, cost, rate or hour in it.
- `web_number` is there only for a part number that a web page named. The next quote says so again.
- `set_aside` is true in the row that "forget my cam list" adds. `created` is when the row was added.

The newest row with the same name, make, model and engine counts. If that one is set aside, so are the
older ones. There is no uniqueness rule: saving takes a lock on the table, compares, and adds a row only if
something changed.

`listed` on a line of a draft is what a list gave it: the row's `number`, its
`name` and `car`, the part number (`code`), the `description`, the `quantity`, and `cleared` once the part number has gone. The app needs it to take the part number off when the quote gets another
vehicle, and to keep a quantity that the owner had saved before. It is left out when the line came from
elsewhere.

0.13.0 ignores the table and the field, and drops the field when it saves the draft. After that the app
no longer knows that a line came from a list. If the vehicle of that quote is corrected later, its part
numbers and their prices stay, and a quantity from the list is saved blank unless the owner accepts it.
Check the part numbers of such a quote yourself. A downgrade below 0014 deletes the lists and nothing else.

## Revision branches (migration 0008)

Drafts may have a server-created path of ancestor job IDs, revision numbers
and maximum turn IDs. An export captures its local chat boundary under the
draft lock. Branches filter by job and boundary during pagination. No turn
text is duplicated. The first ancestor identifies the approval chain.
