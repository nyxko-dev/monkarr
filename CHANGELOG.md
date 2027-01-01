# Changelog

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
