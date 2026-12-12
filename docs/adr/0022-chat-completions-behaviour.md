# ADR-0022: Chat completions: provider calls, errors, refusals and recording

- Status: Accepted
- Date: 2026-12-11T22:20Z
- Decided by: Agent-proposed; accepted when PR #12 was merged (`12ed1fd`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #12 (squash commit `12ed1fd`)

## Context

`POST /v1/chat/completions` is the product's only user-facing path (DEVELOPER_PLAN §3.2, §7.1, §7.3). It must:
- stream to Open WebUI;
- own the prompt, tools, model and sampling, ignoring the client's;
- retry provider 429 and 5xx errors and surface a clean error otherwise;
- enforce a per-request timeout;
- record every call.

Several choices are not fixed by the plan:
- how to report errors once a stream has started;
- whether to stream from the provider when the client doesn't stream;
- how to treat refusals;
- what "cancelled" means.

Open WebUI 0.14.0 sends tools, tool results, images and sampling fields by default (`docs/open-webui.md`).

## Options considered

Errors and streaming:
1. **Await the first provider event before starting the HTTP response.** A failure before any text then gets a real status code (429/502/504); a later failure goes into the stream as an OpenAI `error` object, then `[DONE]`. Pros: clients see proper errors whenever possible. Cons: the first byte waits for the provider's first token, which the client would wait for anyway.
2. Start the SSE response at once and report every error in-stream. Cons: every failure looks like HTTP 200 to Open WebUI and in the logs.

Provider mode:
1. **Always stream from the provider; non-streaming clients get the collected text.** Pros: one code path, and no HTTP timeouts on long answers (current API guidance). Cons: none significant.
2. Use the non-streaming API for non-streaming clients. Cons: two code paths, and a timeout risk on long outputs.

Timeout:
1. **One deadline over the whole call, from `limits.request_timeout_s`**, enforced while waiting for each next event. The SDK's own per-attempt timeout is set to the same value. Pros: a real cap on how long a user waits, retries included.
2. Only the SDK's per-attempt timeout. Cons: with retries, the wait can reach timeout × (retries + 1).

## Decision

- Options 1, 1 and 1 above.
- **Conversion:** keep only `user` and `assistant` text, merge same-role runs, and trim the conversation so it starts and ends with the user (these models reject assistant prefill). Everything else is dropped silently, including images. Image support would need its own ADR.
- **Provider call:** `client.beta.messages.stream`, with `model`, `system`, `messages`, `max_tokens` and `output_config.effort` from the profile. No sampling parameters. With `refusal_fallback: default`, the request also sends `betas: [server-side-fallback-2026-07-01]` and `fallbacks: "default"` (ADR-0020). The SDK retries with backoff (`max_retries=2`).
- **Errors:** SDK exceptions are mapped to our own kinds (rate limited, unavailable, connection, rejected, auth, timeout). Each kind has a fixed, generic client message and an HTTP status (429, 502 or 504). Provider error text is never forwarded; the exception class is logged and stored. Any other exception (a bug, or an error the SDK mapping doesn't know) is recorded as `error` with its class name. Before any output it becomes the request middleware's generic `500`, with its `unhandled_error` crash report. The chat handler adds the profile ID to that report through `request.state.log_context`. After output has started, a generic `server_error` object is sent in the stream, then `[DONE]`, and a `chat_stream_error` crash report is logged with the same fields: request ID, route, duration, exception type, profile and traceback without locals. Both client messages name the request ID. It is never recorded as `cancelled`.
- **Refusals** (`stop_reason: "refusal"`): `finish_reason: "content_filter"`, plus a short note asking the user to rephrase, appended after any partial text. The call is recorded with status `refusal`.
- **Recording:** exactly one `llm_calls` row per call, for every outcome. A stream closed before `[DONE]` is `cancelled`, whether the task was cancelled or the generator was closed later by the event loop. The completion log line names its own request ID explicitly, because a late close can run in another request's context.
- **Response `model`:** the profile id (for example `estimator`), not the Claude model ID, so Open WebUI's view stays stable when a profile changes model.
- **Interim numbers guard** (review loop findings #12 F1 and F2, rounds 1 and 2; Owner decision D-037: "currency amounts"): currency amounts in the model's text are replaced with `[number removed]` before they reach the client, in streaming and non-streaming responses (`estimator.orchestrator.numbers_guard`). Other numbers are kept.
  - **Why now:** the plan puts the full guard in M5, but M3 deploys to production first. With no engine output in M1, no model-written amount can be correct (plan §7.4 item 3).
  - **History:** round 1 replaced single amounts marked by a currency symbol, code or word. Round 2 found bypasses ("1,200 US dollars", "500€", a "Cost ($)" table header over bare numbers, "$1,000 or 2,000") and quadratic backtracking, so the guard briefly removed every number (D-036). The Owner then chose currency amounts only (D-037), with those bypasses kept closed. That is why the guard works on context rather than on single amounts.
  - **The rule:** a *money mention* is a currency symbol (any Unicode `Sc` character, fullwidth ones included), a currency code or name (`USD`, "dollars", "yen", "rupees"; fullwidth letters count), or a price word ("cost", "price", "total", "rate", "fee", "tax", "budget", "quote", "paid", "amount" and others). The full lists are in the module. "CAD" and "RUB" count only in upper case next to a number ("CAD 1,200", "500 RUB"), because "CAD drawing" and "rub down" are common in this trade (round 4, #12 F2). A *block* is a run of lines up to a blank line or a heading: a paragraph, a list or a table, with any label line directly above it.
    - **In a block that mentions money, every number is replaced**, and list numbering at a line start becomes `1`. A mention anywhere in a block counts, so "300 for paint, in USD" is caught, and so are table cells under a "Cost ($)" or "Amount" header.
    - If that block's last line ends with a colon ("Here are the costs:", "**Costs:**"), **the next block is covered too**, across any blank lines (round 4, reviewer suggestion).
    - **A heading that mentions money covers its whole section**: up to the next heading of the same or a higher level (as many `#` or fewer). Its sub-headings and their blocks stay inside, so "## Cost estimate" covers "### Materials" and "### Labour" (round 4, #12 F1). Numbers in those sub-headings are replaced too.
    - Numbers anywhere else are kept unchanged.
  - **What counts as a number:** a run of decimal digits in any script (`\d`), with `,` `.` or a space (also non-breaking or thin) between digit groups.
  - **Accepted interim gaps** (not caught): amounts written as words ("twelve hundred dollars"); numeral symbols: Roman numerals (letters such as "XII", and characters such as "Ⅻ"), circled and other numeral symbols ("①", "❶"), superscripts and subscripts ("²", "₂"), fraction characters ("½") and CJK numerals ("三"); amounts in a block that doesn't mention money itself, such as a list separated by a blank line from a money label that is neither a heading nor ends with a colon, or bare figures with no money word at all; setext headings (a line underlined with `---` or `===`), which count as ordinary lines; code fences are not recognised, so a `#` line inside a fenced code block counts as a heading and can end a money section early (added after acceptance, from the reviewer's pre-merge pass); "CAD" or "RUB" in lower case or away from a number; currency names not in the lists ("won", "real", "dong" and "mark" are left out because they are common words). Price words over-match on purpose: "a coverage rate of 350 sq ft" and "the amount of paint: 12 litres" lose their numbers, and so does a block after a colon-ended money block. Earlier messages in the conversation are not considered.
  - **Lists:** in money context, list numbering at the start of a line (up to 16 characters of indentation, up to three digits, then `.` or `)` and a space) becomes `1`. Markdown numbers an ordered list from its first item, so the list still renders 1, 2, 3, and no model-chosen number survives. Outside money, lists are untouched.
  - **No note:** the placeholder explains itself, and an appended note would break the JSON that Open WebUI's title and tag requests expect.
  - **Streaming:** text is released as soon as its fate is known. Outside money, a block is held from its first number until the block ends or mentions money. A block held for more than 2,000 characters is treated as money (fail closed). In money context, only a trailing number (up to 64 characters) and a line start that may be list numbering, a blank line or a heading wait for the next delta. Every hold is bounded, so the work is linear. `scrub` runs the same code on the whole answer, so any chunking gives the same text, except that a number longer than 64 characters may be replaced in parts. Tests check every 2- and 3-chunk split of sample texts, character-by-character streams, 4,000 random texts with random chunkings (two block bounds), and 50,000-character inputs. In round 4 a wider fuzz (seven block bounds) found that a heading held past the bound was re-examined from the hold start with a tail that already held that text, so a false "CAD 1" could appear; the guard now examines only text it has not examined yet, and a regression test covers it.
  - **Records:** `llm_calls.response` keeps the model's own text plus `numbers_removed`, and the `chat_completion` log line carries the count, never the numbers.
  - **M5:** replaces this with the plan's check (strip only numbers that don't exactly match the engine output) and adds the engine-rendered estimate block.
- **Not enforced yet:** `max_input_tokens` and `max_tool_iterations` (M5, with the tool loop).

**Dependency:** `anthropic` 2.20.0 (Apache-2.0), the official SDK (plan §6). It pulls `httpx2` (BSD-3-Clause), `jiter` (MIT), `docstring-parser` (MIT), `sniffio` (MIT OR Apache-2.0) and `opentelemetry-api` 1.46.1 (Apache-2.0); we don't configure OpenTelemetry (plan §7.8: no external observability stack in v1). It is not an LLM gateway (ADR-0009).

## Consequences

- Easier: Open WebUI shows real HTTP errors for most failures. Every call can be traced, including abandoned ones. A test drives the real SDK through a mock transport and proves no sampling parameters are sent.
- Harder: the server holds the response until the first token arrives; time to first token is recorded per call (`ttft_ms`). The beta namespace is used even without fallbacks, so SDK beta changes need watching on upgrades. Until M5, the model can't state an amount, and a block that contains a number streams only once it ends or mentions money (2,000 characters at most).
- Follow-up:
  - M5 adds the tool loop inside this endpoint, the input-token budget and the engine-rendered estimate block, and changes the numbers guard to strip only numbers that differ from the engine output.
  - PR E records real Open WebUI requests as contract fixtures.
- How we would know this was wrong: users see "busy" or "unavailable" messages that provider status pages don't explain, or many calls recorded as `cancelled` while users report complete answers.

## Evidence

- Claude API reference (bundled skill), checked 2026-12-11:
  - streaming is recommended to avoid timeouts;
  - the SDK retries by default (`max_retries` 2);
  - catch errors as a most-specific-first chain;
  - `stop_reason: "refusal"` must be checked before reading content;
  - mid-stream fallback keeps the partial text and continues on the same stream.
- Local end-to-end run: curl → Uvicorn → the real SDK → a local stub of the Messages API → PostgreSQL. The provider received only profile values, the fallback beta was sent only for `estimator`, `llm_calls` rows were correct, and a client that hung up early was recorded as `cancelled` with the right request ID.
- 230 tests pass at 100 % coverage with PostgreSQL (127 when this ADR was first written; the rest came with review rounds 1 to 4).
