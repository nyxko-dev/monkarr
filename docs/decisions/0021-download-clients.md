# 0021. Two download clients: NZBGet (default) or SABnzbd, one active at a time

## Context

Monkarr sends every NZB it finds (or is given) to a download client, then follows the download, stops it on request and forces a duplicate NZBGet deleted (ADRs 0014, 0019, 0020). NZBGet was the only client, so its names were everywhere: the status `sent_to_nzbget`, the numeric `nzbget_id`, `nzbget_category`, the error codes `nzbget_failed` / `nzbget_not_configured`. Many users run SABnzbd instead.

The SABnzbd API (`/api`, JSON, full API key) covers what Monkarr needs, with differences:

- **Send**: `mode=addfile` (multipart field `name`) with `nzbname`, `cat`, `password`; it answers `{"status": true, "nzo_ids": [...]}`. The id is a text (`SABnzbd_nzo_…`, a UUID since SABnzbd 5), not an integer. A category SABnzbd does not know is accepted and replaced by its default.
- **Follow**: `mode=queue` then `mode=history`, both filtered by `nzo_ids`. Sizes are MB texts in the queue, bytes in the history; post-processing is a history status (`Verifying`, `Repairing`, `Extracting`…). There is no per-NZB log: only `stage_log`, `fail_message`, `action_line` and the queue `labels`. There is no health figure and no progress of a post-processing stage.
- **Stop**: `mode=queue&name=delete&del_files=1` in the queue, `mode=cancel_pp` during post-processing.
- **Duplicates**: SABnzbd pauses or tags (`ALTERNATIVE`, `DUPLICATE`) an NZB it considers a duplicate. The API has no way to add an NZB bypassing that check.
- **Test**: `mode=version` answers without a key; `mode=get_cats` needs the full key. A wrong key (or the NZB-only key) is HTTP 403 since SABnzbd 5, or `{"error": "API Key …"}` before.

## Decision

1. **One active client at a time**, chosen in Settings > Download client: NZBGet (the default) or SABnzbd. Both can stay configured; the choice only decides where new NZBs go.
2. **Each entry remembers its client**: the client that accepted the NZB is stored with its id (`download_client`, `download_id` as text). The entry is followed, stopped and shown in that client even after the active one changes. An entry sent before this decision belongs to NZBGet.
3. **Generic names**: `sent_to_client`, `download_id`, `client_category`, `client_status`, `client_failed`, `client_not_configured`, in the database (migration v7 rewrites the rows, the snapshots and the category rules), in the API and in the UI. Only what is really NZBGet's (NZBID, JSON-RPC, `DELETED/COPY`…) keeps its name.
4. **One interface**, `DownloadClient` (`send`, `find`, `stop`, `configured`, `supports_force_duplicate`), implemented by `NzbgetClient` and `SabnzbdClient`. The worker, the download monitor and the queue routes only use it. The worker refuses to send to a client that is not configured (`client_not_configured`) before any network call.
5. **SABnzbd progress is adapted**: queue and history statuses map to the usual phases (a job of a paused queue is paused). The health is estimated from `mbmissing`, and the stage progress is unknown. The labels are warnings, the `stage_log` lines are info messages and `fail_message` is the error (said once). A job failed before any data has no size and no percent.
6. **No forced download in SABnzbd**: "Force download" (ADR 0019) is offered and accepted only for an NZBGet entry. A SABnzbd duplicate is handled in SABnzbd itself.
7. **SABnzbd settings**: host (default `sabnzbd`), port (default 8080), SSL, URL base (empty or a path such as `/sabnzbd`), and the full API key, a write-only secret like the passwords. The connection test calls `version` then `get_cats` and answers only fixed codes.

## Consequence

- The API is only used by Monkarr's own frontend, which follows the renames in the same version: nothing changes for the user. The database migrates by itself at startup.
- A SABnzbd entry shows fewer details than an NZBGet one (no health, no stage progress, no full log), and its duplicates can never be forced from Monkarr. A duplicate SABnzbd paused stays "Paused" in Monkarr until it is resumed or deleted in SABnzbd, or until the monitor stops following it (7 days).
- SABnzbd silently replaces an unknown category by its default: the category names of Settings > Categories must exist in SABnzbd.
- A third client would only need one more `DownloadClient` implementation, its settings and its tab.
