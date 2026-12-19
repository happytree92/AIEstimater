# Estimator image: one image for every process mode (DEVELOPER_PLAN §5.1, ADR-0023).
# MODE=api (default), migrate or worker selects the process (scripts/entrypoint.sh).
# Base images are pinned by digest (DEVELOPER_PLAN §2.3); Renovate bumps them.

FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.15.3-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS build
# BuildKit mounts keep the source tree, build tools and download cache out of layers.
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=bind,target=/src \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=buildca,target=/etc/ssl/certs/ca-certificates.crt \
    cd /src && UV_SYSTEM_CERTS=true UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3 \
    UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --locked --no-dev --no-editable

FROM python:3.15.3-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS runtime
# Remove this targeted security update once the pinned base includes CVE-2026-150246 fixes.
RUN --mount=type=secret,id=buildca,mode=0444,target=/etc/ssl/certs/ca-certificates.crt \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    apt-get update --error-on=any && \
    apt-get install -y --no-install-recommends --only-upgrade \
        login.defs=1:4.17.5-0+deb13u1 passwd=1:4.17.5-0+deb13u1 && \
    rm -rf /var/lib/apt/lists/*
# The runtime user must be able to read config even after a restrictive checkout.
RUN --mount=type=bind,from=build,source=/opt/venv,target=/venv \
    --mount=type=bind,target=/src \
    useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin estimator && \
    cp -a /venv /opt/venv && mkdir /app && cp -r /src/profiles /src/prompts /app/ && \
    chmod -R a+rX /app && install -m 755 /src/scripts/entrypoint.sh /usr/local/bin/estimator-entrypoint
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
