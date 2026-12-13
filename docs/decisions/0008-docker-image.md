# 0008. Docker image: port 8484, pinned base images, PUID/PGID entrypoint, Docker Hub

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
- **Publication**: on a git tag without `-rc` the GitLab CI pushes `nyxkodev/monkarr:<tag>` and `latest` to Docker Hub (variables `DOCKER_HUB_USER`, `DOCKER_HUB_PASSWORD`); an `-rc` tag goes only to the project's GitLab registry as `$CI_REGISTRY_IMAGE/monkarr:<tag>`, without `latest` (predefined job credentials `CI_REGISTRY_USER` / `CI_REGISTRY_PASSWORD`), so Docker Hub only holds final releases. Images are built for `linux/amd64` only, built with `--provenance=false`. nzb-monkey-go is fetched and checked by `scripts/fetch-nzb-monkey.sh`. After the image push, for a tag without `-rc` only, the CI mirrors the source to GitHub (`github.com/nyxko-dev/monkarr`): the tagged commit becomes `main` (forced, so a rewritten history is mirrored as is) and the tag is pushed, authenticated by the personal access token `GITHUB_TOKEN` (CI/CD variable, masked) sent in an HTTP header, never in the URL or the git configuration. The job clones the full history (`GIT_DEPTH: 0`), which GitHub needs. Then, still for a tag without `-rc` only, the Docker Hub overview of `nyxkodev/monkarr` is replaced with `README.md` through the Docker Hub API (login with `DOCKER_HUB_USER` / `DOCKER_HUB_PASSWORD`, then `PATCH` of `full_description`), so the README stays the single source of the presentation; its images and links are absolute URLs, which Docker Hub needs. The image declares `org.opencontainers.image.source` (the GitHub page) and `org.opencontainers.image.licenses` (`MIT`).

## Consequence

The image is about 466 MB (Tesseract and its language data make up most of it). Updating a base image means updating its digest in the `Dockerfile` (procedure in `docs/architecture.md`). The container briefly runs as root at startup, before any network listener. `DOCKER_HUB_PASSWORD` should be an access token stored as a masked CI/CD variable, with the Read, Write, Delete scope: Docker Hub refuses a description update with a narrower token. ARM hosts can build the image locally (`fetch-nzb-monkey.sh arm64`, `docs/operations.md`). Checked by `scripts/test-image.sh`.
