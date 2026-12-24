# Checking estimate quality

## Replaying three synthetic jobs

From a source checkout run `uv run --locked python -m evals.run`.
The default run needs no database or API key. It feeds scripted replies through
the workspace validator and prices the resulting lines with fixed synthetic
owner inputs. A pass checks that this path still works. It gives no estimate
of live model accuracy.

The runner matches required lines by kind and terms, once per expected item.
Precision measures the fraction of proposed required lines matched. Recall
measures the fraction of expected lines found. Optional items are ignored.
Unknown or duplicate required lines prevent pricing. A missing line can
produce a partial total. Each job must match every expected line with no
extras and reproduce the expected total. Exit codes are 0 for success, 1 for
failed cases and 2 for configuration errors.

CI runs this replay on every pull request and push to `main`, in the same
required job as the tests. A failed case fails the job. The Evals workflow
repeats the offline checks on manual dispatch or when a same-repository pull
request receives the `run-evals` label.

Add `--provider openai` to replay the two-request path with component review.
The tests cover it in CI.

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

## Optional paid run

Use a dedicated key with a spend limit, set in a private local environment.
The runner never reads the application's own provider keys.

| Provider | Key | Requests |
| --- | --- | --- |
| Anthropic (default) | `ANTHROPIC_API_KEY_EVALS` | up to 3 |
| OpenAI | `OPENAI_API_KEY_EVALS` | up to 6 |

```sh
uv run --locked python -m evals.run --live --report ../anthropic.json
```

```sh
uv run --locked python -m evals.run --live --provider openai --model MODEL_ID --report ../openai.json
```

This sends only the built-in synthetic scenarios with the repository profile.
Provider searches can incur charges. There are no automatic retries. Anthropic
uses the profile's model unless `--model` is given. OpenAI has no default, so
name the exact dated model you intend to run. The report also lists the
model that answered. Compare the two before treating a run as a baseline.

OpenAI follows the workspace path. The first request can ask for inventory
and history, and the second reviews fixed component names without web access.
The lookup itself is simulated with names from the same closed vocabulary.
If the second request fails, the first reply is still scored, as the workspace
would show it, but the job does not pass.

A reply that breaks the output rules counts as a failure and the batch goes
on. An unavailable provider or a timeout stops it. Precision and recall use
only scored jobs, so check the scored and attempted counts first. The report
holds counts, versions, prompt fingerprints, rejection reasons, token counts
and timings. It never contains provider text. Token and source counts do not
measure spend or verify source quality. Three jobs are too few to rank models.
Private job files and custom profiles are outside this runner's scope. Never
copy private examples into fixtures.

## Local job history check

Run `uv run --locked pytest --no-cov tests/unit/test_history.py -k synthetic_history_relevance`
to exercise historical ranking without a model or database. Expected missing
items are absent from the query. Unrelated requests must yield no suggestions.
For a private, aggregate check of confirmed pairs see the
[workspace guide](../docs/workspace.md#testing-history-suggestions).
