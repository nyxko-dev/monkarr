# Changelog

## 1.13.0-rc1 - 2027-01-02

### ⚠️ Breaking changes

- The image no longer contains nzb-monkey-go: the `NZBMONKEY_VERSION` and `NZBMONKEY_SHA256`
  build arguments and `scripts/fetch-nzb-monkey.sh` are gone. If you build the image yourself,
  remove them from your `.env` and build commands; `vendor/` is no longer needed.
- The `MONKARR_NZBMONKEY_BIN` and `MONKARR_NZBMONKEY_VERSION` environment variables are gone:
  remove them if you set them.
- The Usenet server certificate is now verified during searches, as in the connection test. A
  provider whose certificate does not match its host name fails: use the host name your
  provider documents for SSL.

- Monkarr searches Usenet itself: a search is much faster (seconds instead of minutes on busy
  groups), downloads far less data and finds more complete NZBs.
- A search on the post day only is now about as fast as one with the post time.
- Settings: the "nzb-monkey-go" tab is now "Search"; the About dialog no longer shows a
  nzb-monkey-go version.
- The poster is used to pick the right post when several posts have the same name. RSS feeds
  read it from `author`, then `dc:creator` (new optional "Poster" field of the feed mapping).
- Usenet provider: up to 100 connections.
- The Usenet password may contain quotes and backslashes.

## 1.12.1 - 2027-01-01

- Settings > Download client: the "Client version" list no longer shows the tested versions.

## 1.12.0 - 2027-01-01

- Settings > Download client: choosing a client in the list makes it active at once (no more
  "Use this client" button); a warning shows while it is not configured.
- NZBGet and SABnzbd: Monkarr detects the client version and uses the matching API. A version
  that was not tested still works, with a warning in the connection test and the entry log.
- New "Client version" setting for NZBGet and SABnzbd: Automatic (recommended), or a version
  chosen by hand if the detection fails. Tested versions: NZBGet 26.3, SABnzbd 5.2.1.

## 1.11.0 - 2027-01-01

### ⚠️ Breaking changes

- The finished entries of an RSS feed no longer follow Settings > Queue "History duration": each
  feed keeps them 30 days by default. If you had set a longer history, set "Keep entries (days)"
  on each feed right after the upgrade (0 = keep for ever), or the older RSS entries are deleted
  at the first daily clean-up.

- RSS feeds: new "Keep entries (days)" setting per feed (0 to 365, default 30, 0 = for ever) for
  its indexed items no longer in the feed and its finished entries.
- Settings > Queue: the history duration now applies to manual entries and NZB files only.
- Queue page: no more horizontal scroll bar on desktop; long release names wrap.
- Login page: the application version is shown under the sign-in form.

## 1.10.1 - 2027-01-01

- Settings > Byparr: the "Test" button now works like Prowlarr's: Byparr opens a real test page,
  and a page it cannot open is reported as such.
- Settings > Byparr: new "Byparr timeout" setting (10 to 300 seconds, default 60), used for the
  feeds fetched through Byparr and for the test.

## 1.10.0 - 2027-01-01

- SABnzbd support: choose the download client in Settings > Download client, NZBGet (default)
  or SABnzbd (host, port, SSL, URL base and its full API key, with a connection test).
- Queue: each sent entry shows its client and stays followed and stoppable there, even after
  you switch to the other client.
- SABnzbd downloads show their progress, post-processing stage and messages; health is
  estimated and "Force download" of a duplicate is not available (SABnzbd cannot bypass its
  duplicate check).
- The category names of Settings > Categories must exist in SABnzbd: an unknown one is
  replaced by SABnzbd's default category.
- Settings > Byparr: a "Test" button checks the saved Byparr URL, and the intro links to the
  Byparr project.
- The "Settings > Byparr" link of a feed opens the Byparr tab directly.

## 1.9.0 - 2027-01-01

First public release.

- New download page: paste a screenshot (local OCR, French and English), the forum text or an
  NZBLNK link, or type the fields by hand; Monkarr prefills the post details and lists first
  what to fix or check.
- Forum labels and exclusions are configurable (Settings > Parsing), with a preview on a
  pasted text; the reference password is prefilled from the password label or the NZBLNK.
- NZB files: drop an `.nzb` file to send it to NZBGet without any search; a duplicate of a
  queued NZB is flagged.
- Direct search with nzb-monkey-go v0.5.0 in the Usenet groups of your provider, around the
  post date and time (configurable search window, overview timeout and retries). The Usenet
  server must support `HDR`/`XHDR` and `OVER`/`XOVER`.
- Queue: requests are searched one at a time, then sent to NZBGet in the Sonarr, Radarr or
  custom category chosen by the category rules; "Jump the queue" processes an entry next.
- Queue: each entry shows its steps, its times, its redacted log and the live NZBGet download
  progress; the outcome is kept after NZBGet forgets the download.
- Queue: an entry can be cancelled at any step, and "Stop" deletes a download in progress in
  NZBGet (the NZBGet account must be allowed to edit the queue: `ControlUsername` or
  `RestrictedUsername`, not `AddUsername`); "Retry" searches and sends it again.
- Queue: a download NZBGet deleted as a duplicate can be forced; finished entries can be
  removed or cleared, and the history is purged after a configurable number of days.
- Newznab indexer for Prowlarr: forum RSS feeds (configurable field mapping, optional Byparr
  for Cloudflare-protected feeds) become search results; a grab from Sonarr or Radarr is
  searched and sent to NZBGet by Monkarr.
- Settings for the Usenet provider, NZBGet, categories, search window, queue, Byparr, parsing
  and indexer API key, with connection tests; secrets are encrypted at rest and never
  returned by the API.
- Single admin account (Argon2id), server-side sessions, CSRF and origin checks, login
  throttling and a strict Content Security Policy.
- Interface in English and French.
- One Docker image for `linux/amd64` on the GitHub container registry
  (`ghcr.io/nyxko-dev/monkarr`), running as `PUID`/`PGID` with no capability left.
