# Glossary

French terms in quotes are the labels as they appear on the forum (parsed data); they are kept as-is. The user interface is in English by default and also available in French (`docs/decisions/0010-frontend-i18n.md`); UI names in this documentation are the English ones, in plain text or between straight quotes.

| Domain term | Definition | Name in code |
|---|---|---|
| Subject / name to search (forum label « Nom à chercher dans les groupes », « Sujet ») | Exact header searched for in the Usenet groups. Mandatory. | `subject` |
| Release (forum label « Release », « Nom de la release », « Title », « Titre ») | Release title, passed as the NZB title. Defaults to the subject. « Title » and « Titre » are aliases of the release, of lower priority. | `title` |
| Group(s) (forum label « Groupe(s) ») | Usenet groups to search in. `a.b.x` is the shorthand for `alt.binaries.x`. | `groups` |
| Reference password (« mot de passe de référencement ») | Content extraction password, optional (a release may have none), typed by the user or prefilled from the `p` of an NZBLNK or the forum password label, in pasted text or a screenshot (ADR 0017); stored encrypted with its queue entry until purged, never logged. | `reference_password`, `nzblnk_password` |
| Poster (forum label « Posteur », feed mapping field `poster`) | Author of the post (the `From` of its articles). A tie-breaker only: it ranks first the candidate posts whose author contains it and never refuses one (R1.7, R24.9). Stored with a manual entry and with an RSS item (default sources `author`, `dc:creator`, R14.25); an NZB file entry has none. | `poster`, `RunSpec.poster`, `ManualEntry.poster`, `rss_items.poster` |
| Application version | Version of the deployed image: the git tag that triggered the CI build, written into `pyproject.toml` and `package.json` (ADR 0009), `dev` otherwise (placeholder `0.0.0-dev`); shown in the "About" dialog. | `ProjectInfo.version`, `read_project_info`, `AboutInfo.version`, `set-version.sh` |
| Author | Author declared in `pyproject.toml` and `package.json` (nyxko-dev), shown in the "About" dialog. | `ProjectInfo.author`, `AboutInfo.author` |
| Post age (forum label « Âge du post ») | Age of the post (« 41 jours, 07h00m »); used to deduce the post day and, as an estimate, the post time. | `post_age` |
| Post time / post timestamp (ADR 0003) | Optional time of the post. `post_timestamp` is an absolute Unix timestamp in seconds (UTC): sent on a run request (converted by the browser from its local date and time) and refines the search window (± 1 h by default, configurable); in a parse answer it is the NZBLNK timestamp or a forum date with an explicit zone such as `29.12.2026 06:17:00 UTC` (both exact), or `now - age` (estimate, warning `post_time_from_age`). `post_time` is the `HH:MM` wall-clock time of a forum date label, without time zone. | `post_timestamp`, `post_time`, `SearchWindow.timestamp`, `TIMESTAMP_MARGIN_HOURS`, `post_time_from_age` |
| Post date / post day (forum label « Date du post ») | Mandatory publication day, `DD.MM.YYYY`, the reference day of the search window unless a post timestamp is known. | `post_date` (API), `day` (`SearchWindow`) |
| Time is in UTC (UI box, R4.13) | Box under the post time saying that the typed post day and time are UTC instead of the browser's time zone; its default is the setting `post_time_utc` (Settings > Search, R4.14). A prefilled exact time is converted along with the box while untouched (R4.15). | `post_time_utc`, `GrabFormValues.postTimeUtc`, `postInstant`, `isPostTimeUtc`, `setPostTimeUtc`, `utcTimestamp`, `postTimestamp` |
| Search window | Interval around a reference date scanned by the direct search. | `SearchWindow` |
| Forum category (forum label « Catégorie ») | Category label read on the forum (« Séries … »). | `category_label` |
| Category target | Download destination: Sonarr, Radarr or none. | `category_target` (`sonarr` / `radarr` / `none`) |
| Category rule | Glob pattern (`*`) on the forum label → target and optional client category. | `CategoryRule` |
| NZBLNK | URI `nzblnk:?t=…&h=…&g=…` describing a Usenet content (nzblnk.info specification). | `Nzblnk`, `parse_nzblnk` |
| Direct search (ADR 0002) | Search that reads the headers of the Usenet groups itself, over NNTP, finds the post and writes its NZB. | `NativeSearchRunner`, `SearchRunner` |
| Label | Tag of a field in the forum text (« Release : »). | `LABELS` |
| Forum label (alias) | Text the forum writes before a value (« Release : »), recognised case, accents and spaces ignored; each field has an ordered list of aliases (the highest one in the text wins: alias priority, R3.20), configurable in Settings > Parsing / Analyse (ADR 0017). | `LabelSettings.fields`, `LABEL_FIELDS`, `LABELS`, `matcher_for` |
| Ignored label (configurable) | Label whose value is never read: it only ends the previous value; the list is configurable (ADR 0017). | `LabelSettings.ignored`, `IGNORED_LABELS`, `IGNORED_KEY` |
| Exclusion | Text or regular expression (case ignored) removed from the parsed values (forum text, OCR and RSS items), applied in list order (ADR 0016). | `ExclusionEntry`, `ExclusionSettings`, `ExclusionSet` |
| Emptied field | Parsed field left empty because the exclusions removed its whole value; flagged by the warning `field_emptied_by_exclusions`. | `ParsedFields.emptied_fields`, `field_emptied_by_exclusions` |
| Parsing preview | Test of unsaved labels and exclusions on a pasted text; nothing saved. | `POST /api/settings/parsing/preview`, `ParsingTestBox` |
| Ignored label | Recognized label whose value is never extracted (e.g. « Taille »). | `IGNORED_LABELS` |
| Password label (ADR 0017) | Forum label (« Mot de passe : ») whose value fills the reference password, never another field; configurable like the other labels (optional field `password`). | `LabelSettings.fields.password`, `PASSWORD_LABELS`, `password_from_labels`, `password_from_label`, `password_label_invalid` |
| Parsing warning | Code flagging an unresolved value, to be corrected by the user. | `ParseWarning` |
| Settings (UI "Settings") | Persistent configuration (Usenet, download clients, categories), encrypted at rest. | `AppSettings` |
| Secret key | Fernet key provided by `MONKARR_SECRET_KEY`, never generated implicitly. | `MONKARR_SECRET_KEY` |
| Public view | Settings as the API may show them: each secret becomes `configured`. | `PublicSettings`, `to_public` |
| Settings update | Partial modification; secrets are write-only. | `SettingsUpdate`, `apply_update` |
| Download progress | State of a sent NZB in the client that holds it (queue, post-processing or history), polled by the UI after the send. | `DownloadProgress`, `DownloadClient.find`, `NzbgetProgressClient`, `sabnzbd_progress` |
| Download client (ADR 0021) | The program that downloads the NZBs Monkarr sends: NZBGet or SABnzbd, behind one interface (send, find, stop). | `DownloadClient`, `NzbgetClient`, `SabnzbdClient`, `DownloadClients` |
| Active client (UI "Active client") | The download client that receives the new NZBs, chosen in Settings > Download client (it becomes active as soon as it is chosen); NZBGet by default. | `DownloadClientSettings.active`, `AppSettings.download_client`, `ClientKind` |
| API profile (UI "Client version", ADR 0023) | The API Monkarr speaks to a download client, one per API, covering one major version (NZBGet 26.x, SABnzbd 5.x) or a range of them (`24.x–26.x`), with the versions that were tested; `auto` follows the version the client reports, or a profile is forced. | `ApiProfile`, `PROFILES`, `api_profile`, `CLIENT_FACTORIES`, `ClientProfileField` |
| Detected version | The version a client reports (NZBGet `version`, SABnzbd `mode=version`), kept in memory for an hour. | `ClientVersionCache`, `DownloadClients.detect`, `clean_version` |
| Version status | How the API profile was chosen: `tested`, `untested`, `unknown_major`, `undetected`, `forced`, `forced_mismatch`; all but `tested` and `forced` are warned about. | `VersionStatus`, `resolve`, `warning_line`, `WARNING_STATUSES` |
| Entry client | The client that accepted an entry's NZB, stored with it: the entry is followed and stopped there even after the active client changed. | `download_client`, `DownloadClients.of_entry` |
| Download id | The client's identifier of a sent NZB, as text: NZBGet's NZBID or SABnzbd's `nzo_id`. | `download_id` |
| Client category | Category name in the download client (Sonarr/Radarr defaults, a rule's or a feed's own). | `client_category`, `resolve_client_category` |
| SABnzbd settings | Host, port, SSL, URL base and the full API key (write-only secret) of SABnzbd. | `SabnzbdSettings`, `SabnzbdUpdate`, `url_base`, `api_key` |
| nzo_id | SABnzbd's identifier of a job, returned by `addfile`. | `valid_nzo_id`, `download_id` |
| Download phase | Simplified stage of a download: `queued`, `downloading`, `paused`, `post_processing`, `completed`, `warning`, `failed`, `deleted`, `unknown`. | `DownloadPhase`, `phase` |
| NZBID | NZBGet's numeric identifier of an appended NZB, returned by the send; stored as the text `download_id`. | `nzbget_id` (NZBGet modules), `nzbid`, `download_id` |
| Search window settings (UI "Search" tab, ADR 0003) | Four saved margins in hours around the reference date: with a post time (`timestamp_hours_back` / `timestamp_hours_forward`, default 1 / 1) and day only (`day_hours_back` / `day_hours_forward`, default 6 / 6). Hours before and after 1 to 168. Also holds the UTC default of the post time (`post_time_utc`, default off, R4.9) and the overview timeout (seconds, default 15) and retries (default 3) of the Usenet requests (R4.11). They only bound the native search (R24.2) and set its request timeout and retries (R24.11). | `SearchWindowSettings`, `AppSettings.search_window`, `WINDOW_MARGIN_HOURS`, `TIMESTAMP_MARGIN_HOURS`, `DEFAULT_OVERVIEW_TIMEOUT` |
| Article window | The search window turned into the first and last article numbers of a group, by a k-ary search on the dates of the headers (R24.2). | `ArticleRange`, `find_article_range`, `locate`, `Bracket` |
| Reference moment | Where the post most likely is: the post timestamp, else noon UTC of the post day; sampling starts nearest to it. | `TimeWindow.reference`, `ArticleRange.reference` |
| Probe / sampling level / sweep | Probe: a small range of articles (1 000) read to look for the name. Level: the probes of one stride, the stride halving from level to level. Sweep: the rest of the window read in chunks once the stride is small (R24.3). | `Level`, `plan`, `PROBE_SIZE`, `SWEEP_STRIDE` |
| Chunk | Range of 25 000 articles read outward from a hit, on both sides, until the post is complete and one chunk without match has been seen on each side (R24.4). | `CHUNK_SIZE`, `GroupSearch` |
| Hit | A header whose subject contains the searched name (case ignored). | `Hit`, `LineMatcher`, `PostAssembler.add` |
| Usenet post (candidate post) | The files and segments that share a header text and a number of files, rebuilt from the hits; complete, acceptable (within the tolerance) or too incomplete (R24.8, R24.9). | `Post`, `PostFile`, `PostAssembler`, `ParsedSubject.post_key` |
| Tolerance | What an incomplete post may lack to be accepted when the window is exhausted: at most 1 file and 1 % of the segments. | `MAX_MISSING_FILES`, `MAX_MISSING_SEGMENTS_PERCENT` |
| Header profile | The commands chosen for a server (subjects, dates, overviews, XFEATURE) after a real test (R24.5). | `HeaderProfile`, `negotiate` |
| Overview | The fields of an article the NZB needs: Message-ID, size in bytes, date and poster (`From`). | `Overview`, `HeaderSource.overviews` |
| Run | One execution of the search for one entry, started by the queue worker; its random id is recorded as the entry's `run_id`. | `RunSpec`, `NativeSearchRunner`, `run_id` |
| Search runner | The contract between the queue worker and the search engine: one run at a time, redacted lines through a sink, an outcome that holds the NZB in memory. A run is refused before it starts when the Usenet provider lacks its host, user name or password. | `SearchRunner`, `RunnerBusyError`, `check_usenet_configured` |
| Run outcome | `succeeded`, `failed`, `cancelled`, `timeout`; turned by the worker into the entry's status and error code. | `RunStatus`, `RunOutcome` (`search_runner.py`) |
| Redaction | Masking (`•••••`) of secrets in the lines of a run. | `Redactor`, `MASK` |
| OCR | Local text recognition (Tesseract `fra+eng`), in memory. | `OcrEngine` |
| Admin account | The single user of the application; user name from `MONKARR_ADMIN_USERNAME`, password stored as an Argon2id hash in the `admin_account` table. | `AuthService`, `admin_account` |
| Session | Server-side, in-memory login state referenced by the `monkarr_session` cookie. | `Session`, `SessionStore` |
| Session token | Random value in the cookie; renewed at login and at password change. | `Session.token` |
| CSRF token | Per-session random value sent back in `X-CSRF-Token` on state-changing requests. | `Session.csrf_token`, `CSRF_HEADER` |
| Idle timeout / absolute lifetime | 24 h without activity / 24 h after login: both end a session; the cookie's `Max-Age` is the time left. | `DEFAULT_IDLE_SECONDS`, `DEFAULT_ABSOLUTE_SECONDS`, `SessionStore.remaining_seconds` |
| Login throttle | Limit on failed authentications (per IP and global, sliding 15 min). | `LoginThrottle` |
| Origin policy | Rule that an unsafe request must come from the application's own origin or an allowed one. | `origin_allowed`, `MONKARR_ALLOWED_ORIGINS` |
| Allowed origins | Extra origins accepted behind a reverse proxy. | `AppConfig.allowed_origins` |
| Content Security Policy | Header restricting what the browser loads; defined in one constant. | `CONTENT_SECURITY_POLICY` |
| Connection test | Sanitized check of the saved Usenet, NZBGet or SABnzbd settings. | `check_nntp`, `check_nzbget`, `check_sabnzbd` |
| Diagnostic code | Fixed code of a connection test outcome (e.g. `too_many_connections`). | `ConnectionDiagnostic` |
| Static export | The built Next.js UI, served from `MONKARR_STATIC_DIR`. | `static_files.py` |
| UI language (locale) | Language of the interface, chosen in the browser (English default and fallback, French; ADR 0010); one JSON messages file per language, listed in one registry; a language marked complete must translate every message. Never affects the API, which answers in English. | `Locale`, `LOCALES`, `LocaleDefinition`, `lib/i18n/messages/<code>.json`, `monkarr.locale` |
| Paste zone | UI area (and page-wide Ctrl+V) receiving a screenshot or forum text. | `SourceInput`, `classifyClipboard` |
| Raw source panel | Side panel showing the OCR/pasted text as plain text, never stored. | `SourcePanel` |
| Secret field | Write-only input: "••••• configured", empty keeps, typing replaces, "Clear" clears. | `SecretField`, `secretDisplay` |
| NZB summary | Counters read from the found NZB (files, segments, bytes, groups...); the worker parses it to validate it before sending (an invalid NZB fails the search). | `NzbSummary`, `summarize_nzb` |
| Entry steps | The five steps the Queue page shows for an entry (four for an NZB file entry, without searching): queued, searching, sending, downloading, done; an entry in error or cancelled stops at the step where it was. Derived from the status and, once sent, the NZBGet phase. | `EntryStep`, `deriveSteps` |
| New download page | The `/grab` page (side menu "New download"): two steps shown by a stepper, ① Source and ② Post details (or NZB file details), "Add to queue" (ADR 0018). | `GrabPage`, `GrabStepper`, `grab.title` |
| Stepper step | One of the two steps of the new download page, shown in the stepper with its number (a check once done), title and one-line summary; only the panel of the current step is shown. | `GrabStepper`, `StepPanel`, `StepState`, `openStep` |
| Page mode | What step ② holds: nothing yet, a search from a source, fields typed by hand, or an NZB file. | `mode` (`none` / `search` / `manual` / `nzb`) |
| Block (of step ②) | Group of search fields shown and marked together: subject, groups, release, when (date and time), category, password. | `FormBlock`, `FORM_BLOCKS` |
| Block mark | "To fix" (missing or invalid value), "To check" (a warning concerns it) or "Detected" (read from the source); the blocks to fix or check are listed first, in an order fixed when the source is read. | `BlockState`, `Attention`, `blockAttention`, `orderBlocks`, `BlockFrame` |
| NZB file | An `.nzb` file the user provides on the new download page (at most 16 MiB); inspected without being stored, then queued and sent to the download client without any search (ADR 0018). | `MAX_UPLOAD_NZB_BYTES`, `inspect_nzb`, `isNzbFile`, `readNzbFile` |
| NZB inspection | Validation of a provided NZB and prefill of the release, password, category and summary; nothing stored. | `POST /api/nzb/inspect`, `NzbInspection`, `NzbPrefill` |
| NZB head | The `name`, `title`, `category` and `password` metas of an NZB head, read for the prefill. | `NzbHead`, `read_head` |
| Guessed category | Target deduced from the release name when the NZB names no matching category: season or episode marker → Sonarr, year → Radarr, else none. | `guess_target`, `target_source`, `nzb_category_guessed` |
| NZB fingerprint | SHA-256 of a provided NZB, compared with the queue to flag a duplicate (never a refusal). | `nzb_sha256`, `find_nzb`, `DuplicateNzb`, `nzb_duplicate` |
| NZB file entry | Queue entry of source `nzb`: a manual entry holding the provided NZB encrypted until purge; sent to the download client without search. | `source = "nzb"`, `NzbEntry`, `ItemStore.add_nzb`, `nzb_enc`, `POST /api/queue/nzb` |
| Entry log | Redacted search lines of a queue entry, read from the last line number every 2 s while the entry is active and expanded. | `QueueLog`, `useQueueLogs`, `QueueLogs` |
| Step 1 state | Mode, open step, form values, warnings, source text/OCR, screenshot preview, NZB file and status, "Jump the queue" switch, kept above the new download page and reset by a successful "Add to queue". | `GrabStateProvider`, `useGrabState` |
| Database | SQLite file holding the settings, the admin account, the feeds, the queue entries and their logs. | `monkarr.db`, `Database` |
| RSS feed (feed) | A forum RSS 2.0 source of Usenet items, fetched by Monkarr; header values are secrets. | `rss_feeds`, `Feed`, `FeedWrite` |
| Feed item (item) | One entry of a feed (release, file name, groups, password, date); it is also the queue entry of the indexer. | `rss_items`, `ParsedItem`, `RssItem` |
| Feed entries (UI "Entries") | Number of a feed's items in the database, in total and by stage: indexed, in progress (queued, searching, sending), sent, failed (error, cancelled); hidden entries included. | `item_stats`, `FeedItemStats` |
| Dedup key | Identity of an item inside its feed: the `guid`, else a hash of link, title and file name. | `dedup_key` |
| API key (indexer) | Secret that authenticates Prowlarr/Sonarr/Radarr on the Newznab routes; shown once, stored as a SHA-256 hash. | `api_key_hash`, `ApiKeyService`, `verify_api_key` |
| Byparr | Cloudflare-solving service used in cookie mode to fetch a protected feed; one URL in Settings > Byparr, each feed choosing to use it or not. | `use_byparr`, `ByparrSettings`, `AppSettings.byparr.url`, `byparr_not_configured` |
| Item size | File size of a feed item in bytes, read through the optional `size` mapping field (bytes or a number with a unit, base 1024) and advertised to Newznab only when known. | `size`, `parse_size`, `rss_items.size` |
| Feed refresh | Fetch, parse and upsert of a feed, at most one at a time per feed and not more often than the cache duration. | `FeedRefresher`, `rss_cache_seconds` |
| Queue item | RSS item that was grabbed through Newznab (status other than `indexed`, not removed); the `rss_items` table is the persistent queue. | `QueueItem`, `QueueEntry`, `QueueStore` |
| Queue status | `indexed`, `queued`, `searching`, `sending`, `sent_to_client`, `error`, `cancelled`. | `rss_items.status` |
| Sending time (UI "Sending") | When a queue entry moved to `sending`: its NZB is found (or provided) and its send to the download client starts; the second time of the Queue page, between "Queued" and "Finished". | `sending_at`, `QueueStore.mark_sending`, `queue.time.sending` |
| Placeholder NZB | Valid one-file NZB answered by the trigger link so Sonarr/Radarr accept the grab; the real NZB is found later and sent to the download client. | `placeholder_nzb` |
| Trigger | Newznab download link of an item (`/newznab/trigger/{id}?apikey=`) that queues it. | `QueueStore.trigger` |
| Queue worker | The single task that processes queued items one at a time. | `QueueWorker` |
| Manual entry | A request added from the new download page ("Add to queue"): a queue entry of source `manual`, without feed, searched and sent to the download client without review; its password is stored encrypted until the entry is purged (ADR 0013). | `source = "manual"`, `ManualEntry`, `ItemStore.add_manual`, `POST /api/queue` |
| Source (of an entry) | Where a queue entry comes from: `rss` (a feed item grabbed through Newznab), `manual` or `nzb` (a provided NZB file). | `source`, `QueueSource` |
| Priority ("Jump the queue") | Flag of an entry: it is processed right after the one in progress, before the other waiting entries; it never interrupts a run. Retries keep it. | `priority`, `QueueRequest.priority`, `claim_next` |
| Queue log | Redacted search lines (and a few fixed worker lines) of an entry, numbered by `seq` across attempts, capped at 2000 lines per attempt then one truncation line, with an `--- attempt N ---` separator on a retry; deleted with the entry. | `queue_logs`, `QueueLogStore`, `LogWriter`, `GET /api/queue/{id}/logs` |
| History days | Settings > Queue: how long finished manual and NZB file entries and their logs are kept (1 to 365, default 30); RSS entries follow their feed retention. | `AppSettings.queue.history_days`, `QueueSettings` |
| Feed retention (UI "Keep entries (days)", ADR 0022) | Days a feed keeps its `indexed` items no longer seen and its finished entries (0 to 365, default 30; 0 = for ever). | `retention_days`, `Feed.retention_days`, `purge_stale`, `purge_finished` |
| Queue error code | Fixed code of a failed item (`nzb_not_found`, `search_failed`, `search_timeout`, `client_failed`, `client_not_configured`, `usenet_not_configured`, `no_post_date`, `post_date_in_future`, `item_invalid`, `item_incomplete`, `interrupted`, `internal_error`). | `ERROR_CODES` |
| Removed item | Finished queue item hidden from the queue view, kept until the 30-day purge. | `hidden_at` |
| Field mapping (ADR 0015) | Per-feed configuration saying which element or attribute of an RSS item feeds each of the 13 item fields; default = the original fixed element names. | `Feed.mapping`, `FeedWrite.mapping`, `default_mapping`, `rss_feeds.mapping` |
| Source (of a field mapping) | One expression `[prefix:]name[attr=value]@attr` designating an element (text) or an attribute among the direct children of `<item>`; sources of a field are tried in order. | `Source`, `parse_source`, `matched` |
| Settled download | A sent entry whose download outcome is known and no longer followed: its phase is final (`completed`, `warning`, `failed`, `deleted`) or its client no longer has it (gone). | `FINAL_PHASES`, `QueueStore.clear_finished` |
| Gone download | Sent entry whose id its client knows neither in its queue nor in its history (e.g. cleaned by Sonarr/Radarr "Remove completed"); it keeps its last phase and snapshot. | `download_gone_at`, `QueueItem.download_gone` |
| Download monitor | Task of the queue worker that reads the entries' clients every 15 s for the sent entries not settled (sent less than 7 days ago) and stores phase and snapshot. | `DownloadMonitor`, `download_phase` |
| Download snapshot | Last `DownloadProgress` read from the entry's client, stored on the entry (at most 64 KiB); answered with `saved: true` once the client forgot the NZB. | `download_snapshot`, `DownloadProgress.saved` |
| Duplicate deletion (ADR 0019) | NZBGet history status of an NZB its duplicate check deleted: `DELETED/COPY`, `DELETED/DUPE` or `DELETED/GOOD`; stored on the entry from the download progress. NZBGet only: SABnzbd duplicates cannot be forced (ADR 0021). | `DUPLICATE_DELETIONS`, `download_final_status`, `QueueItem.download_final_status` |
| Forced re-download (UI "Force download") | Requeue of a sent entry deleted as a duplicate: searched (or its NZB file re-sent) again and appended with the duplicate mode `FORCE`, until it is sent. | `POST /api/queue/{id}/redownload`, `QueueStore.force_redownload`, `force_duplicate`, `AppendRequest.force_duplicate`, `canRedownload` |
| Stop (a download) (UI "Stop", ADR 0020) | Cancellation of a sent entry whose download is not over: its client deletes it (NZBGet `GroupDelete`, or `PostDelete` during post-processing; SABnzbd queue delete, or `cancel_pp`), then the entry is `cancelled`; Retry searches and sends it again. An NZB NZBGet accepts after the entry was cancelled while sending is deleted the same way. | `POST /api/queue/{id}/cancel`, `stop_download`, `stop_command`, `QueueStore.cancel_download`, `canStopDownload`, `download_stop_failed` |
| Clear finished | Hides every finished queue entry at once (UI "Clear finished"). | `POST /api/queue/clear`, `ClearResult` |
