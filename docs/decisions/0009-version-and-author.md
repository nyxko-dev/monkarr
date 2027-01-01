# 0009. Version and author from the manifests, version from the git tag

## Context

The version of a tagged build must be set wherever it matters and visible in the UI, in an "About" dialog, with the author. Images are only built by the CI on tags; local builds have no tag.

## Decision

- Both manifests declare the author (`authors = [{ name = "nyxko-dev" }]` in `api/pyproject.toml`, `"author": "nyxko-dev"` in `web/package.json`), the MIT license (`license = "MIT"`, `"license": "MIT"`; full text in `LICENSE`, copyright nyxko-dev) and, in the repository, the placeholder version `0.0.0-dev`, shown as `dev`.
- **The git tag is the single source of the version**: on a tag build the release workflow runs `scripts/set-version.sh "$GITHUB_REF_NAME"` before the image build. It drops a leading `v`, checks the tag-like pattern `^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$` and replaces the single version line of each manifest (POSIX `sh` + `sed`); an invalid tag or a missing line fails the job and writes nothing.
- The image ships `api/pyproject.toml` as `/app/pyproject.toml`. The backend reads it at startup (`app/version.py::read_project_info`): `0.0.0-dev` or a missing file gives `dev`; any other version must be tag-like, and an unreadable file or a malformed version stops the startup with a clear message. The authors' names (comma-separated) become `author`, null when none. `MONKARR_PYPROJECT` overrides the path (tests).
- The nzb-monkey-go version comes from `MONKARR_NZBMONKEY_VERSION`, set in the `Dockerfile`.
- `GET /api/about` (authenticated) answers `{version, author, nzb_monkey_go_version}`. The "About" dialog fetches it when it opens: no version is baked into the static export, so the UI always shows the version of the running backend.

## Consequence

A local build shows `dev`. The version is not visible before login. `package-lock.json` keeps the placeholder (the CI does not rewrite it; `npm ci` does not check the root version).
