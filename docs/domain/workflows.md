# Workflows

## Launching a search

1. The user authenticates (see "Login and session lifecycle").
2. They paste a screenshot (local Tesseract OCR `fra`+`eng`), paste a forum text, drop an NZB file, or choose "Type the fields by hand". An NZB file follows "Adding an NZB file" below.
3. The common parser (`app/parser.py`) pre-fills the form: NZBLNK first, otherwise the saved forum labels (R3.12); the saved exclusions then clean the subject, release, title, groups and category (R3.14, R3.15). Unresolved values are flagged by warnings. The raw OCR text is displayed alongside, never persisted. Step ② becomes current in the stepper (① shows a check and a summary), the blocks to fix or check first (R13.11).
4. The user corrects if needed and enters the **reference password** if the release has one (optional; prefilled only from an NZBLNK `p` or the forum password label, to be proofread; without one nothing password-related is passed on).
5. "Add to queue" posts the request to the queue (`POST /api/queue`): the server validates it, refuses it before storing anything if the post date is in the future or Usenet / the active download client is not configured, and stores a `queued` manual entry (reference password encrypted). The browser opens the Queue page on that entry; step 1 is cleared. The optional "Jump the queue" switch makes it go before the other waiting entries.
6. The queue worker searches the entry (nzb-monkey-go, direct search only) and, when it found the NZB, sends it at once to the active download client (NZBGet or SABnzbd, ADR 0022) in the chosen category: nothing is reviewed or confirmed. The redacted log is kept with the entry and shown live on the Queue page.

Steps 5 and 6 are detailed in "Queue entry lifecycle".

## Adding an NZB file (ADR 0018)

1. The user drops an `.nzb` file on the paste zone or chooses it with the file picker (at most 16 MiB; an empty file or another kind of file is refused in the browser).
2. The browser sends it in base64 to `POST /api/nzb/inspect`: the server validates it with the hardened NZB parser and answers the prefilled release, password, category and destination (the NZB metas, else the file name, else a guess on the name), the summary and the warnings; nothing is stored. A SHA-256 already known to the queue adds a duplicate warning with a link to that entry.
3. Step ② "NZB file details" becomes current (① shows the file name), with only the release, the destination, the password and "Jump the queue"; the side panel shows the summary.
4. "Add to queue" posts the NZB and the checked fields to `POST /api/queue/nzb`: refused before storing anything if the NZB is invalid or the active download client is not configured (Usenet is not needed); otherwise a `queued` entry of source `nzb` holds the NZB and the password, both encrypted. The browser opens the Queue page on that entry and resets the page.
5. The worker sends the NZB to the active download client without any search (`queued` → `sending` → `sent_to_client`); the download is then followed like any sent entry.

## Queue entry lifecycle (manual and RSS, ADR 0013)

```
manual: launch ──────────────────────┐
RSS:    indexed ──Sonarr/Radarr grab─┴──> queued ──> searching ──> sending ──> sent_to_client
NZB file: add ──────────────────────────> queued ────────────────> sending
                                            │            │            │
                                            │            └──failure───┴──> error ──retry──> queued
                                            └──cancel (queued, searching, sending)──> cancelled ──retry──> queued
sent_to_client, download not over ──stop (its client deletes it)──> cancelled
sent_to_client deleted by NZBGet as a duplicate (NZBGet only) ──force download──> queued (next send: duplicate check off)
```

1. **Add to queue** (manual): `POST /api/queue`; 422 for invalid fields, 400 for a future post date, 409 when Usenet or the active download client is not configured (nothing is stored). Otherwise the entry is `queued` at attempt 1, with its priority flag.
2. **Order**: the worker, the only starter of runs, takes the `queued` entry with the highest priority, then the oldest, then the lowest id. A priority entry goes right after the entry in progress, which is never interrupted.
3. **Preparation**: the worker builds the search from the entry (a manual entry: its stored fields and decrypted password; an RSS item: R16.2), checks the Usenet configuration (refused with `usenet_not_configured` otherwise), creates the 0700 temporary directory with its 0700 `nzb/` sub-directory and the 0600 `config.txt`.
4. **Execution** (`searching`): the binary is launched; each output line is sanitized (R7.1) then appended to the entry's log (R17.2). On a retry the log first gets the separator `--- attempt N ---`.
5. **End**: on exit code 0 the single NZB file is read in memory, deleted and validated; the entry becomes `sending`, the NZB is sent to the active download client (NZBGet `append` with `*unpack:password`, SABnzbd `addfile` with `password`, when there is a password) and, once the client confirmed with an id, the entry is `sent_to_client` with that client and id; it stays with that client even if the active one changes. Anything else ends in `error` with a code (R16.4) and a fixed last log line. The run directory is deleted in every case.
6. **Cancel / Stop** (ADR 0020): a `queued`, `searching` or `sending` entry becomes `cancelled`; the search of a `searching` entry is stopped; if the client still accepts the NZB of a `sending` entry, the worker deletes it there at once. A sent entry whose download is not over offers "Stop": Monkarr reads its phase in the entry's client, which deletes the download (NZBGet `GroupDelete`, `PostDelete` for a post-processing job; SABnzbd queue delete with its files, `cancel_pp` for a post-processing job), then the entry is `cancelled`, its details still showing the download where it stopped. Client unreachable: nothing changes (502). A finished download cannot be stopped.
7. **Retry**: `error` or `cancelled` → `queued` with one more attempt and the same priority; the previous log lines are kept. A stopped download is searched and sent again.
8. **Restart**: entries found `searching` or `sending` go back to `queued` and start over (a send the client accepted just before a crash may be repeated: the client's duplicate check applies).
9. **Removal and history**: **Remove** (after a confirmation) hides a finished entry; finished manual and NZB file entries (and their logs) are deleted after the history duration of Settings > Queue (default 30 days, R18); the finished entries of a feed, and its `indexed` items no longer seen in it, after the retention of the feed ("Keep entries (days)", default 30, 0 = never, R18.4).
10. **Clear finished**: `POST /api/queue/clear` hides every `error`, `cancelled` and settled `sent_to_client` entry; queued, searching, sending and still downloading entries stay (R20.9).
11. **Forced download** (ADR 0019): a sent entry NZBGet deleted as a duplicate (`DELETED/COPY`, `DELETED/DUPE`, `DELETED/GOOD`) can be queued again with "Force download": one more attempt, searched again (an NZB file entry sends its stored NZB again), then appended with NZBGet's duplicate check off (`FORCE`). It stays forced until it is sent. A SABnzbd entry is never forced: SABnzbd cannot bypass its duplicate check.
12. **Steps shown**: queued, searching, sending, downloading (sent, the client not finished), done; an error or cancellation stops at its step (R17.1). An NZB file entry has no searching step.

## Download after sending

```
sent ──> queued ──> downloading ──> post_processing ──> completed | warning | failed
            └──> paused ──> downloading          deleted (removed in the client) at any point
not in the queue nor in the history ──> gone (last known state kept)
```

1. **Start**: a successful send records the client and its id on the entry. From then on the server's download monitor reads that client every 15 s (browser open or not) and stores the phase and a snapshot of the progress on the entry (R20); the Queue page also reads `GET /api/queue/{id}/download` while an entry is expanded.
2. **Where to look**: the server reads the client's queue first, then its history (SABnzbd: filtered by the `nzo_id`). In the queue the NZB is `queued`, `paused`, `downloading` (with percent, global speed, ETA) or `post_processing` (par repair, unpack, move, scripts: `post_stage` and its progress). In the history the final status decides `completed`, `warning` (e.g. wrong password, damaged but repairable), `failed` or `deleted`; SABnzbd's history also holds its post-processing (`Verifying`, `Repairing`, `Extracting`…) and ends `Completed` or `Failed`.
3. **Messages**: the warnings and errors of the NZB's NZBGet log, or SABnzbd's labels, stage lines and failure message (last 50), are returned with the progress, so the user sees why a download warned or failed. SABnzbd gives no health (estimated from the missing data) and no stage progress.
4. **Cost**: the answer is cached 1 s per entry; the UI stops polling once the phase is final. If the client cannot be read the route answers 502 with a diagnostic and the UI may retry; the download itself is unaffected.
5. **Settled**: a final phase (`completed`, `warning`, `failed`, `deleted`) ends the follow-up. If the client no longer knows the NZB (Sonarr/Radarr "Remove completed" cleaned its history), the entry is settled as **gone**: it keeps its last phase and snapshot, shown as "No longer in NZBGet" (or SABnzbd); a client that cannot be read is retried and changes nothing. Entries sent more than 7 days ago are no longer followed.
6. **End**: the stored state stays readable as long as the entry is kept (history duration, R18); the route answers the snapshot with `saved: true` when the client forgot the NZB; an entry that was not sent is a 404 `download_not_found`. **Clear finished** hides the settled entries at once (R20.9).

## Saving the settings

1. Read the encrypted file (default values if it does not exist).
2. Apply the update: absent fields unchanged; absent or `None` secret kept, provided value replaced, `clear_password` deleted.
3. Full validation, then atomic write (0600 temporary file, `os.replace`).
4. The API never returns a secret: only `configured`.

## Login and session lifecycle

1. **First start**: the administrator password comes from `MONKARR_ADMIN_PASSWORD`, is hashed (Argon2id) and stored in the encrypted store. From then on the environment variable is ignored.
2. **Login** (`POST /api/auth/login`): the Origin is checked, the per-IP and global throttle is consulted (429 if exceeded), then one hash verification is performed whatever the user name. On failure: fixed pause and a generic 401. On success: the replaced session (if any) is destroyed, a new session is created, the cookie is set, and the response carries the CSRF token.
3. **Use**: the frontend reads `GET /api/auth/session` at load time (also to recover the CSRF token after a page reload) and sends `X-CSRF-Token` on every POST/PUT/PATCH/DELETE. Each authenticated request refreshes the idle timer.
4. **End of the session**: logout, 24 h without activity, 24 h after login (closing the browser does not end it), a server restart, or a password change made from another session. The next request gets 401 and the frontend goes back to the login page.
5. **Password change**: the current password is verified (throttled like a login), the new one is checked (R10.6), the hash is replaced in the store, this session gets a new token and CSRF token, every other session is destroyed.

```
anonymous ──login──> authenticated ──idle 24 h / absolute 24 h / logout──> anonymous
                          │
                          └── password change: new token (same session), other sessions destroyed
```

## Connection tests (Settings)

1. The user saves the settings first: the tests use the **saved** values (a modified, unsaved form is not tested).
2. **Usenet**: TCP, TLS with certificate and host name verification (when SSL is on), greeting, `AUTHINFO`, `QUIT`. The result is a fixed diagnostic: `502` is shown as "too many connections" (close other clients or lower the connection count), a failed certificate as a certificate problem.
3. **NZBGet**: JSON-RPC `version` with the configured credentials; the result is a fixed diagnostic and, on success, the NZBGet version.
4. **SABnzbd**: `version`, then `get_cats`, which only answers with the full API key (HTTP 403 otherwise); the result is a fixed diagnostic and, on success, the SABnzbd version.
5. No test returns server text, response bodies or credentials; both end by themselves after a timeout.
6. **Client version** (NZBGet and SABnzbd, ADR 0024): the version read is kept for the sends and the follow-up; the result names the API profile used and warns when the version was not tested, has no profile of its own, could not be read, or does not match the profile chosen by hand.

## Supporting a new download client version (ADR 0024)

1. A new version that works: add it to the `tested` versions of its profile (`api/app/client_profiles.py`, mirrored in `web/lib/settings/client-profiles.ts`); a new major version with the same API also moves the end of the profile's range (`last_major`, `lastMajor`), which turns a single-major profile into a range.
2. A major version whose API changed: add a profile id and its `ApiProfile`, write the client implementation of the `DownloadClient` interface for it, map the id in `download_clients.CLIENT_FACTORIES`, and mirror the id and label in the web profiles. The worker, the monitor and the routes do not change.
3. Until then, Monkarr keeps using the nearest profile and warns (Settings test result and entry logs); the user can force a profile in "Client version".

## Search in the UI (`/grab`)

1. **Source** (step ①, current first): Ctrl+V anywhere on the page (outside a field), the paste zone (paste, or drop an image or an NZB file), a file input (image or NZB) or the text area; or "Type the fields by hand", which opens step ② empty. Once a source is read, the stepper moves to step ② (① keeps a check and a summary); a click on a step of the stepper shows it again (R13.7). Non-blank clipboard text goes to `POST /api/parse` (JSON); otherwise a clipboard image goes to the same route as multipart (OCR). A new source replaces the previous prefill and clears any typed reference password.
2. **OCR status** (`aria-live`): in progress, done, or an English message mapped from the error code (`ocr_unavailable`, `image_too_large`, ...). The raw OCR/pasted text is shown in the side panel as plain text next to the form, with a preview of a pasted image (object URL, revoked on replacement). Nothing of it is stored in `localStorage`/`sessionStorage` (the browser only keeps the language preference, see `docs/architecture.md`).
3. **Form** (step ②): its blocks to fix or check come first, marked, the others marked "Detected" when read from the source (R13.11); for an NZB file only the release, destination and password (R22.10). Prefilled and editable (subject, groups one per line with normalized chips, release, post date `DD.MM.YYYY` with the raw age "Post age: 41 jours, 07h00m → 05.12.2025" (the raw age text is forum data, kept as parsed), target Sonarr/Radarr/None, forum category label, poster shown but not sent). Parser warnings are shown as English hints. The reference password is a separate prominent block (reveal toggle for proofreading), prefilled from the `p` of an NZBLNK, else from the forum password label, in pasted text or a screenshot, with a warning to proofread it (the screenshot variant also warns that OCR may misread characters; ADR 0017).
4. **Add to queue** is disabled until the client validation (mirror of R1.1, R1.3, R1.5, R2, R4.4) passes. `POST /api/queue` → 201 `QueueItem`; the password is dropped from the state at that moment (kept if the request failed), step 1 is cleared and the Queue page opens on the new entry (R13.7). 422 details, 409 (`usenet_not_configured`, `client_not_configured`) and 400 (future date) are shown in the active language.
5. **Progress**: followed on the Queue page (expanded entry: groups, then a bar of the steps whose step in progress has its details open, the live log polled from `GET /api/queue/{id}/logs` for queued/searching/sending and the progress in the entry's download client for downloading/done, another reached step shown on click; R17.1, R17.6).

## Session in the UI

On load the app calls `GET /api/auth/session`: anonymous → `/login`; authenticated → the CSRF token is kept in memory and sent as `X-CSRF-Token` on every POST/PUT/PATCH/DELETE. A 401 on any call, or a stream that closes while the session is gone, sends the user back to `/login`. A 403 `csrf_invalid` triggers one session refresh and one retry.

## RSS grab (Newznab to the download client)

The grab then follows the "Queue entry lifecycle" above (an RSS item is an entry of source `rss`).

1. **Indexing**: a Newznab search (Prowlarr) refreshes the enabled feeds whose cache is older than `rss_cache_seconds` and lists their items (`indexed`).
2. **Grab**: Sonarr/Radarr download the enclosure through the Usenet Blackhole client: `GET /newznab/trigger/{id}`. The item becomes `queued` (once, however many times the link is hit) and Monkarr answers a placeholder NZB at once; Sonarr/Radarr drop it in the blackhole `NzbFolder`; the real download, sent by Monkarr to the active download client in their category, is imported through their NZBGet or SABnzbd download client. An item without file name or group answers 404 and becomes `error` / `item_incomplete`.
3. **Then**: search, send, failure, restart and retention are those of the queue entry lifecycle; the search uses the item's file name (subject), release name (title), groups, password, publication time and the feed's category (R16.2).


## Upgrading nzb-monkey-go (ADR 0021)

**Purpose**: before Monkarr runs a new nzb-monkey-go release, detect malicious code in it: above all anything that exports the credentials it receives (Usenet user name and password, reference password), and any unexpected network destination, command execution, file or environment read, or obfuscation. The pinned SHA-256 only proves that the release chosen is the one run; it says nothing about what a new release does.

**Trigger**: any change of the pinned version: `NZBMONKEY_VERSION` / `NZBMONKEY_SHA256` in `docker-compose.yml`, `VERSION` / the zip digests in `scripts/fetch-nzb-monkey.sh`, whoever asks for it.

**Scope**: nzb-monkey-go itself, every `github.com/Tensai75/` module it uses (nntp, nntpPool, nzbparser, subjectparser, nntpFastDirectSearch, the fslock fork…) and every new transitive dependency, whatever its author.

### Phase 1: read-only audit

Nothing is run and nothing changes in the repository. Forbidden: `git clone` / `git checkout`, any `go` command (`build`, `test`, `run`, `generate`, `install`, `get`, `mod download|vendor|tidy`), running any script or binary of the project or of a dependency, downloading something to run it, unzipping in the project, editing a file, committing, pushing. Only HTTP reads of the public sources below are allowed. What cannot be read is reported "NOT VERIFIED", never worked around. A suspicious pattern: stop the audit and warn the user at once.

1. **Inventory**: read nzb-monkey-go's `go.mod` and `go.sum` at the old and the new tag (`https://raw.githubusercontent.com/Tensai75/nzb-monkey-go/<tag>/go.mod`). List every `github.com/Tensai75/` line (direct and `// indirect`) and every `replace`, `exclude` or `toolchain` directive, with old → new version per module. Flag a new module of the author, a pseudo-version (`v0.0.0-YYYYMMDDhhmmss-hash`) instead of a tag, a `replace`, a renamed module or a lookalike spelling (typosquatting).
2. **go.sum integrity**: two lines per version (`h1:` and `/go.mod h1:`). No line of a version already present may change its hash: otherwise CRITICAL, stop. Each `h1:` must equal the one of `https://sum.golang.org/lookup/<module>@<version>`. The version must exist on `https://proxy.golang.org/<module>/@v/list`, with its `<version>.info` (date, commit) and `<version>.mod`. Capitals of a module path are written `!` + lowercase (`github.com/!tensai75/nntp`).
3. **Full code diff** of nzb-monkey-go and of each module whose version changes: `https://github.com/Tensai75/<repo>/compare/<old>...<new>.diff` (or the API compare), read in full; when truncated or paginated, file by file in raw (`https://raw.githubusercontent.com/Tensai75/<repo>/<tag>/<file>`). List the files added, removed or renamed; a new `.go` file, an `init()`, a `.s` or cgo file, a binary, a script, a workflow or a `//go:generate` must be justified. Compare the module's `go.mod` at both tags (new dependencies, `replace`, `toolchain`, `go` version). Check that the tag points to the expected commit (proxy `.info` and the GitHub tag) and was not rewritten.
4. **Malicious patterns**, in the added lines of the diffs and in the files of the new tag (GitHub code search or raw files): execution and low level (`os/exec`, `syscall`, `unsafe`, `plugin`, cgo, `go:linkname`, `go:generate`); network (`net/http`, `http.Get/Post/NewRequest/Client`, `net.Dial/Listen`, websocket, DNS lookups, a hard-coded URL or IP); TLS and system (`InsecureSkipVerify`, `os.Getenv/Environ`, `os.UserHomeDir`, `os.ReadFile`, `os.Open`, `filepath.Walk`); obfuscation (`base64`, `hex.Decode`, XOR, long `\x..` strings, a URL or command built by concatenation); credentials (`password`, `Pass`, `User`, `token`, `apikey`, `secret`, and where they go: a log, a URL, a file, a send). Every new occurrence is explained; the `import` list of each file is compared before and after, and every new package is justified.
5. **Credential flow** (the core check): follow in the new code every use of what Monkarr hands over: `[DIRECTSEARCH] username` and `password` of the configuration, `--password`, and the NZB found. Allowed sinks only: AUTHINFO to the configured NNTP host; the reference password in the NZB written to `nzbsavepath`; the known "Arguments provided" output (redacted by Monkarr, ADR 0002). Any other sink (an HTTP call, another host, a file, the environment, a log not listed in ADR 0002, a new target) is BLOCKING. Network: nntp, nntpPool, nzbparser, subjectparser and nntpFastDirectSearch contact only the configured NNTP host; in nzb-monkey-go the only known destinations are the HTTP search engines Monkarr disables (nzbindex, nzbking, binsearch, easynews) and the download targets it never uses (NZBGet, SABnzbd, Synology): a new destination, or a known one reached while disabled, is BLOCKING.
6. **Transitive dependencies**: for every new dependency, whatever its author: exact name, repository, age and contributors (`https://pkg.go.dev/<module>?tab=versions` and `?tab=importedby`), then steps 2 to 5.
7. **Provenance** of each repository between the two tags: commits (author, date, message, "Verified" signature or not), new or unknown contributors, date gaps (a tag published long after its commits, rewritten history), a transferred, renamed or archived-then-revived repository, the release page, the `.github/workflows` content (for nzb-monkey-go: how the published binaries are built, since Monkarr runs them rather than its own build), the Issues and Security tabs (`https://github.com/Tensai75/<repo>/security`), and the `digest` GitHub publishes for the linux zips (`https://api.github.com/repos/Tensai75/nzb-monkey-go/releases/tags/<tag>`).
8. **Known vulnerabilities**: `https://pkg.go.dev/vuln/`, `https://vuln.go.dev/` and `https://github.com/advisories?query=<module>` for every module touched. "No published vulnerability found" is written only after that search, and it never proves the absence of malicious code.

**Report**, in the conversation (nothing is written to the repository), one row per module, nzb-monkey-go first:

| Module | Old version | New version | Files changed | New imports | New network / exec / file calls | Credential sinks | go.sum vs sum.golang.org | Verdict (OK / TO REVIEW / BLOCKING / NOT VERIFIED) |
|---|---|---|---|---|---|---|---|---|

Then: the new transitive dependencies; a precise citation (file:line or diff link) for each TO REVIEW or BLOCKING; what could NOT be verified (truncated diff, unreachable URL); a recommendation: upgrade, do not upgrade, or wait. The audit stops there: the user decides. A BLOCKING finding means no upgrade.

### Phase 2: upgrade (after the user approved the report)

1. Download both linux zips into a scratch directory outside the project, check their SHA-256 against the GitHub digests, unzip them there and hash both binaries.
2. Run the amd64 binary only in the isolation of ADR 0002: private temporary `HOME` and cwd, `env -i` with `PATH` and `TZ=UTC`, stdin closed, a generated configuration pointing to `127.0.0.1` on a closed port: `--help`, then one direct search, to check the options, the output Monkarr reads and the exit codes.
3. Update `scripts/fetch-nzb-monkey.sh` (version, zip digests), `docker-compose.yml` (version, amd64 binary SHA-256, arm64 binary SHA-256 in the comment), ADR 0002 and the mentions of the verified version; run the script, check `docker compose config`, then the backend and frontend checks.
