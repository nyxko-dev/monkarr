# 0008. Docker image: port 8484, pinned base images, PUID/PGID entrypoint, GitHub container registry

## Context

Monkarr ships as one image that bundles the backend, the static UI, Tesseract and nzb-monkey-go, run with hardened compose settings. A host `data/` directory may belong to any user, and self-hosters expect linuxserver-style `PUID`, `PGID` and `TZ` variables.

## Decision

- The application listens on **8484** in the container and is published on `127.0.0.1:8484`; `EXPOSE`, the healthchecks and the uvicorn command use it.
- Base images are referenced by **tag and manifest-list digest** in two build args, `NODE_IMAGE` and `PYTHON_IMAGE` (`node:26-alpine@sha256:…`, `python:3.15-slim@sha256:…`): a version change comes with its digest.
- Node 26 **Alpine** for the build stage: the Next.js/Tailwind native dependencies (SWC, lightningcss) have musl builds.
- uvicorn is started through the app factory with `--workers 1 --no-access-log --timeout-graceful-shutdown 10`.
- **Entrypoint** (`docker/entrypoint.sh`): starts as root, validates `PUID`/`PGID` (numeric, never `0`, default `10001`), `chown -R` the data directory, then `exec setpriv --reuid --regid --clear-groups --inh-caps=-all --no-new-privs`: the application runs as `PUID:PGID` with empty capability sets. Started non-root (`user:`), it runs the application unchanged. The compose file keeps `cap_drop: ALL` and adds only `CHOWN`, `DAC_READ_SEARCH`, `SETUID`, `SETGID`, used before the drop.
- `TZ` sets the time zone of the logs only; searches stay in UTC (R4.5).
- Storage I/O errors name the file and the system reason, with a PUID/PGID hint on permission errors.
- **Publication** (`.github/workflows/release.yml`): the source code lives on GitHub (`github.com/nyxko-dev/monkarr`) and a pushed git tag starts the workflow. It writes the tag into the manifests (`scripts/set-version.sh`), fetches and checks nzb-monkey-go (`scripts/fetch-nzb-monkey.sh`), then builds the image for `linux/amd64` only, without provenance attestation, and pushes it to the GitHub container registry as `ghcr.io/nyxko-dev/monkarr:<tag>`, plus `latest` for a tag without `-rc`; it logs in with the workflow's own `GITHUB_TOKEN` (`packages: write`), no other secret. For a tag without `-rc`, the workflow first checks that `CHANGELOG.md` has a non-empty section for the tag (`scripts/changelog-section.sh`, so nothing is published without release notes), and after the image push it creates (or, when run again, updates) the GitHub release named after the tag, whose notes are that section. An `-rc` tag gets an image but neither `latest` nor a release. The image declares `org.opencontainers.image.source` (the GitHub page), `version`, `revision` and `licenses` (`MIT`); the README's images and links are absolute URLs.

## Consequence

The image is about 466 MB (Tesseract and its language data make up most of it). Updating a base image means updating its digest in the `Dockerfile` (procedure in `docs/architecture.md`). The container briefly runs as root at startup, before any network listener. A release needs its CHANGELOG section in the tagged commit. The package inherits the visibility of the repository only once it is made public in the GitHub package settings. ARM hosts can build the image locally (`fetch-nzb-monkey.sh arm64`, `docs/operations.md`). Checked by `scripts/test-image.sh`.
