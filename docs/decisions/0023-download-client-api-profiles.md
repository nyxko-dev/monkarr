# 0023. Download client API profiles

## Context

Monkarr talks to NZBGet and SABnzbd through their APIs (ADR 0021). A new major version of a client may rename a method, change a reply or drop a field, and Monkarr would then fail silently. Both clients report their version through their API, and the connection tests already read it.

## Decision

1. **One API profile per API** Monkarr knows, covering one major version (labelled `26.x`) or a range of consecutive major versions with the same API (labelled `24.x–26.x`), with the exact versions that were tested: NZBGet 26.x (tested 26.3) and SABnzbd 5.x (tested 5.2.1). Each profile points to one implementation of the `DownloadClient` interface.
2. **The version is detected automatically.** Monkarr reads the version in the connection test and, when it is not known, before a send or a follow-up. It keeps it in memory for an hour.
   - The read is short and never blocks a send.
   - A changed host, port, SSL or URL base forgets it.
3. **Automatic choice** (`api_profile: auto`, the default) takes the profile of the reported major version.
   - A version that was not tested, a major version no profile covers (the profile whose range is nearest is used) and a version that cannot be read (the newest profile is used) are never refused.
   - They are warned about, in the test result and in the entry log of a send.
4. **A profile can be forced** in "Client version", for when the detection fails. A forced profile that does not match the version read is warned about.
5. **Choosing a client in Settings > Download client makes it active at once.** There is no separate "Use this client" button; a warning shows while the active client is not configured.

## Consequence

- Supporting a new version is local. A tested version is one line, and so is a new major version with the same API (the end of a range). A changed API is a new profile and its implementation, mapped in one registry (mirrored in the web), without touching the worker, the monitor or the routes (workflow "Supporting a new download client version").
- One extra `version` call per client and per hour, or after each change of its address.
- The settings of a client can no longer be prepared before it becomes active: it becomes active first, with a warning until it is configured.
