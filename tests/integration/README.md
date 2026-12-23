# Integration tests

Tests that need a real PostgreSQL. They use synthetic data only.

Set `ESTIMATOR_TEST_DATABASE_URL` to a **disposable** database. The tests drop and recreate its `public` schema. Without the variable these tests are skipped locally; in CI (`CI` set) a missing database is a failure.

Covered so far: the Alembic round trip, model and migration agreement, the `llm_calls` recorder, the readiness checks, `/readyz` with a real database, and the reply score (`test_reply_score.py`), which prints how many ordinary messages the chat understands.
