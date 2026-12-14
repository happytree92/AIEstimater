# Evals

The eval harness and a **synthetic** golden set (DEVELOPER_PLAN §7.9, ADR-0014). Built in M6.

The Owner's private golden set, built from real approved jobs, never enters this repository.

## Local job history check

Run `uv run --locked pytest --no-cov tests/unit/test_history.py -k synthetic_history_relevance`
to reproduce the synthetic omission regression checks. They exercise the
workspace ranking code against previously confirmed jobs without a model
or database. The inputs exclude the expected missing items. Unrelated
requests must yield no suggestions. This does not score provider responses,
pricing or latency. The broader ADR-0014 evaluation remains pending.
