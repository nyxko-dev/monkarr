# syntax=docker/dockerfile:1
# Single image: Next.js static export built with Node 26, served by FastAPI on Python 3.15.
# Base images are pinned by digest (see docs/architecture.md "Updating base image digests").
ARG NODE_IMAGE=node:26-alpine@sha256:86e5f875d14818ce8131f24a3e8936c20694140045b8f03b645e60534852424e
ARG PYTHON_IMAGE=python:3.15-slim@sha256:41ffdbb4535cfbbf0217721cee1e491b961b3e72f2bd53b5504317a11f3ad381

FROM ${NODE_IMAGE} AS frontend-build
WORKDIR /build/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ${PYTHON_IMAGE} AS runtime
ARG NZBMONKEY_VERSION
ARG NZBMONKEY_SHA256
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MONKARR_DATA_DIR=/data \
    MONKARR_TMP_DIR=/tmp \
    MONKARR_STATIC_DIR=/app/static \
    MONKARR_NZBMONKEY_BIN=/usr/local/bin/nzb-monkey-go \
    MONKARR_NZBMONKEY_VERSION=${NZBMONKEY_VERSION}
LABEL org.opencontainers.image.title="Monkarr" \
      org.opencontainers.image.source="https://github.com/nyxko-dev/monkarr" \
      org.opencontainers.image.licenses="MIT" \
      nzbmonkey.version="${NZBMONKEY_VERSION}"
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 monkarr \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin monkarr \
    && mkdir -p /data \
    && chown 10001:10001 /data \
    && chmod 0700 /data
COPY api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore -r /app/requirements.txt
COPY vendor/nzb-monkey-go /usr/local/bin/nzb-monkey-go
RUN test -n "$NZBMONKEY_VERSION" \
    && test -n "$NZBMONKEY_SHA256" \
    && echo "$NZBMONKEY_SHA256  /usr/local/bin/nzb-monkey-go" | sha256sum -c - \
    && chmod 0755 /usr/local/bin/nzb-monkey-go
COPY api/app /app/app
# Version and author of the About dialog (the CI writes the git tag into it, ADR 0009).
COPY api/pyproject.toml /app/pyproject.toml
COPY --from=frontend-build /build/web/out /app/static
COPY --chmod=0755 docker/entrypoint.sh /usr/local/bin/monkarr-entrypoint
# No USER: the entrypoint starts as root only to give /data to PUID:PGID (default
# 10001:10001), then drops to that user with no capabilities (docs/decisions/0011).
ENV PUID=10001 \
    PGID=10001
EXPOSE 8484
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8484/healthz', timeout=3)"]
ENTRYPOINT ["/usr/local/bin/monkarr-entrypoint"]
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8484", \
     "--workers", "1", "--no-access-log", "--timeout-graceful-shutdown", "10"]
