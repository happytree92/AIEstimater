#!/bin/sh
# Entrypoint of the estimator image: one image, three process modes (DEVELOPER_PLAN §5.1).
#
#   MODE=api      the OpenAI-compatible API on port 8000 (the default)
#   MODE=migrate  apply database migrations once, then exit
#   MODE=worker   background jobs (arrives with the job queue in M4)
#
# Arguments, if any, run instead of the mode: `docker run <image> python -c ...`.
set -eu

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

case "${MODE:-api}" in
    api)
        exec uvicorn estimator.api.app:create_app --factory \
            --host 0.0.0.0 --port 8000
        ;;
    migrate)
        exec python -m estimator.db.migrate upgrade head
        ;;
    worker)
        echo "MODE=worker is not available yet: the job queue arrives in M4 (ADR-0013)." >&2
        exit 64
        ;;
    *)
        echo "Unknown MODE '${MODE}'. Use api, migrate or worker." >&2
        exit 64
        ;;
esac
