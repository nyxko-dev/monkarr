# 0001. Reference password: optional, passed as an argument, stored encrypted with its entry

## Context

nzb-monkey-go v0.3.3 only receives the extraction password through the `--password` option (or the `p` parameter of an NZBLNK URI, also an argument). There is no configuration key, no reading from standard input or from an environment variable, and an argument is visible in `/proc/<pid>/cmdline` during the run. The option is optional (`arg:"-p,--password"`, usage `[--password PASSWORD]`): the binary only uses the value when it is non-empty (it then logs a `Password:` line, writes the NZB `<meta type="password">` and sets NZBGet's `*unpack:password`; verified in `arguments.go`, `main.go`, `target_nzbget.go`). Direct search never reads it. Some releases have no password.

Searches run later, in a queue that survives restarts (ADR 0013), and NZBGet needs the password as `*unpack:password` when the NZB is sent.

## Decision

- The reference password is **optional**: absent, `null` or empty means no password. A non-empty value is never trimmed; a value of spaces only is refused.
- It is passed as `--password` (no other input exists), with these protections:
  - dedicated container with its own PID namespace, non-root user, `no-new-privileges`, no capability left once started (ADR 0008);
  - argument list without a shell, never logged, never returned by the API or put in an error; every occurrence of the password in the binary's output is masked before storage;
  - without a password: no `--password` argument, the redactor never receives an empty secret, and the NZBGet `append` call sends an empty post-processing parameters object.
- It is **stored encrypted** (Fernet, `MONKARR_SECRET_KEY`) with its queue entry, manual or RSS, until the entry is purged (ADR 0004, 0013). It is never shown again by the API.

## Consequence

A process in the same container could read the password during a run; the container only runs Monkarr, so this residual risk is accepted, to be reassessed if a version of the binary offers a safer input. A copy of the database without the key does not reveal the passwords.
