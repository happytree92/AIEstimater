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

## Optional paid run

Set the dedicated `ANTHROPIC_API_KEY_EVALS` in a private local environment
and run `uv run --locked python -m evals.run --live`. This sends only built-in
synthetic scenarios with the repository profile. Provider searches can incur
charges. The batch makes up to three requests with SDK retries disabled
and stops on a rejected or unavailable request. Check the scored and attempted counts
before interpreting a partial run. Precision and recall use only scored jobs.
Rejections count toward failures and attempts. Token counts and source counts do not
measure spend or verify source quality. Private job files and custom profiles
are outside this runner's scope. Never copy private examples into fixtures.

## Local job history check

Run `uv run --locked pytest --no-cov tests/unit/test_history.py -k synthetic_history_relevance`
to exercise historical ranking without a model or database. Expected missing
items are absent from the query. Unrelated requests must yield no suggestions.
For a private, aggregate check of confirmed pairs see the
[workspace guide](../docs/workspace.md#testing-history-suggestions).
