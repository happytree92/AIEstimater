#!/usr/bin/env bash
# Install from a trusted checkout. Preserve unrelated hooks.
set -euo pipefail
hooks=$(git rev-parse --git-path hooks)
if [[ -e "$hooks/pre-push" && ! -e "$hooks/privacy.py" ]]; then
  echo 'Existing pre-push hook. Integrate it manually before installation.' >&2
  exit 1
fi
uv run --locked pre-commit install --install-hooks
# Reuse the same pinned scanner as the pre-commit hook, compiled for this host.
uv run --locked pre-commit run --hook-stage manual install-push-scanner --all-files
install -m 644 scripts/privacy.py "$hooks/privacy.py"
install -m 755 scripts/pre-push "$hooks/pre-push"
