# 0019. Forced re-download of an NZB deleted by NZBGet's duplicate check

## Context

Monkarr appends every NZB with NZBGet's duplicate mode `ALL`, so NZBGet's duplicate check applies: when NZBGet already holds a copy of the same content, it deletes the new NZB at once and reports `DELETED/COPY` (or `DELETED/DUPE` / `DELETED/GOOD`). The user sometimes wants the download anyway: the earlier copy was deleted from disk, was the wrong one, or the check matched a different release. NZBGet can skip the check for one NZB (duplicate mode `FORCE`), but it needs the NZB again. Monkarr keeps the NZB only for an NZB file entry: the NZB found by a search is dropped once sent.

## Decision

1. **When**: a forced re-download is offered for an entry `sent_to_nzbget` whose NZBGet history status is `DELETED/COPY`, `DELETED/DUPE` or `DELETED/GOOD` (`DUPLICATE_DELETIONS`). Every other outcome (a manual deletion, a failure, a success) is refused.
2. **Status kept**: the download monitor and the download route store NZBGet's history status on the entry (`download_final_status`, also filled from the stored snapshots of the entries already followed); `QueueItem.download_final_status` exposes it.
3. **Route**: `POST /api/queue/{id}/redownload` (session and CSRF) moves the entry back to `queued` in one conditional write, like a retry (attempts + 1, previous download state cleared, priority kept), and sets `force_duplicate`. Any other entry is 409 `queue_item_not_redownloadable`.
4. **Worker**: the entry is processed as usual: a search entry (manual or RSS) is searched again, an NZB file entry sends its stored NZB again. The send uses the duplicate mode `FORCE` while `force_duplicate` is set; the flag is cleared only when the entry is sent, so a retry after a failed forced attempt is still forced.
5. **UI**: the row of such an entry shows "Force download" next to Remove. Remove now asks for a confirmation, like Cancel and "Clear finished".

## Consequence

- A forced search entry costs a new Usenet search: the NZB found the first time is not stored (R18.3 keeps only the NZB of an NZB file entry).
- NZBGet does not check the forced NZB for duplicates at all: the user takes the risk of a second copy.
- A crash between NZBGet's acceptance and the `sent_to_nzbget` write of a forced entry may send it twice, without NZBGet's duplicate check as a safety net (R16.5).
