# 0013. One persistent queue for manual and RSS requests, sent without review

## Context

Requests come from two sources: the new download page (manual) and RSS items grabbed by Sonarr/Radarr through Newznab (ADR 0012). nzb-monkey-go enforces `one_instance_only` and the Usenet connection quota is shared with NZBGet, so searches must never run in parallel. A search can take minutes, a restart must not lose a request, and the user follows each request until its download is over.

## Decision

1. **One queue for both sources.** The `rss_items` table is the persistent queue: `source` (`rss` | `manual`), `feed_id` (null for a manual entry), `priority` (0/1). A manual entry stores what the search needs: subject, release, groups, encrypted password (ADR 0001), post day and optional post timestamp, category target, forum category label, NZBGet category. Manual entries are never visible to the Newznab API.
2. **Statuses**: `indexed` (RSS item not grabbed) → `queued` → `searching` → `sending` → `sent_to_nzbget`, or `error` (fixed error code and safe message), or `cancelled`. Every change is a conditional write (`WHERE status IN (...)`), so cancel, retry, trigger, the worker's transitions and the restart recovery can never both win. A cancel writes `cancelled` first, then stops the run.
3. **One worker** (a task of the FastAPI process) is the only one starting runs, one at a time. It takes the queued entry with `priority DESC, triggered_at ASC, id ASC`: "Jump the queue" puts a manual entry right after the one in progress, which is never interrupted. It wakes on triggers and retries and also looks at the queue every 2 s.
4. **No review**: on success the worker validates the NZB (it must parse, ADR 0002) and sends it through NZBGet JSON-RPC `append` with `params = [title + ".nzb", base64(nzb), category, 0, false, false, "", 0, "ALL", {"*unpack:password": password}]` (empty object without a password), successful iff `result` > 0; the entry becomes `sent_to_nzbget` with the NZBID **only after** NZBGet confirmed. The NZB and the password are wiped from memory in every case.
5. **Launch API**: `POST /api/queue` (session + CSRF) with the post details and `priority` → 201 `QueueItem`. It is refused before anything is stored when Usenet or NZBGet is not configured (409 `usenet_not_configured`, `nzbget_not_configured`). The browser then opens the Queue page with the new entry expanded, and the new download page is cleared.
6. **Restart**: entries left `searching` or `sending` go back to `queued`. A crash right after NZBGet accepted an NZB may send it twice; NZBGet's duplicate check is the safety net. An entry in `error` or `cancelled` can be retried (`queued` again, `attempts` + 1, priority kept).
7. **Logs**: every redacted line of the run of an entry is appended to `queue_logs` (at most 2000 lines per attempt, then one truncation line; a retry adds an `--- attempt N ---` separator), read by `GET /api/queue/{id}/logs?after=<seq>` and polled every 2 s by the UI while the entry is active and expanded.
8. **Steps shown**: queued, searching, sending, downloading (sent, NZBGet phase not final), done (final phase); an entry in error or cancelled stops at its step (ADR 0014 for the download part).
9. **Removal and history**: removing a finished entry hides it (`hidden_at`); a new trigger or retry shows a failed one again. Finished entries older than the history duration (Settings > Queue, 1 to 365 days, default 30) are deleted with their logs by the daily purge; an RSS item still in its feed comes back as `indexed` at the next refresh. `indexed` RSS items not seen for 30 days are purged.

## Consequence

- One search at a time: a manual request waits at most for the entry in progress when it jumps the queue.
- A request survives a restart and can be retried; its history and log stay visible.
- There is no chance to check an NZB before it is sent: a wrong search sends a wrong NZB (NZBGet's duplicate check and the queue history help to spot it).
- The reference password is stored encrypted until the entry is purged.
