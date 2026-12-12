# Contract tests

Replays of **recorded Open WebUI requests** against the API (DEVELOPER_PLAN §7.1, ADR-0023). They prove that what Open WebUI actually sends is accepted, that the server ignores the client's prompt and parameters, and that background tasks go to `estimator-tasks`.

- `fixtures/*.json`: one request each (method, path, redacted headers, body).
- `fixtures/meta.json`: the Open WebUI version the fixtures came from. A test fails if `compose.yaml` pins a different version.

## Re-recording (required on every Open WebUI upgrade)

Use synthetic text only. Never record real conversations.

1. Start the stack with the recording overlay. It needs a working `.env`, including a real `ANTHROPIC_API_KEY`:

   ```bash
   docker compose -f compose.yaml -f compose.record.yaml up --build -d
   ```

   If the fixtures directory isn't writable by uid 10001, prefix the command with `RECORD_UID=$(id -u)`.

2. Delete the old fixtures (keep `meta.json`):

   ```bash
   find tests/contract/fixtures -name '*.json' ! -name meta.json -delete
   ```

3. Generate the traffic. This creates a local admin account `dev-admin@example.com` with the throwaway password you give, then sends a streamed chat, a plain chat, and title, tags and follow-up requests:

   ```bash
   RECORD_PASSWORD=choose-a-throwaway-password python3 scripts/record_openwebui_requests.py drive
   ```

4. Ask Open WebUI for its model list once (open the UI, or `GET /api/models` with the admin token) so a `/v1/models` request is recorded too.
5. Rename the files to `models.json`, `chat.json`, `chat-stream.json`, `task-title.json`, `task-tags.json` and `task-follow-ups.json`, and update `meta.json`.
6. Review every file: no real names, emails, keys or content. Then run `uv run pytest tests/contract`.
7. Stop the stack:

   ```bash
   docker compose -f compose.yaml -f compose.record.yaml down
   ```

## Limitation

These requests come through Open WebUI's HTTP API, not a browser. A browser chat can also carry a chat ID header and, if built-in tools were enabled, `tools`. Record from a real browser session when one is available, and add those fixtures alongside these.
