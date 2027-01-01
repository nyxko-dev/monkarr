# 0020. Cancel at every step: stop the search, the send or the download

## Context

On the Queue page an entry could only be cancelled while it waited or was searched. Once the NZB was being sent, and above all once NZBGet downloaded it, nothing in Monkarr could stop it: the user had to open NZBGet, find the download and delete it there. The user wants to stop an entry at any time, whatever its step. NZBGet stops a download through its JSON-RPC `editqueue(Command, Param, IDs)` method (NZBGet 13 and later), which answers a boolean: `GroupDelete` stops an NZB of the download queue, deletes the files already downloaded and keeps it in the history as `DELETED/MANUAL`; `PostDelete` cancels a post-processing job (its download is complete), as NZBGet's own web UI does.

## Decision

1. **One action, one route**: `POST /api/queue/{id}/cancel` cancels an entry at every step before its download is over; the entry always ends `cancelled`, and Retry searches and sends it again (a stopped download is not resumed).
2. **Waiting and searching**: unchanged (R16.6).
3. **Sending**: the entry is written `cancelled` at once. The send in progress is not interrupted (it lasts seconds); the worker can no longer record the entry as sent and, when NZBGet answered an id anyway, deletes that NZB with `GroupDelete` and logs the outcome (R16.13).
4. **Downloading** (sent, download not settled): the route reads the NZBGet phase live (the stored one can be 15 s old), sends `PostDelete` in post-processing and `GroupDelete` otherwise, and only when NZBGet answered true writes `cancelled` for that NZBGet id, keeping the NZBGet id and the download state. A download NZBGet reports over or no longer knows is refused (409) and stored as such; an NZBGet that cannot be reached is 502 `download_stop_failed`, the entry unchanged (R16.14).
5. **UI**: the waiting, searching and sending entries keep "Cancel" (the dialog of a sending entry says that an NZB NZBGet already received is deleted there); a sent entry whose download is not over offers "Stop" with its own confirmation. The steps of a stopped download stop at "Downloading" and still show the NZBGet progress where it stopped (R16.15, R17.1).

## Consequence

- A stopped download loses the files already downloaded (`GroupDelete`). A post-processing job that is cancelled leaves its files in NZBGet's destination: its download was complete.
- For an RSS entry, Sonarr or Radarr sees the download deleted in NZBGet and handles it according to its own download client settings.
- An NZB NZBGet accepts between the cancel and the worker's delete may start downloading for a moment; if NZBGet cannot delete it, the entry log says so and the user deletes it in NZBGet.
- The NZBGet account used by Monkarr must be allowed to edit the queue (`ControlUsername` or `RestrictedUsername`; an `AddUsername` account may only add NZBs, so its stop is refused by NZBGet and reported as an error).
