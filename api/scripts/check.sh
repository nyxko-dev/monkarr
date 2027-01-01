#!/bin/sh
# Runs lint, format check, type check and tests in python:3.15-slim, with Tesseract
# installed so that the OCR integration test runs. Usage: api/scripts/check.sh
set -eu
API_DIR="$(cd "$(dirname "$0")/.." && pwd)"
exec docker run --rm -v "$API_DIR":/src -w /src python:3.15-slim sh -c '
  set -eu
  apt-get update -qq >/dev/null
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng >/dev/null
  export PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
  pip install -q -r requirements-dev.txt
  ruff check . --no-cache && ruff format --check . --no-cache && mypy app tests --cache-dir=/tmp/mypy \
    && pytest -p no:cacheprovider
'
