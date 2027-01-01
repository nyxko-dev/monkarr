# 0021. Read-only malicious-code audit before every nzb-monkey-go upgrade

## Context

Monkarr hands nzb-monkey-go the Usenet user name and password (in its configuration) and the reference password (`--password`), and runs the binary published by the upstream project, built by its own GitHub workflow. nzb-monkey-go and its `github.com/Tensai75/` modules (nntp, nntpPool, nzbparser, subjectparser, nntpFastDirectSearch, the fslock fork) open the network connections and handle those credentials. The SHA-256 pinned in `docker-compose.yml` and `scripts/fetch-nzb-monkey.sh` only proves that the release run is the one chosen, and the module checksums of its `go.sum` only protect a version already published: neither says anything about what a new release does. A new release could export the credentials or contact another host without any checksum noticing.

## Decision

1. **Every change of the pinned version goes through two phases**, described in `docs/domain/workflows.md` ("Upgrading nzb-monkey-go").
2. **Phase 1 is a read-only audit for malicious code**: nzb-monkey-go, every Tensai75 module and every new transitive dependency are checked from public sources only (raw GitHub files and diffs, the Go checksum database and module proxy, pkg.go.dev, the vulnerability databases, the GitHub release API): inventory, `go.sum` integrity, full code diff, malicious patterns, the flow of the credentials Monkarr hands over, transitive dependencies, provenance, known vulnerabilities. Nothing is cloned, built, run or changed; what cannot be read is reported as not verified.
3. **The audit ends with a report and a stop**: one row and one verdict per module (OK, to review, blocking, not verified), citations for every finding, and a recommendation. The user decides; a blocking finding means no upgrade.
4. **Phase 2 is the upgrade itself**, only once the user approved the report: download and checksum the release outside the project, run the binary only in the isolation of ADR 0002 to check its options, then update the pinned version and run the checks.
5. **Allowed credential sinks**: AUTHINFO to the configured NNTP host, the reference password in the NZB written to `nzbsavepath`, and the "Arguments provided" output Monkarr redacts (ADR 0002). Anything else is blocking.

## Consequence

- An upgrade costs a review before any change, and it is the first step of every upgrade request.
- Parts that cannot be read (truncated diff, unreachable URL, anonymous GitHub API rate limit) stay explicit as "not verified" in the report.
- A clean audit lowers the risk but does not prove the absence of malicious code: the published binary comes from the upstream build, so a compromised workflow or build machine would not show in the source diff; the audit reads the workflow, not the build itself.
- Running the binary in phase 2 only checks its behaviour against an unreachable server; it is not a malware test.
