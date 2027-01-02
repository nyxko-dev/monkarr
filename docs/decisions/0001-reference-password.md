# 0001. Reference password: optional, stored encrypted with its entry

## Context

The extraction password of a release is needed by the download client: NZBGet takes it as `*unpack:password` and SABnzbd as `password` when the NZB is sent (ADR 0013, 0021). The direct search never uses it to find a post; it only writes it in the `password` meta of the NZB (ADR 0002). Some releases have no password.

Searches run later, in a queue that survives restarts (ADR 0013), so the password must be kept until the entry is sent and purged.

## Decision

- The reference password is **optional**: absent, `null` or empty means no password. A non-empty value is never trimmed; a value of spaces only is refused.
- It is never put on a command line and never logged: it is held in memory for the duration of a run, never returned by the API or put in an error, and every occurrence of it in a log line is masked before storage. Without a password there is no `password` meta in the NZB, the redactor never receives an empty secret, and the NZBGet `append` call sends an empty post-processing parameters object.
- It is **stored encrypted** (Fernet, `MONKARR_SECRET_KEY`) with its queue entry, manual or RSS, until the entry is purged (ADR 0004, 0013). It is never shown again by the API.

## Consequence

A copy of the database without the key does not reveal the passwords. No other process can read the password from a process list, since the search runs inside the application.
