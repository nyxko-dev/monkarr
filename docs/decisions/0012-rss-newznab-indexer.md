# 0012. RSS feeds exposed as a Newznab indexer

## Context

Monkarr acts as a custom Newznab indexer for Prowlarr: Usenet forum RSS feeds (items carrying a file name, groups, a release name, a password) become Newznab results. When Sonarr/Radarr grab one through a **Usenet Blackhole** download client, Monkarr answers at once with a placeholder NZB, then runs its direct search (nzb-monkey-go) and sends the real NZB to NZBGet in the Sonarr/Radarr category, so the usual NZBGet download client of Sonarr/Radarr imports it.

Facts verified before deciding:

- Sonarr, Radarr and Prowlarr validate a fetched NZB (`NzbValidationService`): root element `nzb`, **at least one `<file>` child** (else "Invalid NZB: No files"); no segment or namespace check. Sonarr fetches the NZB over HTTP (redirects allowed, no Content-Type check) and writes it to the blackhole `NzbFolder` as `<clean release title>.nzb`.
- `AcceptableSizeSpecification`: a release of size **0** is accepted ("unknown size, skipping size check"); a size above the quality's maximum is rejected.
- Prowlarr Generic Newznab: the test only fetches `t=caps` and passes when `search` supports `q`; root must be `caps`; results need `pubDate` (or `usenetdate`), an `enclosure` of type `application/x-nzb`, namespace `http://www.newznab.com/DTD/2010/feeds/attributes/`; size from `newznab:attr name="size"`, else enclosure `length`; errors are `<error code description/>` with HTTP 200, codes 100–199 meaning bad credentials. Sonarr/Radarr ask for sub-categories (5030, 5040, 2040…).
- Byparr (v3.1.1, FlareSolverr-compatible `POST /v1`, `request.get` only): no request headers or cookies can be passed to the target, the body returned is the browser DOM, not the raw XML; `returnOnlyCookies` returns the solved cookies and the user agent.

## Decision

1. **Feeds and items** are stored in the database (ADR 0004): `rss_feeds` (custom header values encrypted) and `rss_items`, which is also the queue (ADR 0013). An item's password is encrypted, and removed from the stored `raw_xml`.
2. **Item → search**: subject, release, groups (deduplicated, `a.b.` expanded), reference password (optional) and publication date as the post timestamp, read through the feed's field mapping (ADR 0015). The search uses the "with a post time" margins of Settings > nzb-monkey-go (ADR 0003). Category: the feed's target (Sonarr/Radarr/none) and optional NZBGet category, else the Settings category of that target.
3. **Media types** follow the Newznab standard parents used by Prowlarr: Movies 2000 (Radarr) and TV series 5000 (Sonarr) first, then Console 1000, Audio 3000, PC 4000, XXX 6000, Books 7000, Other 8000, without download target. A feed holds one category, carried by all its items. A request for a sub-category also reaches the feeds of its parent, and a request for a parent those of its sub-categories; a custom category only matches itself. `t=caps` advertises every standard parent in numeric order, the sub-categories of Movies and TV, and the feeds with a custom category.
4. **Newznab API** under `/newznab/api` (outside `/api`: no session, no CSRF, no Origin check), authenticated by an **API key** on every function, `caps` included: generated in Settings, shown once, stored as a SHA-256 hash, compared in constant time, never logged. `season`/`ep` are lenient (a non-numeric value such as a daily show's `03/15` is ignored). Enclosure URL: `{public_url}/newznab/trigger/{item_id}?apikey={the key of the request}`, `public_url` from Settings, else derived from the request. Advertised size **0** (`length="0"`): a fake size would trip Sonarr/Radarr maximum size limits.
5. **Trigger** `GET /newznab/trigger/{item_id}`: one short conditional transaction queues the item (a repeated or concurrent call never queues twice) and returns at once a placeholder NZB with **one `<file>`** whose subject marks it as a Monkarr acknowledgement, `Content-Type: application/x-nzb`, safe `Content-Disposition` file name. No network work in the request. An item that can never be searched (no file name or no group) answers **404** (Newznab error 300) and is marked `error` / `item_incomplete`: Sonarr/Radarr report the failed grab at once instead of waiting.
6. **NZBs of RSS grabs are sent to NZBGet automatically** by the queue worker (ADR 0013).
7. **Fetching feeds**: `httpx2`, http/https only, timeout, redirect and size limits, custom User-Agent and headers. **Byparr** is one service for every feed: its URL is a setting (section `byparr`, tab "Byparr") and each feed only chooses to use it (`use_byparr`); turning it on needs the URL, a feed using it while the URL is missing fails with `byparr_not_configured`. It is used in cookie mode: `POST {url}/v1` with `returnOnlyCookies: true`, then the feed is fetched directly with the returned cookies and user agent (plus the custom headers). Local network destinations are allowed (Byparr, trackers behind a VPN): SSRF is limited by scheme, limits and the fact that only the admin configures URLs.
8. **XML**: stdlib parser after a pre-pass that escapes bare `&`, drops `;` right after a closing tag and **rejects any `<!DOCTYPE`/`<!ENTITY`**; size cap before parsing; one bad item never fails the feed.
9. **Refresh**: feeds are refreshed on Newznab searches when their cache is older than `rss_cache_seconds` (Settings, default 300), one fetch at a time per feed (concurrent requests wait and share the result); on failure the cached items stay served and `last_status` records the error. Search results scan at most the 10 000 newest items per request.
10. **Test fixtures are fictional** (structure and anomalies of real feeds, `.invalid` domains, made-up titles).

## Consequence

- Public `/newznab` routes protected by an API key, pages "RSS feeds" and "Queue", Settings section "Indexer".
- Sonarr/Radarr setup follows `docs/operations.md`: the blackhole `NzbFolder` is a folder **nobody downloads from** (never NZBGet's NzbDir, NZBGet would download the placeholder); its `WatchFolder` plays no role.
- The post timestamp is the forum listing date, so a post listed long after its upload may be missed with a narrow window.
