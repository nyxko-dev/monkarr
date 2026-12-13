# 0018. NZB files, and a new download page that follows its source

## Context

The new download page asked for the same search fields whatever the user gave it, and a user who already holds an NZB file (from another indexer, a friend, a forum attachment) had no way to send it: Monkarr only knew how to search for one. Showing every field at once also hid which values came from the source, which ones needed a correction and which ones were missing.

## Decision

1. **Stepper**: the page has two steps, "① Source" and "② Post details" (or "② NZB file details"), shown by a horizontal stepper (numbered circles joined by a line, each a button with its title and a one-line summary); only the panel of the current step is shown. ① is current first; once a source is read, ② becomes current and ① shows a check and its summary (kind of source and number of detected fields, or the NZB file name). A click on a step shows it again, values kept. Step ② cannot be shown before a source is read or "Type the fields by hand" is chosen. A successful "Add to queue" clears everything and goes back to ①.
2. **Dynamic search fields**: after a forum text or a screenshot, the blocks of the form (subject, groups, release, post date and time, category, password) are ordered once: the blocks to fix (missing or invalid value) or to check (a parse warning or an emptied field concerns them) come first under "To fix or check", the others after under "Other fields". The order stays fixed while the user edits, so no field moves under the cursor; the marks ("To fix", "To check", "Detected" for a value read from the source) follow the values live. Fields typed by hand have no marks and the usual order.
3. **NZB file as a source**: an `.nzb` file (by name, or media type `application/x-nzb`) dropped on the paste zone or chosen with the file picker, at most 16 MiB. The browser sends it in base64 to `POST /api/nzb/inspect`, which validates it with the hardened NZB parser (any external DOCTYPE header accepted and never fetched, since each indexer writes its own; no internal subset, no entity) and prefills, storing nothing:
   - **release**: the `<meta type="name">` (else `title`) of the NZB head, else the file name without `.nzb` and without a `{{password}}`, else the subject of the largest file;
   - **reference password**: the `<meta type="password">`, else the `{{password}}` of the file name; an unusable value (blank, too long, control characters) is dropped with a warning;
   - **category**: the `<meta type="category">` matched by the category rules; without a matching rule, a guess on the release name (season or episode marker `S01`, `S01E02`, `1x02` → Sonarr; else a year → Radarr; else none), flagged as guessed; the NZBGet category follows as for a search;
   - **summary**: files, size, segments, groups, posters, post date, PAR2, shown in the side panel.
   Step ② then shows only the release, the destination, the password and "Jump the queue".
4. **Duplicates**: the SHA-256 of the file is compared with the NZB files already in the queue or its history; a match is a warning with a link to that entry, never a refusal.
5. **Queue entry without search**: `POST /api/queue/nzb` stores the entry like a manual one (`source = 'manual'` in the table) with two more columns, `nzb_enc` (the NZB compressed then sealed with `MONKARR_SECRET_KEY`) and `nzb_sha256` (schema v2); the API names its source `nzb`. The worker skips the search: `queued` → `sending` → `sent_to_nzbget`, with the NZB as given. Only NZBGet must be configured. The NZB is purged with the entry, like the password.
6. **Queue view**: an NZB file entry has the badge "NZB file" and no "Searching" step.

## Consequence

Any NZB can go to NZBGet through the queue, with the same history, retries, logs and download monitor as a searched one. The NZB is the only file content Monkarr stores; it is encrypted and bounded by the history duration (R18). The NZB travels in JSON, which raises the body cap of the two NZB routes to about 21.4 MiB. The table keeps its `CHECK` on `source`: the `nzb` source is derived from `nzb_sha256`, so no table rebuild is needed.
