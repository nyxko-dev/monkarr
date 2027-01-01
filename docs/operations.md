# Operations

Running the published image (`ghcr.io/nyxko-dev/monkarr`) is described in the [README](../README.md). This guide covers building from source and day-to-day operation. All example values are fictitious.

## Build from source

Needs Docker with the Compose plugin, and `curl`, `unzip` and `sha256sum` on the host. The repository's `docker-compose.yml` expects NZBGet on an external Docker network named `arr`.

```sh
git clone <this repository> monkarr && cd monkarr
./scripts/fetch-nzb-monkey.sh            # amd64; use "arm64" on ARM hosts (checksum-verified, into vendor/)
cp .env.example .env                     # MONKARR_SECRET_KEY, MONKARR_ADMIN_PASSWORD (5 to 300 characters);
chmod 600 .env                           # on arm64 also NZBMONKEY_SHA256 printed by the script
mkdir -m 700 data                        # given to PUID:PGID by the container at startup
docker network inspect arr >/dev/null 2>&1 || docker network create arr
docker compose up -d --build
docker compose ps                        # wait for "healthy"
```

## Secret key

`MONKARR_SECRET_KEY` (in `.env`) encrypts, one by one, the secrets stored in `data/monkarr.db` (Usenet and NZBGet passwords, feed header values, item passwords; Fernet). It is also checked at every start: a wrong key stops the startup.

- Generate it once: `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` or `openssl rand -base64 32 | tr '+/' '-_'`.
- Never regenerate it: with another key, startup fails with `cannot decrypt the settings: wrong MONKARR_SECRET_KEY or damaged file`.
- Keep a copy **outside** the backups of `data/` (password manager, offline storage): a backup and its key must never be stored together.
- Key rotation is not supported: to change the key, start from an empty `data/` and re-enter the settings.

## First start

The interface is in English by default. Use the **EN / FR** switch (login page, or the account menu at the top right of the header) to read it in French; the choice is remembered in this browser only. Menu and tab names below are the English ones (French: Paramètres, Fournisseur Usenet, Client NZBGet, Catégories, Sécurité).

1. `MONKARR_ADMIN_PASSWORD` (5 to 300 characters) is hashed with Argon2id into the `admin_account` table of `data/monkarr.db`. From then on the variable is ignored: change the password from the account menu (top right) > **Change password**, then remove it from `.env`.
2. Fill **Settings**:
   - **Usenet provider**: host, port (563), SSL, user, password, connections. Keep the number of connections low (default 4): Monkarr shares the account quota with NZBGet.
   - **Client NZBGet**: `nzbget`, `6789`, user and password of NZBGet.
   - **nzb-monkey-go**: the margins of the search window, in hours (ADR 0003). **With a post time**: hours before / after the time (default 1 / 1). **Day only**: hours before / after the post day (default 6 / 6; the binary adds the day itself). Before and after: 1 to 168. **Restore defaults** resets the form (then **Save**). **Usenet server requests**: overview timeout (default 15 s, 1 to 300) and retries (default 3, 1 to 10): a longer timeout suits slow servers and avoids aborted scans (ADR 0002). The number of connections stays in **Usenet provider**. Larger margins find a post whose time is imprecise but scan more headers on the Usenet provider.
   - **Queue**: the history duration in days (1 to 365, default 30): finished entries (sent, failed or cancelled) are deleted with their log after that time.
   - **Parsing** (ADRs 0016, 0017; French: **Analyse**): how a pasted forum text, a screenshot and the RSS items are read. See "Parsing: forum labels and exclusions" below. The defaults are the labels Monkarr always knew and an empty exclusion list: leave the tab alone unless a forum needs it.
   - **Categories**: the Sonarr and Radarr category names as configured in NZBGet, and the forum rules (`*Séries*` → Sonarr, `*Films*` → Radarr by default; an instance saved with older rules keeps them: use **Restore default rules**).
   - **Queue**: the **history duration** in days (1 to 365, default 30; ADR 0013). Once a day, finished queue entries (sent, error, cancelled; manual or RSS) older than that are deleted together with their logs. `indexed` RSS items not seen in their feed for 30 days are purged whatever this value.
3. Use **Test connection** in both tabs (**Usenet provider** and **NZBGet client**) (the button saves first: tests always use the saved settings).
4. Open **New download** in the side menu (or click the Monkarr logo). The page is a single step in two parts: **① Source** (paste a screenshot or the forum text, optional) fills **② Post details**; check them and press **Add to queue** (the optional **Post time**, read in your browser time zone, narrows the search to that time ± 1 h by default (24-hour `HH:MM`; margins configurable in **Settings > nzb-monkey-go**); left empty, the whole post day is searched). **Jump the queue** (off by default) makes the search run right after the one in progress, before the other waiting entries; off, it waits its turn in arrival order like an RSS item. **Add to queue** adds the request to the **Queue** and opens it there, expanded: nothing is reviewed, the NZB is sent to NZBGet automatically once found (the Usenet provider and NZBGet must be configured: otherwise the launch is refused with a link to **Settings**; NZBGet counts as configured once its **user name** is saved). The reference password is optional: fill it only if the post has one; it is stored encrypted until the entry is purged (it is never shown or logged). Leaving the page keeps what you typed; a successful launch clears it.

## Parsing: forum labels and exclusions

**Settings > Parsing** (ADRs 0016, 0017) has three sections and a test box, saved together with one **Save**.

- **Forum labels**: for each field (title, release name, subject, forum category, languages, poster, post age, post date, groups, reference password), the labels the forum writes before the value, one per line (« Release : », « Sujet : »…). Accents, case and spaces do not matter and the colon is added for you; a label cannot contain `:` or `;`. The **subject** and the **groups** need at least one label; a field left without label is never read. The same label cannot be used by two fields (or by an ignored label). Example for a forum that writes « Nom du fichier : » and « Salons : »: in **Subject**, add `Nom du fichier`; in **Groups**, add `Salons` (the old labels keep working unless you remove them).
- **Reference password** (optional): the labels that introduce the password in the forum text (default `Mot de passe`, `Mot-de-passe`, `MDP`, `Password`, `Pass`). Its value, edges trimmed and otherwise kept as written, fills the reference password of the new download page, for a pasted text and a screenshot; check it (OCR may misread characters). An NZBLNK link `p` wins over it. The value is never logged.
- **Ignored labels**: labels whose value is never read, such as the size: they only end the value before them. If a forum adds a line « Poids : 3 Go » that ends up glued to the release, add `Poids` there.
- **Exclusions**: an ordered list of texts removed from the subject, release, title, groups and forum category read from a text or a screenshot, and from the subject, release, title, groups, category, language and subtitles of the RSS items (after the feed's field mapping). Tick **Regular expression** for a pattern (Python syntax, case ignored; it must not match the empty text), otherwise the text is removed as is, case ignored. Entries apply from the top down; the spaces left behind are collapsed. Examples with fictional values: `[PUB]` removes that tag from « SUJET [PUB] FICTIF »; `\s*\(\d{4}\)$` removes a year in brackets at the end; `🔥` removes an emoji. Passwords, dates, NZBLNK links and what you type in the form are never changed. A value that becomes empty is treated as absent (a warning tells you in the search form); a group that becomes empty or invalid is dropped. Careful with short entries: `a` would remove every « a ».
- **Test on a text**: paste a forum text and press **Test the text**: the table shows what the unsaved labels and exclusions give, with the warnings and, masked (eye button to reveal), the reference password found (nothing is saved or stored). **Reset ... to defaults** next to each section undoes your edits there (for the exclusions, it empties the list); save afterwards to keep it.

After a change of the exclusions, the RSS feeds are read again at the next refresh (even inside the cache duration), so the stored items follow the new list; queue entries already created keep their values.

## RSS feeds, queue and Prowlarr indexer

Monkarr can act as a Newznab indexer for Prowlarr: forum RSS feeds become results; when Sonarr or Radarr grabs one, Monkarr searches the NZB with nzb-monkey-go and sends it to NZBGet (ADR 0012).

1. **Settings > Indexer**: click **Generate a key** and copy it at once (it is shown only once; **Generate a new key** later replaces it and the old one stops working, after a confirmation). Optionally set the **Public URL** (the address of Monkarr as Sonarr/Radarr reach it; empty means the address of the page) and the **RSS cache duration** (30 to 86400 s, default 300). The **Newznab URL** to use is displayed there (`<public URL>/newznab`).
2. **RSS feeds**: **Add a feed** (name, feed URL, media type, which sets the Newznab category and the Sonarr/Radarr/none target: Movies 2000 + Radarr, TV series 5000 + Sonarr, then without target Console 1000, Audio 3000, PC 4000, XXX 6000, Books 7000, Other 8000; both can be changed). Optional: NZBGet category, user agent, custom headers (values are write-only: shown as "••••• configured", an empty value keeps them) and **Use Byparr** for feeds behind a Cloudflare check (set the Byparr URL once in **Settings > Byparr**; the checkbox stays disabled until then). **Test / validate feed** fetches the feed without saving anything and shows the HTTP status, the item count and the first items. The enabled checkbox of the list pauses a feed; deleting is refused while one of its items is being searched or sent.
   **Mapping a feed whose elements have other names** (ADR 0015): in the feed form, open **Field mapping**. Each row says which element or attribute of the RSS item holds a value; type several sources separated by commas to try them in order (the first one with a value wins). Syntax: `name`, `prefix:name`, `name@attribute`, `name[attribute=value]@attribute`, for example `release, title`, `nzb:subject`, `enclosure@url`, `newznab:attr[name=password]@value`. Subject, release, groups, password and publication date need at least one source, at most 5 sources per field. Workflow: fill in the URL (and headers), click **Test / validate feed**; the **Mapping preview** shows, for the first items, the source used and the value found for each field (the password is only shown as set / not set) and flags the missing required values; use the source suggestions found in the feed (click one to add it to the field you last edited), adjust, test again, then save. **Reset to defaults** restores the original mapping. Changing the mapping re-reads the feed at the next refresh.

   Examples. A forum using namespaced elements (`xmlns:nzb="https://ns.example.invalid/nzb"`): subject `nzb:subject`, groups `nzb:group`, password `nzb:password`, release `nzb:release, title`, date `dc:date` (RFC 822 or ISO 8601). A Newznab-style feed (`<newznab:attr name="password" value="…"/>`): subject `newznab:attr[name=subject]@value`, groups `newznab:attr[name=group]@value` (every matching element is taken), password `newznab:attr[name=password]@value`, link `enclosure@url`. The prefix may be any prefix bound to the same namespace in the document. The password is never stored in the raw XML kept for diagnostics, wherever it is read from.
3. **Prowlarr**: **Indexers > Add Indexer > Generic Newznab**. **URL** = the Newznab URL of Settings > Indexer, for example `http://monkarr:8484/newznab` (the address under which Prowlarr reaches Monkarr, without `/api`); **API Path** = `/api` (the default); **API Key** = the key. Leave the categories on their default: Monkarr advertises Movies (2000), TV (5000) and Other (7000) with their usual sub-categories, plus one category per feed that uses a custom number. **Test** only reads the capabilities (`/newznab/api?t=caps`), which Monkarr answers only with a valid key. Then let Prowlarr sync the indexer to Sonarr and Radarr (**Settings > Apps**), or add it by hand in them with the same URL, API path and key.
4. **Public URL** (Settings > Indexer): every result carries a download link `<public URL>/newznab/trigger/<id>?apikey=<key>` that **Sonarr and Radarr** open, not Prowlarr. Set the public URL to the address under which Sonarr/Radarr reach Monkarr (for example `http://monkarr:8484`) when it differs from the address Prowlarr used; empty means "the address of the request", which is right when both use the same one. The link is public (no session): the API key is its only protection, so keep Monkarr on a private network or behind the VPN (see below) and treat the key like a password.
5. **Sonarr / Radarr**: **Settings > Download Clients > Add > Usenet Blackhole**, used only for the grab. **Nzb Folder**, for example `/blackhole/nzb`: Sonarr/Radarr write the placeholder there; **NZBGet must not watch it** (never NZBGet's own `NzbDir`), or it would download the placeholder. The **Watch Folder** plays no role (any empty folder). Leave **Save Magnet Files** off. The grab succeeds at once (the placeholder is a valid NZB). A grab that answers an HTTP error (404 for an item without file name or group, 401 for a wrong key) shows as a failed download in Sonarr/Radarr.
6. **NZBGet**: no change. Monkarr sends each NZB with the Sonarr / Radarr category (the one of **Settings > Categories**, or the feed's NZBGet category); Sonarr/Radarr see it through their usual **NZBGet** download client (same category) and import it with Completed Download Handling, as for their own grabs.
7. **Queue**: manual searches and RSS grabs appear in **Queue** (side menu; its badge counts the entries waiting or in progress). Each entry shows its source (**Manual** or the feed name) and a **Priority** badge when it jumped the queue. Searches run one at a time, in arrival order; a **Jump the queue** entry goes right after the one in progress. An entry goes `queued`, `searching`, `sending`, then `sent to NZBGet`, or `error` / `cancelled` (**Retry** puts it back in the queue). **Details** expands an entry (the page opens already expanded on a search you just launched): its groups and a bar of its steps (queued, searching, sending, downloading, done, or the step where it stopped). The step in progress has its details open: the live log of nzb-monkey-go for queued, searching and sending (updated every 2 s while the entry is active, kept with the entry, with an "attempt N" separator after each retry), the live NZBGet progress for downloading and done; click another step to see its details. A sent entry's badge follows its NZBGet download (Downloading, Paused, Post-processing, Downloaded, Downloaded with warnings, Download failed, Deleted in NZBGet; "No longer in NZBGet" once NZBGet forgot it, the last known state staying in the details). A click on a row opens or closes its details. **Cancel** (waiting, searching or sending entries) asks for a confirmation; **Stop** (an entry whose NZBGet download is not over) asks for a confirmation, then NZBGet deletes the download and the entry becomes cancelled (**Retry** searches and sends it again; ADR 0020); **Remove** drops a finished entry from the list; **Clear finished** (before **Refresh**, after a confirmation) drops every finished entry at once (error, cancelled, or downloaded/failed/gone in NZBGet) and says how many were removed; entries still waiting or downloading stay. The page refreshes by itself every 5 s while something is active. Finished entries are deleted after the history duration of **Settings > Queue** (30 days by default).
8. **Sonarr / Radarr "Remove completed"**: after importing a download they may delete it from NZBGet's history, so NZBGet no longer knows it. Monkarr polls NZBGet every 15 s (one request per sent entry not yet settled, whether a browser is open or not) and keeps the last phase and progress on the entry: the Queue still shows the outcome (for example "Downloaded", with "No longer in NZBGet") and its details show the last known state. An entry already gone from NZBGet before Monkarr first read it shows "Sent to NZBGet" with "No longer in NZBGet" and no details. Entries sent more than 7 days ago are no longer followed, and **Clear finished** does not clear an unsettled one (use **Remove**). NZBGet being unreachable only pauses the follow-up.
9. **After a restart or a crash**: items that were being searched or sent go back to the queue and start over. If Monkarr stopped just after NZBGet accepted an NZB, the same release can be sent twice: enable NZBGet's duplicate check (**Settings > Download Queue / Duplicate check**) so that the second copy is ignored.
10. **Troubleshooting a grab**: `nzb_not_found` means the search found nothing on Usenet inside the time window (widen **Settings > nzb-monkey-go**, the post time is the forum listing date); `usenet_not_configured` / `nzbget_not_configured` / `nzbget_failed` point to the Settings; `no_post_date` means the feed item has no `pubDate`; `item_incomplete` means it has no `filename` or no `group`; `interrupted` means the search was stopped without being cancelled by you.

## Remote access: VPN only

The port is published on `127.0.0.1:8484` only. Never publish it on a public interface nor expose it to the Internet.

- **WireGuard / Tailscale**: reach the host through the VPN and forward to `127.0.0.1:8484`, e.g. an SSH tunnel (`ssh -L 8484:127.0.0.1:8484 host`) or a reverse proxy listening only on the VPN interface (`tailscale serve`, Caddy or nginx bound to the VPN address).
- **Behind an HTTPS reverse proxy**: keep the `Host` header, set `MONKARR_COOKIE_SECURE=true` and `MONKARR_ALLOWED_ORIGINS=https://monkarr.example.invalid` (the browser origin), otherwise every POST is refused (403, origin check). The login rate limit then sees the proxy address for all clients.

## Updating

```sh
git pull
./scripts/fetch-nzb-monkey.sh            # only if the pinned nzb-monkey-go version changed (after the audit of ADR 0021)
# on arm64, update NZBMONKEY_SHA256 in .env if the script printed a new value
docker compose up -d --build
docker compose ps                        # wait for "healthy"
```

`data/` and `.env` are kept. The running version and the author are shown in **About** (account menu in the header): the git tag for CI images (written into `api/pyproject.toml` and `web/package.json` by `scripts/set-version.sh`), `dev` for local builds. With the published image, update with `docker compose pull && docker compose up -d` (see the [README](../README.md)). Base image digests are updated as described in [architecture.md](architecture.md#docker-image-and-deployment).

## Backup and restore

What to back up: `data/` (`monkarr.db`: settings, admin hash, feeds and queue; secrets inside are encrypted) and, **separately**, `.env` (it holds the secret key). Non-secret settings (hosts, ports, user names, categories) are readable in the file, so treat the backup as private. Nothing else is persistent: runs, sessions and OCR text are never stored.

```sh
# Backup (stop first: the database also has -wal and -shm files while running)
docker compose stop
tar czf monkarr-data-$(date +%F).tar.gz data
docker compose start

# Restore
docker compose down
tar xzf monkarr-data-2026-01-15.tar.gz        # recreates ./data
sudo chmod 700 data && sudo chmod 600 data/*   # ownership is given to PUID:PGID at startup
docker compose up -d                          # with the SAME MONKARR_SECRET_KEY in .env
```

## Forgotten admin password

Stop the stack, delete the admin account row (`sudo python3 -c "import sqlite3; c = sqlite3.connect('data/monkarr.db'); c.execute('DELETE FROM admin_account'); c.commit()"`), put a new `MONKARR_ADMIN_PASSWORD` in `.env`, start again: the account is recreated from it and the settings are kept. Then remove the password from `.env`.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Container exits at startup | Read `docker compose logs monkarr`: missing or invalid `MONKARR_SECRET_KEY`; first start without a valid `MONKARR_ADMIN_PASSWORD` (12–300 characters); malformed `MONKARR_COOKIE_SECURE` / `MONKARR_ALLOWED_ORIGINS`; `cannot decrypt …` means another key than the one that encrypted `data/`. |
| `cannot write /data/…: Permission denied (… PUID/PGID)` | The container was started with a fixed `user:` not owning `data/`. Remove `user:`, set `PUID`/`PGID` and keep the `cap_add` of the compose file: the entrypoint gives `data/` to `PUID:PGID`. |
| `monkarr-entrypoint: error: PUID …` | `PUID`/`PGID` must be numeric and never `0`. |
| `docker compose up` fails with `network arr declared as external, but could not be found` | Create it once: `docker network create arr`, and attach NZBGet to it. |
| Usenet test `too_many_connections` / runs logging `502` | The account's connection limit is reached: lower **connections** in Monkarr and/or in NZBGet so that their sum stays under the provider limit; avoid testing while a search or a big download is running. |
| Usenet test `auth_failed` | Wrong Usenet user or password. |
| Usenet test `tls_certificate` / `tls_error` | Wrong port for SSL (usually 563) or a certificate that does not match the host name. |
| Usenet test `timeout`, `connection_refused`, `host_unreachable` | Wrong host/port, or no outbound access from the Docker host. |
| NZBGet test `host_unreachable` | `nzbget` does not resolve: both containers must be on `arr`. Check with `docker exec monkarr python -c "import socket; print(socket.gethostbyname('nzbget'))"`. |
| NZBGet test `auth_failed` | NZBGet `ControlUsername` / `ControlPassword` do not match. |
| `panic: ... slice bounds out of range` in the run log during a scan | nzb-monkey-go crash (upstream data race seen in v0.3.3) that can occur when a request to the Usenet server times out (ADR 0002). Raise the overview timeout in **Settings > nzb-monkey-go** or lower the number of connections in **Usenet provider**, then relaunch the search. |
| **Add to queue** refused with `usenet_not_configured` (409) | Usenet host, user or password not saved; or a password containing `"` or `\`, which cannot be written safely in the nzb-monkey-go configuration (ADR 0004). |
| **Add to queue** refused: post date in the future / invalid | The post date is mandatory, `DD.MM.YYYY`, at most one day after today (UTC). |
| "The Usenet provider is not configured" / "NZBGet is not configured" (409 on **Add to queue**) | Both are needed before a search is queued, since the NZB is sent automatically: fill **Settings > Usenet provider** and **NZBGet client**, then launch again. |
| Search ends with « No results found » | Check the subject exactly as posted, the groups and the post date (the scan covers that day ± 6 h, or the post time ± 1 h when a time is set; a time estimated from the post age may be off: check it). |
| OCR errors (`ocr_unavailable`, `ocr_timeout`, `image_too_large`…) | Image over 10 MB or too large in pixels; crop the screenshot. Always proofread OCR fields (e.g. `0`/`O` confusions). |
| Login refused for 15 minutes | 5 failed logins from one address (or 30 in total) in 15 minutes: wait, the lock lifts by itself. |
