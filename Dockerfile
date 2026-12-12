# Estimator image: one image for every process mode (DEVELOPER_PLAN §5.1, ADR-0023).
# MODE=api (default), migrate or worker selects the process (scripts/entrypoint.sh).
# Base images are pinned by digest (DEVELOPER_PLAN §2.3); Renovate bumps them.

FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.15.3-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# Dependencies first, so a code change doesn't rebuild this layer.
COPY pyproject.toml uv.lock README.md LICENSE.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15.3-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS runtime
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin estimator
COPY --from=build /opt/venv /opt/venv
# Generic example profiles and prompts. Production mounts the deploy repo's config/
# and points ESTIMATOR_CONFIG_DIR at it (ADR-0002).
COPY profiles /app/profiles
COPY prompts /app/prompts
COPY --chmod=0755 scripts/entrypoint.sh /usr/local/bin/estimator-entrypoint
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ESTIMATOR_CONFIG_DIR=/app \
    MODE=api
WORKDIR /app
USER 10001
EXPOSE 8000
# The health check fits MODE=api; one-shot modes (migrate) turn it off in Compose.
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status != 200)"]
ENTRYPOINT ["estimator-entrypoint"]
CMD []
