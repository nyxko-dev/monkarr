# 0014. Download tracking by the server, and queue view clean-up

## Context

Once an NZB is sent, the user wants its progress, the outcome and the errors NZBGet reports. NZBGet exposes them through JSON-RPC (`listgroups`, `history`, `status`, `loadlog`). Sonarr/Radarr remove a finished item from NZBGet's history after the import ("Remove completed"), so reading NZBGet only when the user looks would lose the outcome.

## Decision

1. **Progress**: `DownloadProgress` is computed from NZBGet: the NZB is looked up by its NZBID in `listgroups`, then `history`; `status` (global speed) is read only while downloading and `loadlog` (last 50 entries, warnings and errors kept) only when the entry has messages. NZBGet status strings map to nine phases (`queued`, `downloading`, `paused`, `post_processing`, `completed`, `warning`, `failed`, `deleted`, `unknown`). The calls share the NZBGet transport (TLS, auth, no redirect, fixed diagnostics); its response cap is 16 MiB for the two list calls, which return every entry. A failing `status` or `loadlog` leaves the rate or the messages empty; a failing `listgroups` or `history` is a 502 `nzbget_failed`.
2. **Download monitor**: the queue worker follows, every 15 s, the sent entries whose download is not settled, whether a browser is open or not. Each answer is stored on the entry (`download_phase`, `download_snapshot` = the `DownloadProgress` JSON, at most 64 KiB, `download_checked_at`). A final phase (`completed`, `warning`, `failed`, `deleted`) settles the entry; an NZBID NZBGet no longer knows (neither queue nor history) settles it as **gone** (`download_gone_at`, last snapshot kept). Entries sent more than 7 days ago are no longer followed. NZBGet errors are retried at the next round without changing the stored state.
3. **API**: `QueueItem` carries `download_phase` and `download_gone`. `GET /api/queue/{id}/download` answers the live progress when NZBGet knows the NZB (and stores it), else the stored snapshot with `saved: true`, else 404 `download_not_found`.
4. **Status shown**: for a sent entry the badge shows the download phase (Downloading, Paused, Post-processing, Downloaded, Downloaded with warnings, Download failed, Deleted in NZBGet; "Sent to NZBGet" while no phase is known); a gone entry keeps its last phase with "No longer in NZBGet". The details show the stored snapshot, with "Last known state" when `saved`.
5. **Queue view**: no Groups column (the groups are in the details); the Times cell lists each time as a label line then a date line. A click on a row toggles its details (the "Details" button stays for the keyboard); the details have their own background and accent edge.
6. **Clear finished**: a button before "Refresh", with a confirmation, calls `POST /api/queue/clear` → `{removed}`: it hides every finished entry (`error`, `cancelled`, or sent with a settled download). Entries queued, searching, sending or still downloading stay.

## Consequence

- The outcome of a download stays visible after Sonarr/Radarr cleaned NZBGet's history.
- Monkarr polls NZBGet every 15 s while sent downloads are not settled (one request per such entry); a very large NZBGet history makes the `history` call heavy (it cannot be filtered by NZBID).
- The progress is only as precise as NZBGet's data: the rate is NZBGet's **global** speed, so the ETA is an estimate when several downloads run; `percent` is `100` for every final status, including `failed` and `deleted` (read `phase` and `final_status`).
- NZBGet messages can contain text written by post-processing scripts: they are cleaned (control characters, 500 characters) and the NZBGet password is masked, otherwise shown as written.
