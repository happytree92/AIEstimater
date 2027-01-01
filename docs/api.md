# API

`estimator-api` serves four groups of endpoints. Only `open-webui` can reach it in production; it publishes no host port (DEVELOPER_PLAN §3.1).

| Group | Endpoints | Auth | Status |
|---|---|---|---|
| Health | `GET /healthz`, `GET /readyz` | none | available |
| OpenAI-compatible | `GET /v1/models`, `POST /v1/chat/completions` | internal bearer key | available |
| Estimate preview | `POST /v1/estimates/preview` | internal bearer key | stateless |
| Admin | ingest and review | to be decided | M4 |

Interactive docs (`/docs`, `/openapi.json`) are served only when `ESTIMATOR_ENV=dev` (DEVELOPER_PLAN §7.8).

Every response carries an `X-Request-ID` header. The same ID appears as `request_id` on every log line written while serving that request, so a user report can be matched to the logs.

An unhandled error returns `500` with a generic body in the OpenAI error shape (`{"error": {"message": "Internal server error. Reference: <request_id>.", "type": "server_error", "code": "internal_error", ...}}`), still with `X-Request-ID`. Nothing about the cause reaches the client.

The crash report is one `unhandled_error` log line with:
- `request_id`, `method`, `path`, the matched `route` (for example `/v1/chat/completions`), `status` and `duration_ms`;
- `exc_type` and the traceback as structured data (file, line and function per frame). The traceback has no frame locals and no exception messages or notes, because those can quote input or a provider's response;
- any safe identifiers the handler put in `request.state.log_context`, such as the chat profile. Only a dict is used, and keys that would replace the report's own fields (`request_id`, `method`, `route` and so on) are ignored, so a handler mistake can't break the report or the 500.

Headers, bodies and prompt text are never in it.

## Health

### `GET /healthz`

Liveness: answers while the process can serve requests. No dependencies are checked.

```json
{"status": "ok"}
```

### `GET /readyz`

Readiness: runs every registered check. Returns `200` when all pass and `503` when any fails. A check's value is `ok` or a short reason that never contains secrets or connection details.

```json
{"status": "not_ready", "checks": {"database": "unreachable", "profiles": "ok"}}
```

Registered checks:

| Check | Fails when |
|---|---|
| `profiles` | No enabled profile |
| `database` | `SELECT 1` fails (5-second connect timeout) |
| `migrations` | The schema is unmigrated or behind this code's head revision. A newer, unknown revision counts as ready: that is the rollback case (ADR-0021). |

## OpenAI-compatible endpoints

### Authentication

Every `/v1/*` request needs `Authorization: Bearer <ESTIMATOR_API_KEY>`. The key is compared in constant time. A missing or wrong key returns `401` with `WWW-Authenticate: Bearer`.

### Errors

Errors under `/v1/` use the OpenAI format, so Open WebUI can display them:

```json
{"error": {"message": "Invalid or missing API key.", "type": "authentication_error", "param": null, "code": "invalid_api_key"}}
```

Invalid request bodies return `400` with `code: "invalid_request"` and `param` set to the first offending field. Submitted values are never echoed back.

### `GET /v1/models`

Lists every enabled profile as a model (ADR-0008, `docs/prompts-and-profiles.md`).

```json
{
  "object": "list",
  "data": [
    {"id": "estimator", "object": "model", "created": 1797022000, "owned_by": "estimator", "name": "Estimator"},
    {"id": "estimator-tasks", "object": "model", "created": 1797022000, "owned_by": "estimator", "name": "Estimator (background tasks)"}
  ]
}
```

`created` is the time profiles were loaded (Unix seconds).

## Logging

Logs are JSON lines on stdout. Each has `event`, `level`, `logger` and `timestamp` (ISO 8601, UTC). Each request produces one `request` event with `method`, `path`, `status`, `duration_ms` and `request_id`. Probe requests (`/healthz`, `/readyz`) log at debug level only. Request and response bodies, headers and query strings are never logged.

### `POST /v1/chat/completions`

Runs one turn of a chat against the profile named by `model` (ADR-0022). The model always streams from the provider; the client chooses `stream: true` (SSE) or `stream: false` (one JSON body).

**What is read from the request**

| Field | Use |
|---|---|
| `model` | Profile id. An unknown or disabled profile returns `404` `model_not_found`. |
| `messages` | Only `user` and `assistant` **text** is kept. Consecutive same-role turns are merged. The conversation is trimmed to start and end with a user turn. No user text left: `400` with `param: "messages"`. |
| `stream` | `true` for server-sent events. |
| `stream_options.include_usage` | Adds a final usage chunk to the stream. |

**What is ignored, by design (§7.1):** client `system`/`developer` messages, `tools`, `tool_calls`, `role: "tool"` results, images, `temperature`, `top_p`, `max_tokens`, `seed`, `stop`, `response_format`, `reasoning_effort` and any unknown field. The profile alone decides the system prompt, model, `max_tokens` and `effort`.

**Headers recorded (if present and safe):** `X-OpenWebUI-User-Id` → `llm_calls.user_ref`, `X-OpenWebUI-Chat-Id` → `llm_calls.conversation_ref`. Other forwarded headers, such as the user's name and email, are not stored.

**Non-streaming response**

```json
{
  "id": "chatcmpl-…", "object": "chat.completion", "created": 1797026126, "model": "estimator",
  "choices": [{"index": 0, "message": {"role": "assistant", "content": "…"}, "finish_reason": "stop"}],
  "usage": {"prompt_tokens": 42, "completion_tokens": 6, "total_tokens": 48}
}
```

**Streaming response** (`Content-Type: text/event-stream`): one `chat.completion.chunk` per step of the tool loop, then one for the quote. A profile without tools answers in one chunk. Text waits until it is whole, because the words after a number say what it is. The first chunk carries `"role": "assistant"`. A final chunk has an empty `delta` and the `finish_reason`. An optional usage chunk has `choices: []`. The stream ends with `data: [DONE]`.

**`finish_reason`:** `stop` (finished), `length` (hit the profile's `max_tokens`), `content_filter` (the model declined; the text then ends with a short note asking the user to rephrase).

**The model's own sentences never show a dollar amount** (numbers invariant, plan §7.4; ADR-0042, `estimator.tools.prose`). The words beside a number, on the same line, say what it is. A number that they don't explain could be a price, so it is taken out.

| In the model's text | What the user sees |
|---|---|
| An amount in digits or words (`$1,200`, "two grand", "9.60/qt", "12 each"), or a number with no explanation ("the kit is 680") | "(see the quote)", or "(price left out)" before there is a quote |
| Hours, days or minutes that no record, quote or message gives, except a time to wait ("let it cool for 2 hours") | "(no hours on record)" |
| A percentage that no setting or message gives | the same as an amount |
| Part numbers, names (F-150, V8), years, sizes, quantities, hours and percentages that a record, a setting, the quote or the user gave | the number |
| A bare number that the user wrote as a name ("408 stroker", "the Chevy 350") | the number, unless it stands where a price would ("the total is 408") |
| A number with a technical unit or another clear meaning that nobody gave ("22 ft-lb", "10.7:1", "a 5/8 socket", "the 2011 Ford", an unknown part number) | the number, with "(not checked)" once at the end of its sentence |

The user's own dollar amounts are taken out too, because the quote may charge something else. Tables the model writes are dropped, and the quote that the app draws is never touched. What the AI itself named on the quote is not a source, but the quantities on the quote are.

The word lists are at the top of `prose.py`. A word missing from the lists that explain a number hides that number. The short lists of words that speak for a price (`_LEADS`, `_PRICED`) and that end a name (`_ENDS`) work the other way: a missing word there can show an amount. That takes an amount that looks like something else: a small count beside a part ("the 20 plugs"), a size with one decimal ("the 9.6 oil"), a year beside a capitalized word, a number up to twelve in words ("nine handles it"), or the user's own number. All but the last two are marked "(not checked)".

A profile without tools writes chat titles, tags and suggested replies. There an amount is cut out with nothing in its place, inside the JSON that Open WebUI expects, and nothing is marked. Suggested replies come from a fixed list of things the chat can do (`estimator.orchestrator.replies`). The model only picks from it, and the first three stand in if it picks something else. The conversation in the request is the source. `llm_calls` keeps the model's own text and `numbers_removed`.

**Errors**

| When | Non-streaming, or before any text was streamed | After text was streamed |
|---|---|---|
| Provider rate limit (after SDK retries) | `429` `upstream_rate_limited` | `data: {"error": …}` then `[DONE]` |
| Provider unavailable or unreachable | `502` `upstream_unavailable` / `upstream_connection` | same, in-stream |
| Provider rejected the request | `502` `upstream_rejected` | same, in-stream |
| Provider rejected our key | `502` `upstream_auth` | same, in-stream |
| Profile `limits.request_timeout_s` exceeded | `504` `upstream_timeout` | same, in-stream |
| Any other error (a bug) | `500` `internal_error`: a generic body whose message names the request ID, plus `X-Request-ID` and an `unhandled_error` crash report | `data: {"error": {"type": "server_error", "code": "internal_error", …}}` then `[DONE]`, plus a `chat_stream_error` crash report |

Messages are generic. Provider error text is never passed to the client; the exception class goes to the logs and `llm_calls.error_type`.

**Recording:** every call writes one `llm_calls` row, whether it ends `ok`, `refusal`, `error`, `timeout` or `cancelled` (the client went away before `[DONE]`). It also writes one `chat_completion` log line with status, latency, time to first token, token count and served model, but never content.

**Not enforced yet:** `limits.max_input_tokens` and `limits.max_tool_iterations`, which arrive with the tool loop in M5.

## Internal estimate preview

`POST /v1/estimates/preview` uses the existing server-side bearer key.
Never send that key to a browser or expose this operation as a model tool.
The API does not save, export or send the estimate anywhere.

Synthetic request with an explicit tax rate and shared hourly rate:

```json
{
  "tax_percent": "5",
  "hourly_rate": "80",
  "lines": [
    {"line_id":"p1","description":"Demo part","kind":"part","quantity":"2","taxable":true,"unit_cost":"10","markup_percent":"25"},
    {"line_id":"l1","description":"Demo installation","kind":"labour","quantity":"1.5","taxable":true,"hours_confirmed":true}
  ]
}
```

Expect a subtotal of 145.00, tax of 7.25 and total of 152.25. Decimal
results are strings. Each line returns its ID, pricing basis, unit price,
amount and any issues. The estimator can edit and resubmit the draft.

Optional: `section` (text) and `if_needed` (true or false) on a line, and `budget` on the
draft. The answer then has `sections`, and `budget_left` in the totals. See the
[calculation contract](data-model.md#manual-calculation-contract-adr-0032).

Use one to 500 lines with distinct IDs. For part, fee, service or material,
provide `unit_price` directly or `unit_cost` and `markup_percent`. An
explicit selling price may retain cost but excludes markup. Labor uses
the common rate. Customer-supplied lines use `customer_supplied` and
always contribute zero. Neither accepts individual prices. Set `taxable`
on every line. `suggested_quantity` and `suggested_unit_price` stand in for a missing
quantity or price, and the line and totals then say `suggested`. Missing decisions yield HTTP 200 and null totals. Invalid
inputs or overflow yield HTTP 400. See [rounding rules](data-model.md).

## Workspace conversation

The workspace conversation POST accepts an optional boolean
`public.component_review` (default false). OpenAI can request one additional
call for sanitized inventory and approved invoice categories. The response
includes `turn.activity`, `turn.reviewed` and per-item `reasons`. Older
turns may omit these fields. The approval and generation checks still apply.

## Invoice review editions

Admin requests under the workspace API can supply an invoice `categories`
array to `POST /pairs` with confirmation. Use one entry per invoice line.
Valid values are `unknown`, `part`, `material`, `hours`, `service` and `fee`.
The preview returns a guess for each row in `categories`. Send the checked list
back beside `confirmation`, not inside it. `PUT /approvals/{key}` answers 409 to
an approval while a row is `unknown` or the pair has no categories, and names the
rows. `unclassified` in `GET /approvals` counts them.

- `GET /pairs/{key}/extract?version=N` previews the original documents.
- `PUT /pairs/{key}` accepts the current version, categories and a complete
  confirmation with a nonempty note. Withdraw approval before editing.
- `GET /pairs/{key}/previous` returns one archived review. Pass its cursor
  as `before` for the next older review. These three endpoints require admin.

Use the version from approval detail. Refresh on 409. Suggestions include
an edition. Submit `pairs` as objects containing `id` and `edition` for
draft creation and updates. A legacy integer denotes the original edition.

Each estimate and invoice line has `description`, `quantity`, `amount` and an
optional `item` (up to 160 characters): the printed item name or part number.
Quantity may be zero. Lines saved earlier have no `item`.
A preview can return blank quantities or amounts, and `check`, a list of notes
for the review. `check` is ignored and never stored if you send it back.

## Past invoices

For administrators, under the workspace API. The file is described in
[the layout](workspace.md#layout-of-the-past-invoices-file).

`POST /past-invoices` takes `content`, the text of the file. Without `checked` it saves nothing and
says what would happen. Send the same `content` again with the `checked` from the answer to save it.
Both answer with:

- `checked`: stands for exactly this file.
- `new` and `unchanged`: how many. After a confirmation, `new` counts what it saved itself.
- `changed`: numbers of invoices that say something else now. The saved ones stay as they are, unless
  the confirmation also has `replace` as true. Then `replaced` says how many were replaced, and what was
  left out and the vehicle stay as they were.
- `ordinary`: true for QuickBooks' own export, whose totals are before tax. Otherwise it is left out.
- `paired`: numbers that a pair of PDFs already holds, also a rejected one. They are skipped.
- `refused`: a list of `ref` and `reason`. `ref` is empty if the number doesn't look like one. An
  invoice from the future is refused too.
- `duplicates`: groups of numbers with the same day, rows and total, in the file or saved. A pair of
  PDFs is in a group if its number has the same digits and its total is the same, such as 8100 and
  INV 8100. The invoices are saved like the others. An invoice that is left out is in no group,
  nor is a new one with nothing to pay, because it is saved as left out.

It answers 400 with the reason if the whole file can't be used, and 409 if it isn't the file that was
checked. An error while saving saves nothing.

`GET /past-invoices` lists what is saved, newest day first, then by number, 25 at a time. `page`
starts at 1. `show` is `all`, `off` (left out), `flagged` (not left out) or `duplicates`. Numbers are
sorted as text, so 1000 comes before 999. It returns:

- `count`: how many invoices there are on all pages.
- `invoices`: each with `ref`, `day`, `total`, `off`, `rows` (how many, without notes), `items` (up to
  three texts from the rows with the highest amounts), `flags` and `duplicates`. The flags are
  `vehicle`, `estimate`, `amount` and `removed`. `duplicates` holds the other numbers that may be the
  same invoice, also of a pair of PDFs. An invoice that is left out has none and is none.

Each also has `vehicle` (text), `car` (its fields) and `lines`, all rows with `text`, `quantity` and
`amount`. `query` keeps only invoices with every one of its first eight words.

A `show` or `page` that isn't understood is refused with 422.

`PUT /past-invoices` takes `ref` and `off`. True leaves a saved invoice out, false takes it back. It
returns both, or 404 if there is no such invoice. `PUT /past-invoices/vehicle` takes `ref` and `car`, the
[vehicle fields](#vehicle-fields), and keeps them whatever a later file says.

## Vehicle fields

`car` is an object with `year` (1900 to 2049, or null), `make`, `model` and `engine` (up to 50
characters each). Four empty fields are the same as `null`.

- A document may carry `car`. It is kept only while `vehicle` is the same text: the four
  fields with a space between them. It is left out when there is none.
- `POST /pairs` accepts `car` with the confirmation. For an exported revision without one,
  the quote's own `car` is used, and the preview returns it. `PUT /pairs/{key}` keeps the saved
  one unless `car` is sent.
- `PUT /pairs/{key}/car` (admin) takes the four fields as its body, for a pair in any status.
  It changes neither the approval nor the version.
- `GET /approvals` and `GET /approvals/{key}` return `car`, or `null` if it was not entered.
- `GET /without-vehicle` returns the ids of all approved pairs without a make or a model, newest
  first.

## Workspace history checks

`POST /checks` accepts `query`, `scope` and an optional `car`. With one, only approved
pairs on the same vehicle are returned. See the
[matching limits](workspace.md#check-quantities-and-fitment).
Without one, the work alone decides. `POST /suggest` accepts the same `car` next to its
required `vehicle` text. `car` is never sent to the AI. In both, `unmatched` and
`increases` omit invoice rows classified as `fee`.

## Markup and card fee

`PUT /settings` (admin) also accepts the looks of the PDF: `logo` (a PNG as base64, at most 1,200 pixels a side and
400,000 characters), `terms`, `valid_days` (1 to 365, or null) and `show_codes`. A field that is left out keeps
its value. `GET /settings/sample` (admin) returns a PDF of an invented quote with the saved settings.

`PUT /settings` (admin) accepts `markup_percent` and `card_fee`, an object with
`percent` (above 0, up to 100), `base` (`total` or `subtotal`) and `taxable`.
Omitting either keeps its value and `null` clears it. A document may carry its
own `card_fee`. Totals then include `card_fee`. The model never sets either.
It also accepts `tax_labor` (true by default): whether new labor lines are taxed. Left out, it stays as it is.

## Suggested values and accepting a quote

A line may carry `if_needed`, with the owner's `words` or empty. It has a price and is in no total.
`GET /estimates/{id}` gives its price in the usual fields. A document that is sent may have it there,
or inside `if_needed` as in a saved draft. If a `PUT` changes the mark of a line that was there, the
quote needs a new yes. A line that comes back under another ID, with the same name or code, is the
same line. In `GET /templates/{id}/{revision}` the `quantity` is null if the line had none. `POST /progress` gives the totals also while such a line has no price.

A line of a document may carry `suggested`, with `quantity`, `unit_price`, `source`, `jobs`,
`differs` and `cars`, the vehicles of those past jobs, and `one_set`, if a past price is for a whole set. A document may carry `needs_acceptance`. All are left out when unused
([data model](data-model.md#suggested-values-and-accepting-migration-0012)).

- `POST /estimates/{number}/accept` takes the `generation` and returns the accepted estimate.
  It answers 409 if another tab changed the estimate or a line isn't finished or may not fit, and names the line.
- `PUT /estimates/{number}` ignores the `needs_acceptance` it is sent and keeps the stored one. Another vehicle on a quote
  from the chat, or on a copy, sets it. Another spelling or a filled gap doesn't.
- `POST /estimates/{number}/export` answers 409 until the quote is accepted.
- `POST /progress` counts suggested values. The lines and totals that rest on one say `suggested`.

## Quotes in the chat

A profile that lists `tools` runs a tool loop behind `POST /v1/chat/completions`
(ADR-0039). The response format is unchanged. The model's reply comes first,
then the quote as a Markdown table drawn by the app. Quotes need the
`X-OpenWebUI-Chat-Id` header, which Open WebUI sends when
`ENABLE_FORWARD_USER_INFO_HEADERS` is on. A chat over the profile's
`max_input_tokens` returns 400 with `context_length_exceeded`. Each model call
writes its own `llm_calls` row with the same request ID.

`set_price` and `set_hours` take the line and the user's exact words, never the number
([ADR-0042](adr/0042-suggested-values.md)). The app reads it from the user messages in the request,
from the one that began the current quote on. It finds that one by the quote numbers in the
assistant messages. A refusal tells the model what to ask. A refused price or time leaves its line open.
Below the quote the app lists the prices and times in the latest message that no line took.

`set_rate` takes which rate (`tax`, `labor` or `markup`) and the user's exact words, and the app reads
the number. It changes this quote only, never the settings. The app takes a rate only if it understands
the whole latest message: rates, prices and hours that the quote has already, or the job itself. A bare
number counts only if the last reply asked for that one rate, and for the whole quote. After a reply
about one line, a markup or labor rate counts only if the answer itself says "for this quote", "on all
parts" or "for everything". The same holds while a line in the table needs a price, unless the reply
asks for that rate. A labor rate with its name also counts if only parts need a price. "Raise the labor
rate to 140" names the new rate. Other words for more or less, such as "plus 10 an hour" or "raise it by
10", are refused: they may not be the whole rate. Only "add 6% tax" counts, on a quote that has no tax yet. A number beside
"times", "points" or "over" is no price of a line either. Each number has
one use, so a rate is never also a price or hours, in either order and in later messages. Anything
else is refused, and nothing changes. With `line`, the ID of a line, `set_rate` sets the markup of that
line only. The words must not name another line, all parts or a condition. The usual markup is given
back the same way. The line then has `own_markup` in the result, without the number. A number is never
taken for a line and for the quote. The reply shows each rate as the app read it, and the lines that keep a
markup of their own. A tool result has `ask_for` while a rate is missing. `past_job_also_had` names the parts and materials that the similar past job had and the quote
lacks, never with a price. `check_fit` names the lines with a part that may not fit, and why. `leave_out` takes those names and the user's exact words, and works only for a plain no. It leaves out
only parts that the user named, or that the last reply asked about or showed. `change_line` with `remove`
counts as such a no only if the user's message says so.

`look_up` takes only a topic (`parts`, `fit` or `forgotten`) and is offered only if the chat may search
the web ([ADR-0047](adr/0047-research-in-the-chat.md)). The app writes the search from the quote's
vehicle and work and sends it to OpenAI in a request of its own, with its own `llm_calls` row. No reply,
title or suggested reply holds an address in the AI's own text. The reply shows "Looking this up..."
first, and the findings between two fixed markers above the quote. The app takes that block out of later
requests. A search that fails or isn't allowed is a normal tool result with the reason.

A line in `add_lines` may have a `concern`: what the AI wants the user to check about the fit. It can't
hold a number that nobody gave.

A profile that lists `set_rate` or `leave_out` works only with a version that has these
tools. 0.13.0 refuses to load it. So going back to 0.13.0 needs the version 4 profile and prompt as well.

`save_job_list`, `use_job_list` and `forget_job_list` take only the user's exact words
([ADR-0048](adr/0048-own-job-lists.md)). The app checks them against the latest message and takes the name
of the list from there. What it did stands between the model's reply and the quote. The model gets the
same text, and never a price.

`add_lines` takes a `section` for a line, and `set_section` takes line IDs and a name, empty for none. A
name with an amount is refused. `add_lines` takes `if_needed` for a line, and `change_line` takes
`if_needed` or `include`. A line leaves the total only if the user's words hold a condition, such as "if
needed" or "only if it's worn", in a sentence that doesn't name only other lines. Otherwise the line is in
the total and the result has `ask`. `include` is refused while the latest message still says "if".
`set_budget` takes the user's words for the one amount, and `copy_quote` a name for a new version of the
quote in the same chat. Later calls change the newest version. None of them takes a number.

The tool `accept` takes the user's exact words and, if they mean only some lines, the line IDs. It
works only if the last assistant message in the request holds the quote as the app drew it. So the
client must send that message back unchanged, as Open WebUI does. The spacing may differ
([ADR-0044](adr/0044-accepting-a-quote.md)). A bare "yes" also needs a reply that asked nothing else and
offered nothing else, such as "Let me know if you want the belt".
After "Do you want me to add the drive belt?" it accepts nothing, but "looks good" does.

While a part in doubt is open, a yes to the whole quote settles that too, but only if the last message showed
the doubt and said nothing else of a part than that it is on the quote. After "So the bearing doesn't
fit. Correct?" the app asks again. About the fit alone:

- "The pilot bearing fits" and "line 2 fits" settle that part.
- "It fits" needs a last message that can only be about one open doubt, and "they all fit" or "both fit" one
  that names no other part.
- "Yes", "it does" and "the bearing is fine" need a last message that asked whether that part fits.
- "All parts fit" settles all parts from past jobs without a vehicle at once.

A question, a "no", the name of another line, or one word that the app doesn't know settles nothing. It accepts no price and no hours.
