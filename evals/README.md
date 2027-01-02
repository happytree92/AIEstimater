# Checking estimate quality

## Replaying three synthetic jobs

From a source checkout run `uv run --locked python -m evals.run`.
It needs no database or API key, and sends nothing. Scripted `add_lines` calls go
through the schema that the chat uses for an AI's answer, and the lines are priced
with fixed synthetic owner inputs. A pass checks that this path still works. It
says nothing about how well a live model answers.

The runner matches required lines by kind and terms, once per expected item.
Lines marked "if needed" are ignored. Unknown or duplicate required lines prevent
pricing. A missing line can produce a partial total. Each job must match every
expected line with no extras and reproduce the expected total. The exit code is 0
for success and 1 for a failed job.

CI runs this replay on every pull request and push to `main`, in the same
required job as the tests. A failed case fails the job. The Evals workflow
repeats the offline checks on manual dispatch or when a same-repository pull
request receives the `run-evals` label.

## How the chat reads ordinary messages

`ordinary_messages.json` holds 120 invented messages and the facts in each.
`uv run pytest --no-cov tests/integration/test_reply_score.py` plays them
without an AI and prints how many the app understands and misreads. It fails under
108, and with any misread. An answer such as "yep" accepts hours that the quote
suggests from a past job. It needs the
[test database](../tests/integration/README.md). The assistant in it never picks a
wrong line or quotes the wrong words, so the score says nothing about the
protections against that. They have tests of their own.

`more_messages.json` holds 60 more, about another car, so that the reader isn't
built for the first 120 only. `never` lists mistakes that a careless AI might
make and that the app must refuse. `tests/integration/test_more_messages.py`
plays both, and allows one of those mistakes: "he's coming at 5" taken as hours. The
quote shows the sentence beside the number.

## Local job history check

Run `uv run --locked pytest --no-cov tests/unit/test_history.py -k synthetic_history_relevance`
to exercise historical ranking without a model or database. Expected missing
items are absent from the query. Unrelated requests must yield no suggestions.
For a private, aggregate check of confirmed pairs see the
[workspace guide](../docs/workspace.md#testing-history-suggestions).
