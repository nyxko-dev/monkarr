# Business rules

All example data is fictitious; addresses use `.invalid`.

## R1 — Search fields

- **R1.1** The subject, at least one group and the post date are mandatory for a search, whatever its source (screenshot, forum text or fields typed by hand). An NZB file needs no search and none of these fields (R22). The reference password is **optional** (a release may have none, ADR 0001): absent, `null` or empty means "no password" and nothing password-related is passed on (no `password` meta in the NZB, no `*unpack:password` parameter, `reference_password_set` is `false`).
- **R1.2** The release defaults to the subject if it is absent or empty.
- **R1.3** Each text field is at most 300 characters long and contains no control characters. The source text (pasted or OCR) allows line breaks and tabs and is at most 20,000 characters long.
- **R1.4** The category target belongs to the allowlist `sonarr` / `radarr` / `none`; `none` by default.
- **R1.5** On a run request, the post date is strictly `DD.MM.YYYY` (two-digit day and month, year 19xx/20xx); the post age is not a run field (it only serves to prefill the date).
- **R1.6** Error messages never echo the entered value. The API serializes validation errors without the input (`include_input=False`).
- **R1.7** The poster (author of the post) is optional. It is a tie-breaker only: when several candidate posts match the name, the search ranks first the posts whose author contains it (R24.9); it never refuses a post. A search request carries it (`RunRequest.poster`, at most 300 characters, no control character like the other text fields, R1.3), the new download page sends the one read from the source, and a queue entry stores it (`rss_items.poster`): a manual entry the one of its request, an RSS item the one its feed mapping reads (R14.25), an NZB file entry none (no search). It is not a secret, but it is shown nowhere else than the poster line of step ②.
- **R1.8** When there is a reference password it is passed exactly as typed: it is never trimmed or otherwise altered (only a non-empty but blank password, i.e. spaces only, is refused). Plain text fields are trimmed.

## R2 — Groups

- **R2.1** The `a.b.` prefix is replaced by `alt.binaries.`; names are lowercased.
- **R2.2** A valid group is made of at least two components separated by dots (letters, digits, `+`, `-`, `_`). No arbitrary fragment is accepted.
- **R2.3** Deduplication after normalization, keeping the order of first appearance.
- **R2.4** At most 10 groups per search.
- **R2.5** On manual entry, an invalid group is an error; during parsing, it is dropped with a warning.

## R3 — Common parser (pasted text and OCR)

- **R3.1** A valid NZBLNK (`t` and `h` present, valid components) takes precedence over labels for the fields it carries; the other fields still come from the labels. A malformed NZBLNK is ignored with a warning. The URI is never opened.
- **R3.2** Labels are recognized regardless of accents and case, followed by `:` (or `;`, `：`); spaces between the words of a label are optional (OCR glues words: « dansles groupes »). A value extends up to the next label.
- **R3.3** For simple fields, the value is cut at line breaks **and at tabs** (text copied from a forum table puts each cell after a tab) and only the first non-empty piece is kept; spaces, `/` `|` separators and copy-icon glyphs are removed **at the edges only**.
- **R3.4** `Groupe(s)` values may span several lines; they are split, cleaned and validated according to R2.
- **R3.5** « Langues » is display only. « Titre » and « Title » are not a field of their own: they are aliases of the release (R3.20).
- **R3.6** The parser (`ParsedFields`) **never** produces a password; ignored labels only end the previous value. The reference password is read apart (`POST /api/parse`, pasted text **and** screenshot, from the OCR text the parse kept; ADR 0017), in this order: (1) the `p` parameter of a valid NZBLNK that was used (`source = "nzblnk"`), answered as `reference_password` with the warning `password_from_nzblnk`; an unusable `p` (repeated, blank, too long, control characters) is dropped with `nzblnk_password_invalid`; (2) otherwise the value of the first **password label** (`labels.fields.password`, R3.19), answered as `reference_password` with the warning `password_from_label`. Both warnings ask the user to proofread the value; for a screenshot the hint also says that the text recognition may misread characters. The NZBLNK `p` winning means no `password_from_label` warning. The value is never logged and stored only with the queue entry (R18.3).
- **R3.7** An ambiguous or invalid value stays unresolved with a warning; nothing is guessed.
- **R3.8** When a label is repeated, the first occurrence is kept.
- **R3.9** Lines placed directly before the `Groupe(s)` label, without a label of their own and containing **only** valid group names (copy artifacts aside), are attached to the groups, first in the list. This recovers the first group of a forum where the label is vertically centred between several group lines (OCR emits that line before the label). The value line of the previous field and lines following an ignored label are never used.
- **R3.10** Screenshot reading: the image is converted so that coloured text contrasts like black text, inverted when the background is dark, upscaled when small, contrast-stretched. If the subject or the groups are still missing, a second OCR pass recognises each word separately and rebuilds the lines by position; it is kept only if it resolves strictly more key fields (subject, groups, release, post date, category), and the source text shown is the one the fields come from.
- **R3.11** When the subject comes from a screenshot and contains `I`, `i`, `L`, `l`, `0` (zero), `O` or `o`, the warning `subject_ambiguous_characters` asks the user to compare it with the forum, and these characters are highlighted under the subject: I/l are identical in forum fonts, OCR confuses I with i, l with L and 0 with O/o, and one wrong character finds nothing. The digit `1` is not flagged. Pasted text is never flagged.
- **R3.12** The forum labels recognized for each field and the ignored labels are **configurable** (ADR 0017, Settings section `labels`, UI tab "Parsing"). Defaults are the built-in lists (`LABELS`, `PASSWORD_LABELS`, `IGNORED_LABELS`); a database without the section reads them. The password labels (`Mot de passe`, `Mot-de-passe`, `MDP`, `Password`, `Pass`) are the default aliases of the field `password` (R3.19), not ignored labels. The label regex is built from the saved labels with the rules of R3.2 (folding, flexible spaces, optional `(s)`, longest label first), cached by content and rebuilt when the labels change. Scope: forum text and OCR only (RSS feeds have their own mapping, R14.14).
- **R3.13** Label validation (422, located on `["body","labels","fields",<field>,<index>]`, `["body","labels","fields",<field>]` or `["body","labels","ignored",<index>]`, never echoing a label): an alias is 1 to 80 characters (`string_too_short` / `string_too_long`), without control character (`labels_control_character`), without `:` `：` `;` (`labels_separator`) and not blank (`labels_blank`); at most 20 aliases per field and 100 ignored labels (`too_long`); `subject` and `groups` need at least one alias (`labels_required`, located on the field); the same alias, compared after the parser's folding (case, accents, spaces), cannot be used by two different lists among the ten fields and the ignored labels (`labels_duplicate`, located on the later one). The same alias spelled twice **inside one list** is accepted (the defaults hold « Categorie » next to « Catégorie »). The other fields may have no alias: they are then never extracted. Both parts of `labels` (`fields` with the ten keys, `ignored`) must be given; the section replaces the saved one.
- **R3.14** Exclusions (ADR 0016, Settings section `exclusions` = ordered `entries: [{pattern, regex}]`, empty by default) remove noise from parsed values: entries apply in list order; an exact entry removes every case-insensitive occurrence of its text, a regular expression (Python `re`, `IGNORECASE`) removes every match. When something was removed, runs of white space are collapsed and the edges trimmed like R3.3; a value left empty is absent. A value that no entry touched is returned **unchanged** (a header with two spaces in a row stays exact). Patterns are only set by the authenticated admin and never logged.
- **R3.15** In the forum text / OCR parse the exclusions apply to the extracted **subject, release, each group and forum category label**, after label detection (labels are never damaged) and before the category rule is resolved. They never apply to the reference password (R3.6, R3.19), the dates, the post age, the poster, the languages, the NZBLNK values or what the user types in the form. A group left empty or invalid is dropped. A value emptied by the exclusions stays empty (a release falls back to the subject, R1.2), the warning `field_emptied_by_exclusions` is added and `emptied_fields` lists the fields concerned (`subject`, `title`, `groups` when no group is left, `category_label`); fields an NZBLNK supplies are not reported.
- **R3.16** Exclusion validation (422, located on `["body","exclusions","entries",<index>,"pattern"]`): 1 to 200 characters (`string_too_short` / `string_too_long`), no control character (`exclusion_control_character`), at most 100 entries (`too_long` on `["body","exclusions","entries"]`); a regular expression must compile (`exclusion_invalid_regex`) and must not match the empty text (`exclusion_empty_match`). Unknown keys are refused (`extra_forbidden`). The same text is valid as an exact entry.
- **R3.17** `POST /api/settings/parsing/preview` `{text, labels?, exclusions?}` runs the parse of R3.12 to R3.16 with the given (unsaved) labels and exclusions, the saved ones for an absent part, and answers like `POST /api/parse` (`fields`, `warnings`, `emptied_fields`; `ocr_text` null) plus the `reference_password` the tested labels give (R3.19; the NZBLNK `p` is not looked at). Nothing is saved, nothing leaves the server, the text is never logged; the unsaved values are validated like a save (422 with the same locations).
- **R3.18** UI (tab "Parsing" / "Analyse"): per field (the optional "Reference password" included, with a note that its value fills the reference password and is never logged) an ordered list of aliases (one per line, move up/down, add, remove; subject and groups marked required; under each list the hint "When several labels are in the text, the highest one wins."), the ignored labels, the exclusions (pattern in monospace, "Regular expression" checkbox, move up/down, remove, add), "Reset to defaults" per section (labels, ignored labels, exclusions = empty list), a test box showing the fields, the reference password found (masked, with a reveal toggle) and the translated warnings of the unsaved values, and one Save. The browser repeats the length, count, required, separator and duplicate checks; a regular expression the browser cannot read, or matching the empty text, is only a hint (the server's Python compile decides).
- **R3.19** Password label (ADR 0017): `labels.fields.password` is an optional list (at most 20 aliases, same validation as R3.13); its default aliases are `Mot de passe`, `Mot-de-passe`, `MDP`, `Password`, `Pass`. The value is the first non-blank line after the password label that wins (R3.20), edges trimmed, an inline separator removed (a `/` or `|` at the end preceded by a space, or alone, e.g. `Mot de passe : abc / Posteur : …` → `abc`; one glued to the password is kept) and otherwise kept as written (no exclusion, no space collapsing); an empty value gives nothing; an unusable NZBLNK `p` falls back to the password label (both warnings shown); a value longer than 300 characters or with a control character is refused with the warning `password_label_invalid` (another password label is not tried). A text whose only label is a password label is still `source = "none"`.
- **R3.20** Alias priority (ADR 0017): each field has an ordered list of aliases, the default release list being `Release`, `Nom de la release`, `Title`, `Titre`. When several aliases of the same field are in the text, the value of the alias **highest in the list** wins, wherever it is in the text; among occurrences of that alias the first one with a value wins, and an alias without any value gives way to a lower one that has one. A lower alias is still a label: its value is not read for the field, but it ends the previous value (R3.2) and never leaks into it. This holds for every field, the reference password label included (R3.19). The groups are not merged across aliases: only the lines of the winning `Groupe(s)` label count (with the orphan lines OCR put just before that label, R3.9). The test box (R3.17) follows the unsaved order; the UI lets the user move each alias up or down (R3.18).
- **R3.21** Settings saved with the former display-title field (`labels.fields.titre`) still load: its aliases are appended to the release list when the settings are read, after the release aliases, skipping those already there (same folding as R3.13), and only as many as fit in the limit of 20 aliases (the release aliases stay first, the extra ones are dropped); the `titre` key disappears at the next save. The API itself refuses a `titre` field.

## R4 — Age, date and search window

- **R4.1** The age is written as `<number><unit>` parts (weeks, days, hours, minutes; French or English) separated by spaces, commas or « et ». Any other form is refused. A zero age or an age greater than 9000 days is refused.
- **R4.2** Dates read by the parser: `DD.MM.YYYY` (or `/`, `-`), `YYYY-MM-DD`, with an optional `HH:MM` or `HH:MM:SS` time (on all the formats), itself followed by an optional explicit zone: `UTC`, `GMT`, `Z` or an offset `+HH:MM`, `-HH:MM`, `+HHMM` (case ignored; an hour over 23, a minute or second over 59, an offset over 23:59 or any other zone name makes the date invalid). Without a zone a time is kept as a wall-clock `post_time` (`HH:MM`, seconds dropped, no time zone: the browser reads it in its own zone, or as UTC when the box of R4.13 is checked, R4.6). With a zone the value is an exact instant, converted to UTC: it gives a post timestamp like an NZBLNK one (R4.3) and its UTC day is the post day. In an NZBLNK, `d` also accepts a Unix timestamp (kept exactly as `post_timestamp` when it has 10 digits). Dates without a time zone are interpreted as UTC.
- **R4.3** The parser prefills the post day by priority: NZBLNK `d`, else a date label, else deduced from the age: UTC day of `now - age` (e.g. « 41 jours, 07h00m » on 2026-01-15 12:00 UTC → `05.12.2025`). The post time is prefilled independently, by priority (ADR 0003): NZBLNK `d` given as a Unix timestamp → `post_timestamp` (exact); else a date label with an explicit zone → `post_timestamp` (exact, no warning, the post day is the UTC day of that instant; an instant more than one hour after `now` is dropped with `post_date_in_future`); else a date label with a time and no zone → `post_time`; else a parsed age → `post_timestamp = now - age` rounded down to the minute, with the warning `post_time_from_age` (R4.7). Pasted text and screenshots behave the same (R3.11 only concerns the subject).
- **R4.4** A post day later than the UTC day of now plus one day (tolerance for the user's time zone) is refused (`400 post_date_in_future`). A post timestamp later than now plus one hour (clock skew) is refused the same way, with the same code.
- **R4.5** Without a post timestamp, the search window is the post day: from midnight UTC of that day minus `day_hours_back` to midnight UTC of the next day plus `day_hours_forward` (the margins of R4.9, default 6 h each: day − 6 h to day + 30 h). The reference moment of the post is noon UTC of that day. There is no default window: without a post date no search is launched.
- **R4.6** With a post timestamp (`RunRequest.post_timestamp`, Unix seconds UTC, converted by the browser from the typed day and time: read in the browser's time zone, or as UTC when the user checked "Time is in UTC", R4.13), the window is `timestamp − timestamp_hours_back` to `timestamp + timestamp_hours_forward` (margins of R4.9, default 1 h each) and the timestamp is the reference moment; no extra 24 h is added. `post_date` stays mandatory.
- **R4.7** A time deduced from the post age is an estimate: the parser always flags it with the warning `post_time_from_age` so the user checks it. A date label without a time (or an NZBLNK day) keeps its day; the age timestamp is only provided if its UTC day is at most one day from that day, otherwise no timestamp is provided (no extra warning). A date label with a time, with or without a zone, or an NZBLNK timestamp, wins over the age (no warning). An NZBLNK day of another day than the label drops the label's time or instant.
- **R4.8** A post timestamp must be an integer of ten digits, 1 000 000 000 to 9 999 999 999 (`^[1-9]\d{9}$`), else `422` with the error type `post_timestamp_out_of_range`; and the UTC day of the timestamp must be at most one day from `post_date` (local day versus UTC day), else `422` with the error type `post_timestamp_mismatch`. The error `details[].type` carries these codes.
- **R4.9** The margins of the search window are settings (`search_window`, ADR 0003): `timestamp_hours_back` and `timestamp_hours_forward` (with a post time, defaults 1 and 1), `day_hours_back` and `day_hours_forward` (day only, defaults 6 and 6). They are read from the saved settings when a run is launched; they only bound the search, which turns them into article numbers (R24.2). A missing value reads as its default. The section also holds `post_time_utc` (boolean, default false; a missing value reads false): whether the New download page checks "Time is in UTC" by default (R4.14). The server never reads it. The section holds no secret: the public view shows the values.
- **R4.10** Bounds of the margins: hours before and hours after 1 to 168; whole numbers only (0 is refused). A margin of 0 saved earlier reads as 1 (database migration v4). A partial update keeps the margins it does not mention; an invalid value is a `422` that does not echo it, and nothing is saved.
- **R4.11** The Usenet requests of the search are settings too (`search_window.overview_timeout`, default 15 s, and `search_window.overview_retries`, default 3; ADR 0002): the timeout is how long a server may stay silent on a command before its connection is dropped, and the retries are how many times a command is tried, each time on another connection (R24.11). They are read at launch time; a missing value reads as its default.
- **R4.12** Bounds: overview timeout 1 to 300 seconds, overview retries 1 to 10, whole numbers; 0 is refused. Same error behaviour as R4.10 (`422`, value not echoed, nothing saved, partial update keeps the others). The number of connections stays in the Usenet settings (R8.1).
- **R4.13** On the New download page, a box "Time is in UTC" under the post time says how the typed day and time are read: checked, as UTC (`post_timestamp` = that UTC instant); unchecked, in the browser's time zone. The `post_date` sent stays the typed day (tolerance of R4.8 unchanged). `post_time_utc` accepts booleans only: any other value is a `422` that does not echo it, nothing is saved, and a partial update keeps the other values (as R4.10).
- **R4.14** The box starts at the saved `post_time_utc` (unchecked while the settings load or cannot be read) and never overrides a choice the user already made. The choice belongs to the New download state: kept when leaving the page, reset to the saved default by a successful "Add to queue" and by a new source.
- **R4.15** A time given as an exact instant (NZBLNK Unix timestamp, or the estimate from the age) is written into the day and time fields in the zone the box currently says. Toggling the box while the day and time are still exactly that prefill rewrites them in the other zone, so the instant stays the same. Once the day or time was edited, or when the time is a wall-clock `post_time` from a forum date label (no zone), toggling only changes how the typed text is read: the instant changes.
- **R4.16** The hint under the post time, for a window shorter than 24 h, is three lines: "Searches from", the window in the browser zone with its offset (`HH:MM to HH:MM UTC+01:00`), then the window in UTC (`HH:MM to HH:MM UTC`), whatever the box says; the browser line is left out when the browser offset at that moment is `+00:00`. Wider windows and the no-time hint keep their single sentence.

## R5 — Categories

- **R5.1** Initial rules: `*Séries*` → Sonarr, `*Films*` → Radarr (the keyword may appear anywhere in a forum path such as « Vidéos >> Séries VF »); editable in Settings > Categories. Saved settings keep their own rules: « Restore default rules » applies these.
- **R5.2** Patterns are globs (`*` is the only wildcard), matched against the **entire** label ignoring accents and case; the first matching rule wins. No regular expressions.
- **R5.3** An unknown label is never classified automatically: the target is left for the user to choose.
- **R5.4** The client category (NZBGet or SABnzbd, R23.4) is the one from the rule matching the forum label passed at launch (`category_label`) if that rule specifies one and targets the chosen target, otherwise the name configured for Sonarr/Radarr; `none` or an empty name → sent without a category.

## R6 — Search runs and NZB retrieval

- **R6.1** Direct search only: a run reads the headers of the Usenet server itself (R24) and never uses a search engine website or an indexer. There is no fallback to another engine.
- **R6.2** A run is refused if the Usenet provider is incomplete (host, user, password): the entry fails with `usenet_not_configured` before anything is opened, and the launch route answers 409. 
- **R6.3** The Usenet credentials are only sent to the server (`AUTHINFO`), never written in a file, an error or a log; an NNTP command containing a line break is never sent (no command injection), and the reply text of the server never reaches an error or a log.
- **R6.4** A run is built from the validated fields of R1 and the settings read at launch time (R4.9, R8.1): subject, release title, groups in order, optional reference password, window, and the client category that only serves the send (R5.4). A post day or timestamp in the future is refused before the run (R4.4).
- **R6.5** Only one run at a time (Usenet connection quota). The queue worker is the only starter of runs (R16.1, ADR 0013): it handles one entry at a time, so a second run can never start.
- **R6.6** A run starts no process and writes nothing to disk: its connections and the NZB live in memory. Every connection is closed in every case: success, failure, timeout, cancellation.
- **R6.7** Configurable maximum duration (15 min by default, `MONKARR_RUN_TIMEOUT_SECONDS`): a run over it stops and ends `timeout`; cancelling the entry cancels the run at once, which closes its connections. A run ends `succeeded` only with an NZB that passes R6.13.
- **R6.8** A run has a random identifier, recorded as the `run_id` of its queue entry and used only to stop it when the entry is cancelled (R16.6). No route reads or follows a run: its output is the entry's log (R17.2).
- **R6.9** A run ends `succeeded`, `failed`, `timeout` or `cancelled`; the worker turns that into the entry's status and error code (R16.4) and the log ends with a fixed line (R17.2).
- **R6.10** The groups are searched one by one, in the order given, each selected by its own `GROUP` command (R24.10); a group name never holds a space (R2.2).
- **R6.11** The search only retrieves the NZB: it is built in memory and returned to the worker, which sends it (R16.3). The search never contacts a download client; the reference password is only written in the `password` meta of the NZB (R24.12), never in a log.
- **R6.12** The NZB is at most 64 MiB (`MAX_NZB_BYTES`); a larger one makes the run `failed` ("Search failed: The NZB is too large").
- **R6.13** The NZB is parsed with a size cap; any DOCTYPE or entity declaration is refused, except one external DOCTYPE header before the root, whatever its name and identifiers (`<!DOCTYPE nzb>`, `PUBLIC "<id>" "<url>"` or `SYSTEM "<url>"`, any value), as long as it has no internal subset `[...]`: it is cut off before parsing and its DTD is never fetched; an internal subset, an entity declaration or a second DOCTYPE is refused; the namespace `http://www.newzbin.com/DTD/2003/nzb` (or its `https://` spelling) is optional. It applies to a found NZB and to an NZB file provided by the user (R22.2). An invalid NZB makes the run `failed` with a code (`nzb_invalid`, `nzb_forbidden_xml`) and nothing is sent; the NZB the search writes has the canonical header (R24.12).

## R7 — Secrets

- **R7.1** Every line of a run is sanitized **before** it is stored in the entry log: ANSI sequences and control characters removed, each secret (reference password when there is one, Usenet credentials; an empty value is never treated as a secret) and its URL-encoded variants replaced by `•••••`, lines capped at 500 characters. The lines of the search are fixed formats that hold no secret in the first place (R24.13); the masking is a second line of defense.
- **R7.2** Settings live in the SQLite database `monkarr.db` (ADR 0004), one row per field. Every secret (`usenet.password`, `nzbget.password`, `sabnzbd.api_key`; `SECRET_FIELDS`) is encrypted on its own (Fernet) with `MONKARR_SECRET_KEY`, which is mandatory: never generated implicitly, clear error if missing, invalid or not matching the stored data (a canary row detects a wrong key even when no secret is stored). A secret never appears in clear on disk.
- **R7.3** `monkarr.db` is 0600 within a 0700 directory, written in transactions (a failed write rolls back); default values for every field or section that has no row.
- **R7.4** Write-only secrets: absent or `None` keeps the value, a value replaces it, `clear_password` deletes it (both together are refused). The public view only returns `configured: true/false`.
- **R7.5** The reference password (when there is one, R1.1) is held in memory for the duration of a run. A manual entry stores it encrypted like an RSS item password (R14.6, R13.3) until the entry is purged (R18.2); it is never logged, never returned by the API and its text representation is masked.
- **R7.6** The `search_window` settings section is not secret: it is stored in clear with the other non-secret settings and shown as is in the public view.
- **R7.7** The admin password is only stored as an Argon2id hash in `admin_account` (single row), never in a reversible form, never the password; a silent re-hash with stronger parameters keeps the password change date.

## R8 — Settings

- **R8.1** Host: hostname or IP address, without scheme, port or space; port 1 to 65535; connections 1 to 100.
- **R8.2** Default values: Usenet port 563, SSL enabled, 4 connections, search window margins 1 h / 1 h with a post time and 6 h / 6 h for a day only (R4.9), overview timeout 15 s and 3 retries (R4.11); active download client NZBGet (R23.1); NZBGet `nzbget:6789`, without SSL; SABnzbd `sabnzbd:8080`, without SSL, no URL base (R23.2); categories `tv` (Sonarr) and `movies` (Radarr); R5.1 rules.
- **R8.3** Settings validation errors never echo the entered value.
- **R8.4** Settings sections `labels` and `exclusions` (R3.12 to R3.16) are replaced as a whole by an update (a part missing is a 422 `missing`); an update of another section keeps them. A saved change of the exclusions makes the next refresh of every feed read it again (R14.22).

## R9 — OCR

- **R9.1** Image of at most 10 MB, PNG, JPEG, WebP, BMP or GIF format (first frame), at most 25 million pixels; otherwise refused with a stable error code.
- **R9.2** The image stays in memory: validated by Pillow, re-encoded as grayscale PNG, passed to `tesseract stdin stdout -l fra+eng` through standard input. No file on disk.
- **R9.3** At most 2 concurrent OCRs; maximum duration; errors are sanitized (neither the image nor Tesseract's output).
- **R9.4** The OCR text is cleaned (control characters removed) and capped at 20,000 characters; it is never logged or kept.

## R10 — Authentication and sessions

- **R10.1** A single administrator account. The initial password comes from the environment at the first start only, is hashed with Argon2id and stored as a hash in the encrypted store; the plaintext is never written to disk. Once a hash is stored the environment password is ignored. A first start without a valid initial password (5 to 300 characters) fails with a clear message.
- **R10.2** A failed login always gives the same answer (same status and message) for a wrong user name and a wrong password, and always costs one hash verification (dummy hash for an unknown user).
- **R10.3** Failed attempts are throttled: 5 per client IP and 30 globally per sliding 15 minutes; beyond, 429 with `Retry-After`, even for the right password. A failure also costs a fixed 0.5 s pause. A success clears the IP's failures. A wrong current password on a password change counts like a failed login; a policy refusal does not.
- **R10.4** The session is server-side (in memory), identified by a random token in the `monkarr_session` cookie: `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age` = the whole seconds left before the session's absolute lifetime ends (it survives a browser restart, a rotated session keeps the same end), `Secure` according to `MONKARR_COOKIE_SECURE` (`auto` = https request).
- **R10.5** A session expires after 24 h without activity or 24 h after its creation. A new token is issued at login (the replaced session is destroyed) and at password change; logout destroys the session.
- **R10.6** New password: confirmation identical, 5 to 300 characters (ADR 0005), no control character, different from the current one, current password verified. A change invalidates every other session. The change is made from the account menu ("Change password" dialog).
- **R10.7** Logs and error responses never contain a submitted user name or password.

## R11 — API protection

- **R11.1** Every route except login, `GET /api/auth/session`, `/healthz` and the static UI requires a valid session (401 otherwise).
- **R11.2** Every POST/PUT/PATCH/DELETE except login requires the header `X-CSRF-Token` equal to the session's token (403 otherwise). The token changes with the session token.
- **R11.3** Every unsafe request (login included) must come from the application's own origin or from `MONKARR_ALLOWED_ORIGINS`: `Origin` if present, else `Referer`; a request with neither is refused (403).
- **R11.4** Error responses are `{"error": {"code", "message"}}`; a 422 only holds the location, type and message of each error, never a submitted value. A 500 never gives details.
- **R11.5** Every response carries the security headers (CSP, which refuses inline styles, `nosniff`, `no-referrer`, `DENY` framing, minimal permissions policy); `/api` responses are `no-store`.
- **R11.6** Request bodies are capped (1 MiB; 10 MiB + framing for the image upload) and an unknown `/api/*` path is a JSON 404, never the UI.
- **R11.7** The access log only has the method, the route template, the status and the duration; the content of requests (text, image, OCR output, passwords) is never logged.
- **R11.8** Launching a manual search (`POST /api/queue`) answers 201, 400 if the post date is in the future, 409 if Usenet or the active download client is not configured, 422 for invalid fields (R13.1, R13.2). A run is stopped through the cancellation of its entry only (R16.6); no route reads or follows a run (ADR 0013).
- **R11.9** The image sent to `/api/parse` is read in memory with a hard cap of 10 MB and never written to disk; an unsupported type is refused (415, 400, 413).
- **R11.10** The static UI never serves a file outside its directory (`..`, backslashes, NUL, dotfiles, symlinks leaving the directory); an unknown path gets `404.html` with status 404.

## R12 — Connection tests

- **R12.1** The tests use the saved settings and return only `ok`, a fixed `diagnostic_code` and a fixed message (plus the sanitized NZBGet or SABnzbd `version`): no server text, no response body, no credential.
- **R12.2** The Usenet test verifies the TLS certificate and the host name when SSL is on, authenticates with `AUTHINFO` and sends `QUIT`; reply `502` is reported as "too many connections", `481`/`482` as an authentication failure.
- **R12.3** The NZBGet test calls `version` over JSON-RPC with basic auth and reports a 401/403 as an authentication failure; redirects are not followed.
- **R12.4** The tests (Usenet, NZBGet, SABnzbd R23.12) have a timeout and report timeouts, refused connections, unreachable hosts and TLS errors with distinct codes; they never raise.

## R13 — Manual requests (ADR 0013)

- **R13.1** Launching a manual search is `POST /api/queue` (session and CSRF): the body is a search request (`subject`, `title`, `groups`, `reference_password`, `post_date`, `post_timestamp`, `category_target`, `category_label`, `client_category`; R1, R2, R4.8 apply with the same 422 locations and error types) plus `priority` (strict boolean, default `false`). It answers 201 with the created `QueueItem` (R16.8).
- **R13.2** Refusals before anything is stored: 400 `post_date_in_future` (post day or time in the future, R4.4); 409 `usenet_not_configured` (the Usenet provider is incomplete, R6.2); 409 `client_not_configured` (the active download client is not configured, R23.5: for NZBGet no user name saved, since the host and port have defaults and NZBGet ships with authentication on; for SABnzbd no API key saved). A refused launch stores nothing and never echoes the password.
- **R13.3** A launched search is stored as a `queued` entry of source `manual`, without feed, at its first attempt, with its subject (`filename`), release (`release_name`, default the subject), groups, post day, optional post time, category target and label, optional forced NZBGet category, optional poster (R1.7) and priority. The password is sealed with `MONKARR_SECRET_KEY` (`password_enc`) and kept until the entry is purged; empty means none.
- **R13.4** The worker searches a manual entry with the stored fields exactly as a search request would (subject, title, groups, password, poster, window of R4.5/R4.6, category of R5.4 or the forced one) and sends the NZB it finds to NZBGet at once, without review (same append as R16.3: `*unpack:password` only if there is a password). The entry becomes `sent_to_client` with the NZBGet id only after NZBGet confirmed.
- **R13.5** A manual entry is never visible to the Newznab API: not listed by any search, and its id is a 404 on the trigger route (it is never re-queued by it).
- **R13.6** A manual entry is persistent: it survives a restart (R16.5), can be cancelled, retried and removed like an RSS item (R16.6), and keeps its priority when retried.
- **R13.7** (web) The new download page (`/grab`) is titled "New download" with a short text under the title saying the request joins the queue, is searched live directly in the Usenet groups (an NZB file needs no search) and sent to NZBGet without review. It has two steps shown by a horizontal stepper (ADR 0018): numbered circles joined by a line, each a button with its title and a one-line summary — "① Source" and "② Post details", or "② NZB file details" for an NZB file. Only the panel of the current step is shown: ① on a muted panel, ② on a card edged with the primary colour ending in "Add to queue" (ADR 0007). ① is current first; once a source is read, ② becomes current and ① shows a check with its summary (kind of source and number of detected fields, or the NZB file name); a click on a step of the stepper shows it again, values kept. ② shows "Provide a source in step 1, or type the fields by hand." and cannot be shown before a source is read or the fields are typed by hand. "Add to queue" posts to the queue, clears both steps, goes back to ① and opens the Queue page with the new entry expanded (`/queue?item=<id>`); nothing of the reference password is kept by the browser; a refusal keeps the steps and shows the error (a 409 offers a link to Settings). The "Jump the queue" switch is off by default, sends `priority` and goes back to off after a launch.
- **R13.8** (web) The state of the page (open step, form values, warnings, source text, screenshot preview, NZB file and its form, switch) is kept while the user visits other pages, in memory only, and dropped at launch.
- **R13.9** (web) The side menu link to the new download page is always "New download" ("Nouveau téléchargement") and goes to `/grab`.
- **R13.10** (web) "Type the fields by hand" opens step ② with empty search fields, without any source, and summarizes ① as "Fields typed by hand".
- **R13.11** (web) After a forum text or a screenshot, the blocks of step ② (subject, groups, release, post date and time, category, password) are ordered once, when the source is read: the blocks to fix (a missing or invalid value) or to check (a parse warning concerns them, or the exclusions emptied them) come first under "To fix or check", in the usual order, then the others under "Other fields". The order does not change while the user edits; the marks "To fix", "To check" and "Detected" (a value read from the source) follow the values. When the source gave no download category (no target resolved) and the user has not chosen one, the category block is to check and a notice "Category not determined." under the destination asks to choose Sonarr, Radarr or None; it goes away once a destination is chosen. Fields typed by hand have no marks, no notice and the usual order.

## R14 — RSS feeds (ADRs 0012, 0015)

- **R14.1** Feeds and items live in `monkarr.db` (SQLite, WAL, foreign keys on) with a versioned schema (`PRAGMA user_version`, migrations idempotent at startup); a database from a newer version is refused. `rss_items` has `UNIQUE(feed_id, dedup_key)`, a closed set of statuses (`indexed`, `queued`, `searching`, `sending`, `sent_to_client`, `error`, `cancelled`) and is deleted with its feed.
- **R14.2** A feed needs a name and an http(s) URL without credentials. `media_type` (`movie`, `tv`, `console`, `audio`, `pc`, `xxx`, `books`, `other`; default `other`) sets, on creation, the default Newznab category and target: 2000 + Radarr, 5000 + Sonarr, and with no target 1000 (console), 3000 (audio), 4000 (PC), 6000 (XXX), 7000 (books), 8000 (other); both can be given explicitly. Categories are integers; turning `use_byparr` on (creation, or an update from off) needs the Byparr URL of the Settings (R14.8), else 422 on `use_byparr`, while a feed already using it keeps it when that URL is cleared; a feed has no Byparr URL of its own (`byparr_url` is an unknown field); header names are HTTP tokens, values single-line, at most 20, and `Host`, `Content-Length`, `Transfer-Encoding`, `Connection`, `User-Agent` are refused. An update changes only the given fields (an explicit `null` clears a nullable one).
- **R14.3** Header values are secrets: stored encrypted, never returned (the feed lists header names with `configured: true`), write-only: `null` keeps the stored value, a value replaces it, an absent name is removed, an absent `headers` keeps all. Validation errors never echo a value.
- **R14.4** A feed document goes through a pre-pass before parsing: any `<!DOCTYPE` / `<!ENTITY` is refused (`forbidden_xml`, no DTD or entity is ever resolved), bare `&` are escaped (existing entities and CDATA untouched), a `;` right after a closing tag is dropped; a document over 5 MiB is refused (`too_large`); not XML is `invalid_xml`, not an RSS 2.0 document `not_rss`. An empty feed is valid.
- **R14.5** RSS items map to: `filename` (subject), `release` (else `title`) as release name, repeated `group` elements deduplicated and normalized like R2, `password`, `language`, `subtitles`, `category` (label), `pubDate` (RFC 822 converted to UTC; an invalid date gives no date and a warning). An item with neither title nor release is skipped with a warning; other missing fields are tolerated. The dedup key is the `guid`, else a hash of link, title and file name; a key repeated in one document is kept once.
- **R14.6** The item password is stored encrypted; the stored `raw_xml` (capped at 16 KiB) never contains it; it is not in any `repr`, log or API response (the test route only says `password_set`).
- **R14.7** Feeds are fetched over http/https only with the User-Agent `Monkarr/<version>` (or the feed's own), the custom headers, a timeout, at most 5 redirects (followed by hand: headers never follow a redirect to another origin) and a streamed size cap. Failures give a stable code (`timeout`, `dns`, `connect`, `tls`, `network`, `http_status`, `too_large`, `too_many_redirects`, `bad_redirect`, `invalid_url`, `byparr_unreachable`, `byparr_failed`, plus the parse codes of R14.4) and a fixed message: no URL, header value, cookie or server text.
- **R14.8** Byparr mode: the Byparr URL is one setting for every feed, Settings section `byparr` (`url`: http/https without credentials, at most 2000 characters, single-line; `null` = not set, the default; an explicit `null` clears it; `timeout_seconds`: how long Byparr may take to open a page, a whole number from 10 to 300, default 60, sent as `maxTimeout` for the feed fetches and the test, Monkarr waiting that long plus a margin; UI tab "Byparr"); each feed only says whether it uses it (`use_byparr`). A feed using Byparr while no URL is set fails its fetch with `byparr_not_configured` without any request (the cache is served, R14.10; the feed test reports the code). Fetch: `POST {url}/v1` with `{"cmd": "request.get", "url", "maxTimeout" (the saved timeout), "returnOnlyCookies": true}`, then the feed is fetched directly with the returned cookies and user agent plus the custom headers; an unusable Byparr answer fails the fetch without requesting the feed. `POST /api/settings/byparr/test` tests the **saved** URL like Prowlarr tests FlareSolverr: `POST {url}/v1` with `{"cmd": "request.get", "url": "https://prowlarr.servarr.com/v1/ping", "maxTimeout": <timeout_seconds × 1000>}` (Monkarr waits 15 s more): `ok` when it answers 200 with `status` `ok` and a solution whose `status` is 200 (the `version` is shown only when it matches a strict pattern); `challenge_failed` when Byparr answers `status` `error` (HTTP 200 or 500) or a solution with another status; else a fixed diagnostic code (`not_configured` without any request, `timeout`, `connection_refused`, `host_unreachable`, `tls_certificate`, `tls_error`, `connection_closed`, `http_error`, `invalid_response`, a reply over 2 MiB included); neither the URL nor the body is ever returned. The UI tab has a Test button (saving a changed URL first) and its first "Byparr" links to the project repository.
- **R14.9** `POST /api/rss/feeds/test` fetches and parses without saving anything (not even `last_status`); with `feed_id` the stored header values are reused (`null`); it returns the first 5 items.
- **R14.10** Refreshing a feed upserts its items (deduplicated; status, attempts and queue data of known items are kept; `last_seen_at` is updated) and records `last_checked_at` / `last_status`. A feed checked less than `max_age` seconds ago is not fetched; concurrent callers share one fetch per feed (a cancelled caller does not cancel it). A failure keeps the cached items, is recorded in `last_status` and counts as a check.
- **R14.11** Deleting a feed deletes all its items (indexed items, queue and history entries, hidden or not) with their log lines, and the refresher forgets the feed's last check, mapping and exclusions; items of other feeds and manual entries are kept. It is refused with 409 `feed_busy` while one of its items is `searching` or `sending`. Items `indexed` and not seen for 30 days are purged; `queued`, `searching`, `sending` (and finished items) never are.
- **R14.12** The indexer API key is generated by `POST /api/settings/indexer/api-key` (random, URL-safe), returned that once, stored only as its SHA-256 hash and compared in constant time; generating a new one invalidates the previous one. Without a configured key nothing verifies.
- **R14.13** Settings section `indexer`: `public_url` (http/https, no credentials, query or fragment; trailing `/` dropped), `rss_cache_seconds` (whole number 30 to 86400, default 300); missing values read as these defaults; the public view only says `api_key_configured`.
- **R14.14** Each feed has a **field mapping** (ADR 0015): `{field: [source, ...]}` for the 13 fields `subject`, `release`, `groups`, `password`, `pub_date`, `title`, `guid`, `link`, `category`, `language`, `subtitles`, `size`, `poster`. The default mapping is the behaviour of R14.5 (`filename`; `release`, `title`; `group`; `password`; `pubDate`; `title`; `guid`; `link`; `category`; `language`; `subtitles`) plus `size`, `enclosure@length` for the size (R14.24) and `author`, `dc:creator` for the poster (R14.25), so a feed created without a mapping reads RSS items with these names. It is stored as JSON in `rss_feeds.mapping` (NULL = default; the default mapping is stored as NULL; an unreadable value reads as the default).
- **R14.15** Validation (422, errors located on `["body","mapping",<field>]` or `[..., <field>, <index>]`, never echoing a source): `mapping_required` (subject, release, groups or pub_date without any source; the password is optional, as in a manual search, and never listed in `missing`), `mapping_too_many_sources` (more than 5 on a field), `mapping_invalid_source` (not matching the grammar or longer than 200 characters); a given mapping must contain every field (`missing`) and no unknown one (`extra_forbidden`); `mapping: null` is refused. Absent `mapping`: defaults on create, unchanged on update.
- **R14.16** Source grammar: `[prefix:]name`, `[prefix:]name@attr`, `[prefix:]name[attr=value]@attr`, matched against the direct children of `<item>`; element names are compared ignoring case, attribute names and filter values exactly. A prefix is resolved to a namespace URI with the `xmlns:` declarations of the document (any prefix bound to the same URI works; an unknown prefix matches nothing); a name without prefix matches only an element without namespace.
- **R14.17** Sources are tried in order and the first giving a non-empty value wins. For `groups`, all matching elements of the first source that has a value are taken, split on commas, semicolons and whitespace, normalized and deduplicated (R14.5). `pub_date` accepts RFC 822 and ISO 8601 (a date without zone is UTC; an invalid one gives no date and a warning). The release is mandatory to keep an item (skipped with a warning otherwise); the display title falls back to the release.
- **R14.18** The password is removed from the stored `raw_xml` wherever the mapping reads it: the element, or the attribute of the matched element (every password source); an element named `password` is also dropped as a safety net.
- **R14.19** Changing the mapping of a feed makes the next refresh fetch the feed again even inside the cache duration (also after a restart) and re-parse the items still in the feed: values are updated, status and queue data are kept. A change of the guid/link mapping that changes an item's dedup key creates new `indexed` items (the old ones are purged when stale).
- **R14.20** `POST /api/rss/feeds/test` reads the feed with the mapping of the request (else that of `feed_id`, else the default). Besides the existing keys, the result has `available_sources` (distinct sources of the first 20 items, at most 100, sorted) and each item has `fields` (password as a boolean only), `matched` (the source that produced each value, null when none, never a value) and `missing` (required fields without value).
- **R14.21** The exclusions of R3.14 apply to the RSS values **after the field mapping**: subject, release, title, each group, category, language and subtitles. They never apply to the password, the poster, the publication date, the guid, the link or the stored `raw_xml`. A release left empty skips the item (R14.17); a title left empty falls back to the release; a subject, category, language or subtitles left empty is absent; a group left empty or invalid is dropped. The dedup key is computed from the values **before** the exclusions, so changing the list never turns a known item into a new one. The feed test (R14.20) shows the values as mapped, without the exclusions.
- **R14.22** A saved change of the exclusions makes the next refresh of every feed fetch it again even inside the cache duration (also after a restart: the check dates are forgotten) and re-parse the items still in the feed: values are updated, status and queue data are kept, queue entries already created keep their values. Saving the same list changes nothing.
- **R14.23** Each `Feed` of the API carries `item_stats` = `{total, indexed, active, sent, failed}`: the number of its items in the database, then by stage (`indexed`; `queued`, `searching` or `sending`; `sent_to_client`; `error` or `cancelled`), entries hidden from the queue view included, manual entries never. (web) The Feeds page shows an "Entries" column: the total, then each non-empty stage; the delete confirmation says how many entries are deleted with the feed.
- **R14.24** The optional mapping field `size` gives the file size of an item: the first source (in order) whose value reads as a size wins; a value that is not a size, or a size of 0 (an enclosure `length="0"`), moves on to the next source. A plain number is bytes (thousands may be separated by spaces; no fraction); a number followed by `B`, `KB`/`MB`/`GB`/`TB`, `KiB`/`MiB`/`GiB`/`TiB`, `K`/`M`/`G`/`T`, or the French `o`/`Ko`/`Mo`/`Go`/`To` (case ignored, decimal point or comma) is converted in base 1024 and rounded down to whole bytes; above 1 PiB is no size. It is stored as `rss_items.size` (bytes, NULL = unknown), updated at each refresh, never touched by the exclusions; the feed test shows it as bytes (`fields.size`, the UI in readable units). Without a size nothing is advertised (R15.5).
- **R14.25** The optional mapping field `poster` gives the author of an item: the first source (in order) with a non-empty value wins, read as is (at most 300 characters, control characters removed) and never changed by the exclusions (R14.21). The default sources are `author`, then `dc:creator` (the `dc` prefix is resolved from the namespace declarations of the document, R14.16). It is stored with the item (`rss_items.poster`) and handed to the search as a tie-breaker (R1.7); an item without author has none.

## R15 — Newznab API and trigger (ADR 0012)

- **R15.1** `GET /newznab/api` is public (no session, no CSRF token, no origin check) and needs the indexer API key (`apikey`) for every function, `caps` included; the key is checked before the function. Newznab errors are `<error code description/>` with HTTP 200: `100` "Incorrect user credentials" (missing, wrong or rotated key), `200` "Missing parameter" (no `t`), `201` "Incorrect parameter" (a non-numeric or negative `limit`/`offset`, a non-numeric `cat`, a `q` over 300 characters), `202` "No such function". A key is never echoed or logged. Responses are never cached (`Cache-Control: no-store`) and keep the security headers.
- **R15.2** `t=caps` answers a `caps` document: `server`, `limits` (max and default 100), `searching` with `search` (`q`), `tv-search` (`q,season,ep`), `movie-search` (`q`) all `available="yes"`, and the categories 2000 Movies (2030, 2040, 2045, 2050, 2060), 5000 TV (5030, 5040, 5045, 5050), the other parents of the Newznab standard without sub-categories (1000 Console, 3000 Audio, 4000 PC, 6000 XXX, 7000 Books, 8000 Other; ADR 0012), in numeric order, plus one category per distinct non-standard Newznab category of an ENABLED feed (named after the first such feed).
- **R15.3** `t=search`, `tvsearch` (alias `tv-search`), `movie` (alias `movie-search`) refresh the enabled feeds matching the requested categories (R14.10, `rss_cache_seconds` as the maximum age; a failed refresh never fails the search, the cache is served) then list the items of enabled feeds, newest publication first. No `cat` means every enabled feed. A feed holds ONE category, so a request for a sub-category (5030) also reaches the feeds of its parent (5000) and a request for a parent reaches its sub-category feeds; a custom category only matches itself.
- **R15.4** Filters: every word of `q` must be in the release name or title (case and accents ignored, `.` `_` `-` and spaces equivalent); for the tv modes `season` and `ep` must match `SxxEyy` of the release name (`S01E1` never matches `S01E12` nor `S10E01`; `season` alone matches every episode, `ep` alone any season); a non-numeric `season`/`ep` (a daily show's `03/15`) is ignored; the movie and generic modes ignore them. `offset`/`limit` page the result (limit capped at 100, default 100), `newznab:response` carries `offset` and the `total` of matches. At most 10 000 items (the newest) are scanned per search.
- **R15.5** An item is: `title` = release name, `guid` = `monkarr-<id>` (not a permalink), `link` = the forum link when there is one, `pubDate` (RFC 822; the first-seen date when the item has none), `category` (name) with `newznab:attr category` = the feed category, `newznab:attr size` = the item size in bytes only when it is known (R14.24; no size attribute otherwise), one `newznab:attr group` per group, and an `enclosure` of type `application/x-nzb`, whose length is the known size else 0, whose URL is `{public_url or the request's base URL}/newznab/trigger/{id}?apikey={the key of the request}`. Everything is escaped (ElementTree); characters XML cannot carry are dropped. The reference password and the feed URL never appear.
- **R15.6** `GET /newznab/trigger/{id}?apikey=`: a bad key is 401 (never echoed, nothing queued); an unknown or malformed id is 404; an item without file name or without group is 404 and is marked `error` / `item_incomplete` in the queue (Sonarr/Radarr then report the failed download). Otherwise one conditional UPDATE moves `indexed`, `error` or `cancelled` to `queued` (attempts + 1, `triggered_at`, previous result and error cleared, the item shown again if it was removed); `queued`, `searching`, `sending` and `sent_to_client` items are left as they are, so repeated or concurrent triggers queue one job. No network work happens in the request; the worker is woken.
- **R15.7** The trigger answers the placeholder NZB (also for an item already in progress or sent): `<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb">` with a `head` title (the release name) and exactly ONE `<file>` (poster `monkarr@monkarr.invalid`, the item's groups, the publication time as `date`, one 1-byte segment, subject "Monkarr placeholder – real NZB is sent to NZBGet by Monkarr"). Content type `application/x-nzb`; `Content-Disposition: attachment` with the release name as file name (path separators, quotes, control characters and leading dots removed, 150 characters at most, `monkarr-<id>` if nothing is left) quoted, plus the UTF-8 `filename*` (RFC 5987). Never cached. It never holds the password, the key or the real subject.

## R16 — Queue worker and API (ADR 0013)

- **R16.1** Order: the worker takes the `queued` entry with the highest `priority`, then the oldest `triggered_at`, then the lowest id. A priority entry never interrupts the entry in progress: it goes right after it, before the older waiting entries. A retried entry keeps its priority. The worker is the only starter of runs (R6.5).
- **R16.2** The worker (one asyncio task of the application) takes the next `queued` entry (R16.1), moves it to `searching` and runs the search with the search engine (R24; no browser session is involved: a run can only be stopped by cancelling its entry). RSS item: `filename` -> subject, `release_name` -> title, groups -> groups, the decrypted `password` -> reference password (none if absent), the publication time -> post timestamp and its UTC day -> post day (the "with a post time" window of R4), the feed's target -> category target, the feed's NZBGet category else the Settings category of that target -> NZBGet category. Manual entry: R13.4. NZB file entry: R22.9. Its log starts with the arguments of the run (R24.13); it never logs a password, a Usenet credential or an exception text.
- **R16.3** When the search found an NZB the worker moves the item to `sending` and sends it to the active download client (R23.3; SABnzbd: R23.4). NZBGet: JSON-RPC `append`, parameters: file name `title.nzb`, category, priority 0, not at top, not paused, no dupe key, score 0, mode `ALL` (`FORCE` for a forced re-download, R16.10), `*unpack:password` = the reference password only when there is one, else an empty object, without review; the item becomes `sent_to_client` with the client and its id only after the client confirmed (NZBGet: result > 0). The NZB and the password held in memory are dropped whatever the outcome. Items are processed one at a time; a failed item never blocks the next.
- **R16.4** An item that fails becomes `error` with a code and a fixed message (never an exception or server text): `item_incomplete` (R15.6), `no_post_date` (no publication date), `item_invalid` (item data refused by the search validation), `post_date_in_future`, `usenet_not_configured` (checked before the search starts), `nzb_not_found` (no complete or acceptable post in the window: the run ended "No results found"), `search_failed` (the search failed: refused credentials, unreachable server, a request that kept failing after its retries, an invalid or oversized NZB, an internal error), `search_timeout` (the run time limit), `client_failed` (the download client refused or was unreachable), `client_not_configured` (the entry's client is not configured, checked before any send), `interrupted` (the run was cancelled without the item being cancelled), `internal_error`.
- **R16.5** At startup items left `searching` or `sending` return to `queued` (run and error cleared, `triggered_at` and attempts kept): the search starts over. If the crash happened after NZBGet accepted the NZB but before the item was updated, it may be sent twice; NZBGet's duplicate check is the safety net. Items `queued`, `error`, `sent_to_client` and `cancelled` are left alone.
- **R16.6** Queue API (session and CSRF): `GET /api/queue` lists the visible items (not `indexed`, not removed), most recently triggered first, at most 200, with the `QueueItem` shape of R16.8 (category target and NZBGet category are the feed's, the NZBGet category defaulting to the Settings category of the target); no password. `POST /api/queue/{id}/retry`: `error`/`cancelled` -> `queued` (attempts + 1), else 409 `queue_item_not_retryable`. `POST /api/queue/{id}/redownload`: R16.9. `POST /api/queue/{id}/cancel`: `queued` -> `cancelled`; `searching` -> `cancelled` first, then its run is stopped (the worker never overwrites it); `sending` -> `cancelled` (R16.13); `sent_to_client` -> its download is stopped in NZBGet first (R16.14); finished items -> 409 `queue_item_not_cancellable`. `DELETE /api/queue/{id}`: `sent_to_client`/`error`/`cancelled` -> 204, the item is hidden (`hidden_at`) and kept until the purge, else 409 `queue_item_not_removable`; a trigger or retry brings a failed or cancelled one back. `GET /api/queue/{id}/download`: the progress (R19) of an item `sent_to_client`, or `cancelled` with an NZBGet id (a stopped download, R16.14), else 404 `download_not_found`. An unknown, `indexed` or removed item is 404 `queue_item_not_found` everywhere.
- **R16.7** Every queue transition is one conditional write (the expected status is in the `WHERE`): a cancel racing the worker, a double trigger or a restart can never leave two winners; `sent_to_client` is only written from `sending`; a stopped download is only written `cancelled` for the NZBGet id it was sent with.
- **R16.8** `QueueItem` = `{id, source, priority, feed_id, feed_name, release_name, filename, groups, pub_date, post_date, category_label, category_target, client_category, status, triggered_at, started_at, sending_at, finished_at, attempts, error_code, error_message, download_id, run_id, log_lines, download_phase, download_gone, download_final_status}`: `sending_at` is when the entry moved to `sending` (the NZB is found, or provided, and its send to NZBGet starts; cleared by a retry, a forced re-download and the restart recovery); `source` is `rss`, `manual` or `nzb` (a manual entry that holds an NZB file, R22.9), `priority` a boolean, `post_date` the manual day or `null`, `category_label` the forum label or `null`, `log_lines` the number of log lines, `download_phase`, `download_gone` and `download_final_status` as in R20.7; `feed_id` and `feed_name` are `null` for a manual entry; never a password. The queue lists both sources. (web) Each entry shows a source badge ("Manual", "NZB file", or for an RSS entry an "RSS" badge followed by the feed name) and a priority badge only on a priority entry; its times are Queued (`triggered_at`), Sending (`sending_at`, after the search, right before the send; for an NZB file entry it follows the claim, so it is close to Queued) and Finished (`finished_at`), each shown only once known; the entry named by `?item=<id>` is expanded and scrolled into view, an invalid value is ignored, the others stay collapsed.
- **R16.9** `POST /api/queue/{id}/redownload` (session and CSRF, ADR 0019) forces the download of an NZB that NZBGet's duplicate check deleted: an entry `sent_to_client` whose `download_final_status` is `DELETED/COPY`, `DELETED/DUPE` or `DELETED/GOOD` becomes `queued` in one conditional write, like a retry (attempts + 1, client, id and download state cleared, priority kept), with `force_duplicate` set, and the worker is woken. Only an NZBGet entry can be forced (R23.11). Any other visible entry (another NZBGet status, no status yet, not sent, a SABnzbd entry) is 409 `queue_item_not_redownloadable`; an unknown or removed entry is 404 `queue_item_not_found`.
- **R16.10** A forced entry is processed like any entry (a search entry is searched again, an NZB file entry sends its stored NZB again) and its NZB is appended with the duplicate mode `FORCE`. `force_duplicate` is cleared only when the entry becomes `sent_to_client`: a forced attempt that fails stays forced for its retry. Every other send uses `ALL`.
- **R16.11** (web) A sent NZBGet entry whose NZBGet status is `DELETED/COPY`, `DELETED/DUPE` or `DELETED/GOOD` offers "Force download" in its actions; it calls R16.9 and reloads the list. No other entry offers it.
- **R16.12** (web) Remove asks for a confirmation in a dialog naming the release ("Remove this item?", "Keep it" / "Remove the item"); the entry is removed only once confirmed. Every new string exists in French as well as in English.
- **R16.13** An entry cancelled while `sending` (ADR 0020) is never recorded as sent. When its client still accepts its NZB, the worker withdraws it at once (SABnzbd: R23.10). NZBGet: when it still accepts the NZB, the worker deletes it at once (`editqueue` `GroupDelete`) and logs "Cancelled while sending: NZB deleted in NZBGet (id N)"; when NZBGet does not delete it, the error line "Cancelled while sending, but NZBGet did not delete the NZB (id N, <code>): delete it in NZBGet". A send NZBGet refuses leaves the entry `cancelled`, without error code.
- **R16.14** Stopping a download (ADR 0020): the cancel route on a `sent_to_client` entry whose download is not settled (R20.4, R20.5) reads its phase live in the entry's client (SABnzbd: R23.10), then, for NZBGet, calls `editqueue`: `PostDelete` in post-processing (NZBGet cancels the post-processing job), else `GroupDelete` (NZBGet stops the download, deletes the files already downloaded and keeps it in its history as `DELETED/MANUAL`). Once NZBGet answered true the entry is `cancelled` (`finished_at` = the stop time; NZBGet id and download state kept) and its log gets "Download stopped: deleted in NZBGet (id N)". 409 `queue_item_not_cancellable`, entry unchanged, without an NZBGet id, for a settled download, when NZBGet reports the download over (the answer is stored) or no longer knows it (settled as gone, R20.5), or answers false. 409 `client_not_configured` when the entry's client is not configured. 502 `download_stop_failed` (`details.diagnostic`) when the client cannot be reached or read, entry unchanged. A retry searches and sends it again.
- **R16.15** (web) A sent entry whose download is not over (client id known, phase unknown or not final, not gone) offers "Stop" (label "Stop the download of {release}"); it asks for a confirmation ("Stop this download?", "Keep downloading" / "Stop the download") and only then calls the cancel route. The Cancel dialog of an entry being sent says that an NZB the client already received is deleted there; the Stop dialog names the entry's client (R23.15). A failed stop shows its error. Every string exists in French as well as in English.

## R17 — Queue steps and logs (ADR 0013)

- **R17.1** (web) An entry shows its step: `queued`, `searching`, `sending`, `downloading` (status `sent_to_client` while the NZBGet phase is not final, or before its first answer), `done` (final NZBGet phase); an error or a cancellation stops at the step where it happened (an entry that never started stops at `queued`; a cancelled entry stops at `downloading` once NZBGet received its NZB, at `sending` when it was cancelled while sent, ADR 0020). An NZB file entry has no `searching` step: its short `searching` status, and an error or a cancellation after it started, show on `sending`. NZBGet is only asked about an entry that was sent. The expanded entry shows its groups, then its steps as a bar (Queued › Searching › Sending › Downloading › Done) where every reached step is a button: the details of the step in progress (running, stopped, else the last reached) are open, a click on another reached step shows its details instead and a click on the open one closes them (one at a time); queued, searching and sending show the search log, downloading and done the NZBGet progress (for a stopped download, where it stopped).
- **R17.2** Every line the run emits (already redacted, R7.1) is appended to the entry's log while the run goes on, in order; the worker adds a few fixed lines (NZB found, sent to NZBGet with its id, the fixed message of an error code, "Run cancelled"). Lines carry `seq` (1, 2, 3... contiguous, continuing across attempts), `at` (UTC), `level` (`info`, `warning`, `error`) and `message`. A secret never reaches the log (R7.1); the log is deleted with the entry (R18.2).
- **R17.3** At most 2000 lines are kept per attempt; then one line "Log truncated: the following lines are not kept" (level `warning`) is written once and the rest of that attempt is dropped. Each attempt has its own cap.
- **R17.4** A retry starts a new attempt (`attempts` + 1) and keeps the previous lines; its first line is the separator `--- attempt N ---` (level `info`, written once: a restart resumes the same attempt without a new one). The first attempt has no separator.
- **R17.5** `GET /api/queue/{id}/logs?after=<seq>` (session; `after` a whole number >= 0, default 0, else 422) returns `{lines: [{seq, at, level, message}], attempt, done}` with the lines after `seq`, oldest first (at most 5000 per answer). `attempt` is the entry's current attempt. `done` is true once the entry is neither `queued`, `searching` nor `sending`, the worker has finished with it and no line remains after the ones returned: the client can stop polling. It only reads the database: it never calls the search, so following a log costs the search nothing. An unknown or removed entry is 404 `queue_item_not_found`.
- **R17.6** (web) The log of an expanded entry is read in full, then from the last `seq` every 2 s while the entry is active, once more when it stops being active, and no longer once the server says `done`; a collapsed entry or a hidden document is not polled; repeated failures slow the polling down and are reported. Lines are shown as text (never HTML), warnings and errors are styled and named for screen readers, a line `--- attempt N ---` is a separator, the region does not announce every line, and the view follows the end of the log only while the user stays at the bottom. The log list is the containing block of its screen-reader prefixes (`relative`), so a long log never lengthens the page below its content.
- **R17.7** (web) Every new string of the queue entries, the launch and the Queue settings exists in French as well as in English.

## R18 — Queue history (ADR 0013)

- **R18.1** Settings section `queue` holds `history_days`, a whole number from 1 to 365 (default 30); an invalid value is a 422 that does not echo it and saves nothing; a missing value reads as the default. The public view shows the value (it is not a secret). (web) The "Queue" tab of Settings shows it, keeps Save disabled until it changes and saves only the `queue` section.
- **R18.2** The daily purge deletes the finished manual and NZB file entries (`sent_to_client`, `error`, `cancelled`; hidden or not) finished more than `history_days` days ago, together with their log lines and, for an NZB file entry, its NZB. The purge runs at startup, then at most once a day, in the worker. RSS entries follow the retention of their feed instead (R18.4), whatever `history_days`. `queued`, `searching` and `sending` entries are never purged. An RSS item still in its feed comes back as `indexed` at the next refresh.
- **R18.4** Each RSS feed has `retention_days`, a whole number from 0 to 365 (default 30; ADR 0022): its `indexed` items not seen in the feed for that many days and its finished entries (`sent_to_client`, `error`, `cancelled`; hidden or not) finished that many days ago are purged with their logs, by the daily purge (and the `indexed` ones also after each refresh). `0` keeps them for ever. `queued`, `searching` and `sending` entries are never purged. A value outside 0 to 365 (or not a whole number, or null) is a 422; an update without it keeps the stored value; the database refuses one out of bounds. (web) The feed form has "Keep entries (days)", 30 for a new feed, checked before any request.
- **R18.3** The reference password of a manual entry, and the NZB of an NZB file entry, are stored (encrypted) until the entry is purged: these are the exceptions to "never stored" that the history duration bounds.

## R19 — Download progress (ADR 0014)

- **R19.1** `GET /api/queue/{id}/download` reports the state of the NZB of a `sent_to_client` entry in the client that holds it (`DownloadProgress`, with `client` and the text `download_id`; SABnzbd: R23.7 to R23.9). An unknown, removed or `indexed` entry is 404 `queue_item_not_found`; an entry that was not sent (queued, searching, sending, error, cancelled) is 404 `download_not_found`. The route is read-only: it never changes anything in the client.
- **R19.2** The NZB is looked up by the NZBID returned by the send: first in the queue (`listgroups`), then, if absent, in the history (`history`); absent from both is not found (the route then answers from the stored state, R20.8; the client alone reports phase `unknown`). The positional parameters are exactly `listgroups [0]`, `history [false]`, `loadlog [nzbid, 0, 50]`, `status []`. `status` is only called while downloading (global speed), `loadlog` only when the entry reports messages (`MessageCount` > 0).
- **R19.3** Queue statuses map to a phase: `QUEUED` → `queued`, `PAUSED` → `paused`, `DOWNLOADING`/`FETCHING` → `downloading`, every `PP_*`/`POST_*` status and `LOADING_PARS`, `VERIFYING_SOURCES`, `REPAIRING`, `VERIFYING_REPAIRED`, `RENAMING`, `UNPACKING`, `MOVING`, `EXECUTING_SCRIPT` → `post_processing`; any other status → `unknown`. History statuses map by their prefix: `SUCCESS/*` → `completed`, `WARNING/*` → `warning`, `FAILURE/*` → `failed`, `DELETED/*` → `deleted`, anything else `unknown`. The raw status is always returned (`client_status`, and `final_status` for the history; `post_stage` while post-processing).
- **R19.4** 64-bit sizes are `Lo + Hi × 2³²`. `percent` is `(total − remaining) / total` with one decimal while queued, paused or downloading (`null` if the total is unknown or zero), and `100` in post-processing and for every final status. `eta_seconds` is `remaining // rate`, only while downloading with a rate above zero. The rate is NZBGet's global speed (`DownloadRateLo`/`Hi`, else the older `DownloadRate`), only returned while downloading.
- **R19.5** `messages` are the last 50 entries of the NZB's NZBGet log, keeping only warnings and errors, oldest first (newest last), control characters stripped, each text cut to 500 characters, the NZBGet password masked. A failure of the secondary calls (`status`, `loadlog`) never fails the answer: the rate or the messages are then empty.
- **R19.6** The entry's client unreachable, refusing the credentials or answering garbage is a 502 `client_failed` with `details.diagnostic` (the fixed codes of R12). Nothing from the server's reply, no credential and no URL is returned or logged.
- **R19.7** Polling cost: the answer of an entry is cached for 1 second and concurrent requests of the same entry share one computation, so several tabs never multiply the calls to NZBGet. A failure is never cached.

## R20 — Download outcome kept by the server (ADR 0014)

- **R20.1** The download monitor is a task of its own, started and stopped with the queue worker, that reads the download clients every 15 s. It runs whether a browser is open or not and never delays a search: a slow or hanging client only holds the monitor, a `queued` entry is still searched and sent.
- **R20.2** It follows the entries `sent_to_client` whose download is not settled (R20.4, R20.5) and that were sent less than 7 days ago (`finished_at`); one lookup per such entry per round, in the entry's own client (R23.6). Nothing is read from a client that is not configured. A retry or a forced re-download (`queued` again) clears the stored download state.
- **R20.3** Each answer is stored on the entry: `download_phase`, `download_final_status` (the client's final status: NZBGet's history status, SABnzbd's `Completed` / `Failed`; `null` before it is final), `download_snapshot` (the whole `DownloadProgress` JSON, the client's messages included, `saved` false) and `download_checked_at`. The snapshot is at most 64 KiB: beyond that the oldest messages are dropped first.
- **R20.4** A final phase (`completed`, `warning`, `failed`, `deleted`) settles the entry: it is not read again.
- **R20.5** When the entry's client knows its id neither in its queue nor in its history (for example Sonarr/Radarr "Remove completed" cleaned it), the entry is settled as **gone**: `download_gone_at` is set, the last phase and the last snapshot are kept, and it is not read again. A client that cannot be read is never taken for "forgotten".
- **R20.6** An NZBGet error (unreachable, authentication, invalid answer) changes nothing on the entry: it is read again at the next round.
- **R20.7** `QueueItem` has `download_phase` (a `DownloadPhase` or `null` before the first answer), `download_gone` (boolean) and `download_final_status` (the client's final status such as `DELETED/COPY`, or `null`), `download_client` (`nzbget`, `sabnzbd`, or `null` before a send) and `download_id` (text). `DownloadProgress` has `saved` (boolean, false for a live answer).
- **R20.8** `GET /api/queue/{id}/download` answers, in this order: the live progress when NZBGet knows the NZB (`saved: false`, and it is stored like a monitor answer); else the stored snapshot with `saved: true` (the entry is then settled as gone); else 404 `download_not_found`. A `cancelled` entry with an NZBGet id (a stopped download, R16.14) is answered the same way, without storing anything. An NZBGet that cannot be read is still 502 `client_failed` (R19.6), even when a snapshot exists.
- **R20.9** `POST /api/queue/clear` (session + CSRF token) hides (`hidden_at`, like Remove) every visible entry that is finished and answers `{"removed": n}`: `error`, `cancelled`, or `sent_to_client` with a settled download (final phase or gone). `queued`, `searching`, `sending` and still downloading entries (no phase yet, or a non-final phase) stay. Hidden entries are kept until the history purge (R18.2). Without the CSRF token it is 403 `csrf_invalid`, without a session 401.
- **R20.10** (web) The badge of a sent entry shows its download phase (Downloading, Paused, Post-processing, Downloaded, Downloaded with warnings, Download failed, Deleted in the client), "Sent" only while no phase is known, the entry's client ("in NZBGet", "in SABnzbd"), plus "No longer in {client}" for a gone entry; the stepper follows `download_phase` from the list without an extra request.
- **R20.11** (web) The details show the stored snapshot with "Last known state: {client} no longer has this download." (the entry's client) when `saved` is true, and stop polling `/download`.
- **R20.12** (web) The table has no Groups column (the groups are in the details); each time is a label line then a date line; a click on a row toggles its details; the details row has its own background and a left accent border.
- **R20.13** (web) "Clear finished" (before "Refresh") is disabled while nothing is finished, asks for a confirmation, calls `POST /api/queue/clear`, reloads the list and reports the number removed; every new string exists in French as well as in English.

## R21 — Application version and author (ADR 0009)

- **R21.1** The version shown in "About" is the `[project].version` of `pyproject.toml`; the repository placeholder `0.0.0-dev` and a missing file show `dev`; an unreadable file or a version that does not look like a tag stops the startup.
- **R21.2** The author shown in "About" is the names of `[project].authors` (comma-separated); without any, no author row is shown. The author row comes first, before the version. The repository declares nyxko-dev in `pyproject.toml` and `package.json`.
- **R21.3** On a tag build the CI writes the tag (leading `v` dropped) into `pyproject.toml` and `package.json` with `scripts/set-version.sh`; a tag that is not a version is refused and nothing is written.
- **R21.4** (web) After the version, "About" shows the row "Source code" with a link to the public repository `https://github.com/nyxko-dev/monkarr` (shown without its scheme, opened in a new tab with `rel="noopener noreferrer"`, the new tab named for screen readers); and nothing else: the row is the last one.
- **R21.5** (web) The login page shows "Monkarr version {version}" under the sign-in form, without any request: the `package.json` version inlined at build time (only that string is bundled), `dev` for the placeholder `0.0.0-dev`, a missing value or a value that does not look like a tag.
## R22 — NZB files (ADR 0018)

- **R22.1** (web) An NZB file is a file named `*.nzb` (case ignored) or of media type `application/x-nzb`, dropped on the paste zone or chosen with the file picker ("Choose an image or an NZB file"); a dropped or chosen file that is neither an image nor an NZB is refused with a message, an empty one too, without any request. The browser sends it in base64 with its name to `POST /api/nzb/inspect` (session and CSRF).
- **R22.2** An NZB file is at most 16 MiB once decoded: beyond it is a 413 `nzb_too_large` (the browser refuses it before reading it). A value that is not strict base64, an empty file or a document that is not a valid NZB is a 422 `nzb_invalid`; a DOCTYPE or an entity is a 422 `nzb_forbidden_xml` (R6.13 parser). The body cap of the two NZB routes is 16 MiB × 4/3 + 64 KiB. Error messages never quote the file.
- **R22.3** Inspection stores nothing and logs neither the file name, its content nor the password. It answers `{filename, release, reference_password, category_label, category_target, target_source, client_category, summary, warnings, duplicate}`; `filename` is the given name without folders or control characters; `summary` is `{file_count, total_bytes, segment_count, groups, posters, posted_at, has_par2}` (R13.1 counters).
- **R22.4** The release is the first `<meta type="name">` of the NZB head, else its first `<meta type="title">`, else the file name without `.nzb` and without a trailing `{{password}}`, else the subject of the largest file, else `NZB`; at most 300 characters.
- **R22.5** The reference password is the first `<meta type="password">`, else the `{{password}}` at the end of the file name (warnings `nzb_password_from_meta` / `nzb_password_from_filename`: the user checks it). A blank value, one over 300 characters or with a control character is dropped with `nzb_password_invalid` (a usable file name password then still applies); none means no password.
- **R22.6** The category label is the first `<meta type="category">`. When a category rule (R5) matches it, its target is used (`target_source` `meta`); otherwise the target is guessed on the release name: a season or episode marker (`S01`, `S01E02`, `1x02`) → `sonarr`, else a year 19xx/20xx → `radarr` (`target_source` `guess`, warning `nzb_category_guessed`), else `none` (`target_source` `none`). The NZBGet category is resolved from the target and label as for a search (R5.4).
- **R22.7** The SHA-256 of the file is compared with the NZB file entries in the queue or its history (hidden or not, not yet purged): a match adds the warning `nzb_duplicate` and `duplicate` = `{item_id, status, triggered_at, visible}` of the most recent one, never a refusal. (web) The warning links to that entry (`/queue?item=<id>`) when it is visible.
- **R22.8** Adding an NZB file is `POST /api/queue/nzb` (session and CSRF) with `{nzb, filename, title, reference_password, category_target, category_label, client_category, priority}`: `title` (the release) is mandatory; the fields follow R1.3, R1.4 and R1.8 with the same 422 locations; the NZB is validated as in R22.2. Without NZBGet user name it is a 409 `client_not_configured`; the Usenet provider is not needed. A refusal stores nothing. It answers 201 with the `QueueItem` (R16.8, `source` `nzb`, `filename` the given name, `groups` those of the NZB, `pub_date` its post date, `post_date` `null`); a duplicate can be added.
- **R22.9** An NZB file entry is stored as a `queued` manual entry holding the NZB compressed then sealed with `MONKARR_SECRET_KEY` (`nzb_enc`) and its SHA-256 (`nzb_sha256`); its password is sealed as in R13.3; neither is ever returned. The worker skips the search: `queued` → `sending` (log line "NZB file provided: no search, sending it to NZBGet") → NZBGet append of R16.3 with the release as title, the password and the forced NZBGet category, else the one of its target → `sent_to_client` with the NZBGet id, or `error` `client_failed` / `client_not_configured`. A retry sends the same NZB again; a cancel, removal and purge work as for a manual entry (R13.6, R18).
- **R22.10** (web) For an NZB file, step ② shows only the release name, the destination (prefilled, with a hint saying whether it comes from the NZB, is guessed or is missing), the reference password and "Jump the queue"; the destination and password blocks are marked "To check" when guessed or read from the file; when neither the NZB nor its name tells the destination and the user has not chosen one, the destination block is to check with the notice "Category not determined." of R13.11. The inspection warnings are listed above the form. The side panel shows the file name and the summary (files, size, segments, post date, PAR2, groups, posters). "Add to queue" stays disabled without a release name.

## R23 — Download clients (ADR 0021)

- **R23.1** Settings > Download client chooses the **active client**: `nzbget` (default) or `sabnzbd` (`download_client.active`); any other value is refused. Both clients keep their own settings; only the active one receives new NZBs.
- **R23.2** SABnzbd settings: host (default `sabnzbd`), port (default 8080, 1 to 65535), SSL (off), URL base (empty or a path of `/`-separated segments of letters, digits and `. _ ~ -`, without `..`, at most 100 characters, trailing `/` dropped) and the full API key, a write-only secret (R7.4): encrypted at rest, shown only as `configured`, kept when omitted, replaced when typed, erased by `clear_api_key`; typing one and clearing it together is refused. SABnzbd counts as configured once its API key is saved; NZBGet once its user name is saved.
- **R23.3** The worker sends a found (or provided) NZB to the active client and records, in one conditional write, the client (`download_client`) and the client's id (`download_id`, a text: NZBGet's NZBID, SABnzbd's `nzo_id`). A client that is not configured fails the entry with `client_not_configured` before any call; a client that refuses or cannot be reached fails it with `client_failed`. The entry log names the client ("Sent to SABnzbd (id …)").
- **R23.4** SABnzbd send: `mode=addfile`, the NZB as the multipart file `name` (`<release>.nzb`), `nzbname` = the release, `cat` only when a category is resolved (R5.4), `password` only when there is a reference password; `output=json` and the API key go in the query. Success is `status: true` with an `nzo_id` of 1 to 128 letters, digits, `_ . -`; anything else is `rejected` / `invalid_response`.
- **R23.5** Launching a search or adding an NZB file (`POST /api/queue`, `POST /api/queue/nzb`) is refused with 409 `client_not_configured` while the active client is not configured; the message names the client.
- **R23.6** An entry is always followed, stopped and shown in the client recorded on it, whatever the active client is now. An entry with no recorded client belongs to NZBGet.
- **R23.7** SABnzbd progress: the queue is read first, then the history, both filtered by the `nzo_id`; a job in neither is unknown (gone, R20.5). Queue `Queued`, `Grabbing`, `Propagating` → `queued` (a job of a paused queue → `paused`), `Paused` → `paused`, `Downloading`, `Fetching`, `Checking` → `downloading`; history `Completed` → `completed`, `Failed` → `failed`, any other history status (`Queued`, `QuickCheck`, `Verifying`, `Repairing`, `Fetching`, `Extracting`, `Moving`, `Running`) → `post_processing`, reported as the post-processing stage with `action_line` as its info. `final_status` is the history status once `Completed` or `Failed`.
- **R23.8** SABnzbd figures: sizes from the queue MB (`mb`, `mbleft`), from the history bytes (`bytes`, `downloaded`; a size of 0 is unknown). Speed (`kbpersec`) and time left (`timeleft`) only while downloading. Health is estimated from `mbmissing` (`1000 × (1 − missing / total)`); the progress of a post-processing stage is never reported. A failed job gives the share downloaded, or no percent when its size is unknown.
- **R23.9** SABnzbd messages: the queue labels are warnings; the history `stage_log` lines are info (`Stage: action`), then `fail_message` is the error, once (its copy in `stage_log` is left out). At most 50, the newest kept, control characters stripped, the API key masked.
- **R23.10** SABnzbd stop: `mode=queue&name=delete&del_files=1` for a job in the queue, `mode=cancel_pp` during post-processing; an answer with `status` false or without the id is `download_stop_failed` (nothing changed). An entry cancelled while sending is withdrawn the same way. An id that is not an `nzo_id` is never sent.
- **R23.11** "Force download" (R16.9 to R16.11) exists only for an NZBGet entry: a SABnzbd entry is never forced (409 `queue_item_not_redownloadable`) and offers no "Force download".
- **R23.12** SABnzbd connection test (`POST /api/settings/sabnzbd/test`, session and CSRF, saved settings): `not_configured` without an API key and no call; else `mode=version` (the version must look like a version), then `mode=get_cats`, which needs the full key. HTTP 401/403 (SABnzbd 5) or an `API Key` error (older versions) is `auth_failed`; redirects are not followed; only fixed codes and the version are answered (R12.1).
- **R23.13** Migration v7 renames, in place: the status `sent_to_nzbget` → `sent_to_client`, the error codes `nzbget_failed` / `nzbget_not_configured` → `client_failed` / `client_not_configured`, `nzbget_category` → `client_category` (entries, feeds and category rules), the NZBID → the text `download_id` with `download_client = nzbget`, and the stored snapshots get `client`, `download_id` and `client_status`. Nothing else changes; the logs are kept.
- **R23.14** (web) Settings > Download client shows a list of the two clients (the active one selected) and the settings of the active client. Choosing another client in the list makes it active at once (`download_client.active`, no separate button); a failed save keeps the active client and shows why; a warning says when the active client is not configured yet (NZBGet without a user name, SABnzbd without an API key). The SABnzbd form mirrors R23.2 and its test saves unsaved changes first.
- **R23.16** API profiles (ADR 0023): each client has one API profile per API Monkarr knows, covering one major version or a range of consecutive major versions with the same API, with the versions that were tested: NZBGet 26.x (tested 26.3) and SABnzbd 5.x (tested 5.2.1). A profile is labelled with its major version (`NZBGet 26.x`) or with both ends of its range (`NZBGet 24.x–26.x`); a range goes up. The profile decides which implementation of the client is used for the send, the follow-up and the stop.
- **R23.17** The NZBGet and SABnzbd settings hold `api_profile`: `auto` (default; a missing value reads as `auto`) or a profile id of that client. Another value is a 422 that does not echo it and saves nothing; an update without it keeps the stored value. The public view shows it.
- **R23.18** With `auto`, the profile follows the version the client reports (NZBGet `version`, SABnzbd `mode=version`): a tested version is `tested`; another version whose major version a profile covers is `untested`; a major version no profile covers uses the profile whose range is nearest, the newer one between two as near (`unknown_major`); a version that cannot be read uses the newest profile (`undetected`). A forced profile is used whatever the version: `forced`, or `forced_mismatch` when the profile does not cover the major version read. A version that was not tested is never refused.
- **R23.19** The version is read by the connection test and, when not known, before a send and before a follow-up; it is kept in memory 1 hour (5 minutes after a failed read) and forgotten when the client's host, port, SSL or URL base change. The read waits at most about 3 seconds and never blocks a send; while one read is running, another caller does not wait for it. Only a value that looks like a version is kept. The NZBGet and SABnzbd connection tests add `api_profile` and `version_status`; a send whose status is `untested`, `unknown_major`, `undetected` or `forced_mismatch` adds one fixed warning line to the entry log.
- **R23.20** (web) The NZBGet and SABnzbd forms have "Client version": "Automatic (recommended)", then one option per profile, named by its major version or range (`SABnzbd 5.x`) without its tested versions; it is saved with the form. A successful test shows the API profile used and, for the statuses of R23.19, a warning naming the version and the profile; a failed test shows only its diagnostic.
- **R23.15** (web) A sent entry says which client holds it ("in SABnzbd"); the gone mention, the stop dialog and the download details ("SABnzbd messages", loading text, last known state) name the entry's client. Info messages are shown with an "Info" badge; missing figures (health, stage progress) are not shown.

## R24 — Direct search (ADR 0002)

- **R24.1** The queue worker searches the Usenet server itself (`NativeSearchRunner`, ADR 0002). A run turns a `RunSpec` into a `RunOutcome`: `succeeded` with the NZB in memory, `failed`, `timeout` or `cancelled` (R6.9). One run at a time (R6.5), bounded by the run time limit (R6.7), cancelled at once by the cancellation of its entry (R6.6).
- **R24.2** The window of R4.5 and R4.6 only bounds the search. Its start and its end are turned into article numbers by a k-ary search on the article number, each known within a tolerance: 1 % of the window (estimated from the two brackets as they narrow), at most a quarter of the first sampling stride (R24.3), at least 2 000 articles. One probe per connection in each round (at most 32; a plain binary search with one connection), the search of a bound stops as soon as it is known within the tolerance, the two bounds searched at the same time with half of the probes each. The first round probes positions at growing distances (x4 from 40 000 articles) from the newest articles of the group instead of from its oldest article; there is no interpolation (dates are too noisy for it to converge). The date of a position is the median date of the articles around it (21, widening to 201 then 2 001 when none has a readable date), so a forged date is outvoted; a position that cannot be dated says nothing. A window older than the oldest article collapses to the oldest articles, a window after the newest one to the newest. The bounds are rounded outward (the range starts after the last position dated before the start and ends at the first position dated at or after the end), so the window is always inside the range whatever the tolerance. The reference moment is placed between the two bounds in proportion.
- **R24.3** The window is read by progressive sampling: probes of 1 000 articles at a stride (200 000 articles, an eighth of a small window, at least two probes), each level ordered by distance from the reference moment and spread over all connections. With no hit the stride is halved and the new offsets are probed; when the stride is at most 16 000 the rest of the window is read in chunks of 25 000, nearest first. With no hit, the whole window has been read at the end (a very short post is never missed, it only costs more), and no article is read twice.
- **R24.4** At the first range with a hit no new probe is launched and everything around the hit is read in requests of 2 500 articles at first, outward on both sides on all connections at once: each connection takes the next request of the side that has advanced the least, a side whose 25 000 farthest articles read hold no match (a clean chunk) advancing four times slower while the post is incomplete. The request size doubles (2 500, 5 000, 10 000, 20 000 at most), with the overview or subject command the race of R24.5 kept, for as long as the completed requests of the current size (the requests of the race itself do not count), measured one by one in articles per second (at least half as many as there are connections, two at least), are at least 10 % faster than those of the previous size; a doubling that is not faster goes back to the previous size for good, so a server whose time is proportional to the articles stays at small requests and a small post never leaves 2 500. A side that has read its clean chunk, and every side once a post is complete, is read in requests of 2 500 again. A side stops when a post is complete and its clean chunk was read, or at the edge of the window; the requests in flight end normally, so what is read past the post is at most the clean chunk and those requests, each of at most 20 000 articles (no article is read twice, and requests never overlap). The first complete post ends the search of the group: the rest of the window is not read. Only the matching headers are kept, never a reply (R24.11).
- **R24.5** The header commands are chosen once per server, on the first connection, by `CAPABILITIES` and a real test on the newest 200 articles of the group: a command that is advertised or accepted but does not answer in the expected shape (`HDR` and `OVER` answer 400 on some providers, `XPAT` never answers on others) is not used, and `XPAT` is never used. Subjects and dates, in order: `XZHDR` (zlib stream), `XFEATURE COMPRESS GZIP` then `XHDR` (same framing), `HDR` / `XHDR` (plain, the RFC 3977 one first when advertised), the overview command itself; the dates come from the overview when the header command has none. Overviews (Message-ID, size, date, poster): `XZVER`, `XOVER` (compressed after `XFEATURE`), `OVER`. When the overview command is compressed it reads the range around the hit itself (R24.4), so every match arrives with its overview and nothing is read again; otherwise the subjects are read and the overviews of the chosen post only (and of the matches that came without one, such as those of the first probe) are read at the end by batched ranges. The poster of the overviews is one shared string. A compressed reply ends with its terminator inside the stream or right after it. A server with no usable overview command fails the run (`search_failed`). The compressed and the plain commands are both tested (the plain ones first on a connection where `XFEATURE` was never enabled, since it cannot be undone): when a server has a compressed command and a plain one for the same job, which one is faster depends on the installation (a fast link often reads plain `XOVER` several times faster than `XZVER`, a slow one the opposite), so the choice is made by a live race, once per run and per job, and kept for the rest of the run (every group). The race of the overviews takes place at the start of the read around the hit (R24.4): the first requests alternate between the compressed command and the plain one, each with `max(2, connections / 4)` timed requests (the ones beyond use the compressed command without counting), all of the same size and on disjoint ranges that the expansion had to read anyway, so nothing is read twice or wasted; each request is timed on its connection (articles per second, from the command to the end of its reply, a range that had to be split or retried says nothing), and once both commands have their requests the plain one replaces the compressed one only when its mean rate is at least 20 % higher (a tie or noise keeps the compressed command). The race of the subjects, for the sampling and the sweep, does the same on the sampling probes; the window bounds are not raced (their requests of 21 articles are bound by latency, a rate per article says nothing about them) and keep reading dates with the negotiated command. A job with a single validated command is not raced. A plain overview read around the hit gives every match its overview like the compressed one, so the final overview pass stays as empty as before. A command whose compressed reply needs `XFEATURE` (`XHDR`, `XOVER`) is only read on a connection where it is enabled, and its plain reply only on a connection where it is not: the pool hands out the framing each read needs and swaps an idle connection of the other framing when it is full (R24.11).
- **R24.6** A header matches when the searched name is a substring of its subject, ignoring case; the poster, the Message-ID and the other fields are never searched. A block of headers without the name is never split into lines.
- **R24.7** The file counter is `[k/N]` (also `<k/N>`, `(k/N)` placed before the segment counter, `k/N`, `k of N`), the file name is the last quoted text, the segment counter is the last `(p/P)`; the `yEnc` keyword is not required. A counter with an index of 0 or above its total is ignored; a subject without counters is one file of one segment whose number of files is unknown.
- **R24.8** A header belongs to the post identified by its header text (lower case, counters and `yEnc` removed; the base file name without part, volume and archive extensions when it is empty) and the number of files N. Files are grouped by name and segments by number: a segment seen twice counts once (the oldest article wins); segments arrive in any order, interleaved with other posts. A post is complete when its N files are all present and each has all its P segments (without a file counter: when every file seen has all its segments).
- **R24.9** A complete post ends the search. When the window is exhausted without one, the best candidate is accepted if at most 1 file and at most 1 % of the segments (counted over the files present) are missing; otherwise there is no NZB (`nzb_not_found`, R16.4). Candidates rank by fewer files missing, then fewer segments missing, then the lowest article number. When the run carries a poster and several candidates remain, the posts whose From contains it (ignoring case) come first; the poster never refuses a post. Segments the server no longer lists are dropped before the tolerance is checked a second time.
- **R24.10** The groups are searched in the order given, each with its own window; the search ends with the first group that yields a complete or acceptable post. A group the server does not have (411) or without article is skipped with a warning.
- **R24.11** The pool opens at most the connections of the Usenet settings (R8.1), as needed, and the selected group stays selected between commands. A command waits at most `overview_timeout` seconds for the server to speak; a command that fails (timeout, closed or broken connection, expired session 480/481/482, corrupt data) is retried on another connection up to `overview_retries` times (R4.11), and only a command that fails every time fails the search (`search_failed`). A header range of 400 articles or more is tried once: if that attempt fails it is read as two halves, each tried the same way (a server can stall on one exact range and answer its halves), and a range of fewer than 400 articles gets all the retries. A refusal (a 4xx or 5xx answer) is not retried and fails the search with its code only. A connection whose reply was not read to its end is closed and never reused. A server that refuses more connections (502) lowers the pool to the number it accepted; refused credentials (481/482) or no accepted connection fail the search. With SSL on, the certificate and the host name are verified (R12.2). A reply line over 16 KiB, or a block over 256 MiB once decompressed, is refused. A header reply is searched as it arrives, in parts of at most 256 KiB, and is never kept: only the unfinished last line of a part is carried over to the next one, and a command retried after a broken reply starts again from nothing.
- **R24.12** The NZB has the canonical DOCTYPE header, the head metas `title` (the release) and `password` (only with a reference password), and one `file` per post file in file order with the poster (From), the date (the newest of its segments), the subject of its first segment, the searched group and its segments sorted by number with their size in bytes and Message-ID; every text is escaped and the characters XML forbids are removed. Its file name is the release name made safe.
- **R24.13** The run writes English lines in fixed formats with numbers and group names only: commands chosen, window, sampling progress (one line per level), the hit, the decision of each race (`Overviews: XZVER 2 100 articles/s per connection, XOVER 7 400 → XOVER`, `Subjects: XZHDR ..., XHDR ... → ...`, numbers grouped by thousands with a space, a gzip command written `XOVER (gzip)`), progress around the hit (one line each time the articles read around it have doubled, from one chunk of 25 000, ending with the current request size: `..., 1627 matching header(s), requests of 5 000`), the result: a few tens of lines at most, whatever the size of the window, so the database is not written at every request. The log is read by the interface from the database only (R17.5): following it never reaches the search. The log starts with the arguments of the run, fixed English lines: `Arguments provided:`, then `Release:` (release title), `Header:` (searched name), `Poster:` (or `none`), `Password:` (`•••••` when there is a reference password, else `none`; never its value), `Groups:`, `Date:` (`DD.MM.YYYY HH:MM:SS UTC` for a post timestamp, `DD.MM.YYYY` for a day only), `Window:` (`DD.MM.YYYY HH:MM UTC to DD.MM.YYYY HH:MM UTC`), `Category:` (client category or `none`) and `Connections:`; each group is announced by `Searching in group '<group>' ...` before it is searched; its `Search done: ...` line ends with the reading rate (`<n> articles/s` over the sampling and the read around the hit), and once the group is concluded a `Timing:` line gives the wall time of each phase (connection, window bounds, sampling, around the hit, final overviews) and the CPU time the process spent during the group search out of its wall time, so a search bound by the client (CPU close to the wall time) is told apart from one bound by the server; every outcome (found, not found, failed, timeout, cancelled when a line can still be written) ends with `Elapsed: 8.4 s` (`1 min 12 s`, `1 h 02 min 03 s`). The searched name, release and poster may be logged; a secret (reference password, Usenet host and credentials) and the text of a server reply never are (a reference password repeated inside the release or the name is masked by R7.1). "No results found in the search window" ends a run without NZB (`nzb_not_found`), "Search failed: ..." a failed run (`search_failed`), "The run exceeded the time limit and was stopped" a timeout (`search_timeout`).

## Test coverage

The `web/tests/...` rows are the frontend mirror of server rules (the server stays the authority); the title after `::` is the Vitest `describe > it` path.

| Rule | Test |
|---|---|
| R1.1 | `api/tests/test_schemas.py::test_mandatory_fields_are_required` |
| R1.1 | `api/tests/test_schemas.py::test_reference_password_may_be_absent` |
| R1.1 | `api/tests/test_schemas.py::test_null_reference_password_means_no_password` |
| R1.1 | `api/tests/test_schemas.py::test_empty_reference_password_means_no_password` |
| R1.1 | `api/tests/test_redaction.py::test_an_empty_secret_is_never_masked` |
| R1.1 | `api/tests/test_redaction.py::test_a_redactor_without_any_secret_changes_nothing` |
| R1.1 | `api/tests/test_nzbget_push.py::test_without_a_password_the_pp_parameters_are_an_empty_object` |
| R1.1 | `api/tests/test_nzbget_push.py::test_without_a_password_the_other_parameters_keep_their_order` |
| R1.1 | `api/tests/test_schemas.py::test_blank_reference_password_is_rejected` |
| R1.1 | `web/tests/lib/grab-form.test.ts::form validation (R1.1, R1.3, R1.5, R2, R4.4) > does not require the reference password (optional)` |
| R1.1 | `api/tests/test_api_queue_launch.py::test_the_post_date_is_mandatory` |
| R1.1 | `api/tests/test_api_queue_launch.py::test_the_subject_is_mandatory` |
| R1.1 | `api/tests/test_api_queue_launch.py::test_a_group_is_mandatory` |
| R1.1 | `api/tests/test_api_queue_launch.py::test_an_empty_password_means_no_password` |
| R1.1 | `api/tests/test_queue_manual.py::test_an_entry_without_password_runs_without_a_password` |
| R1.1 | `api/tests/test_queue_manual.py::test_nzbget_receives_no_password_when_there_is_none` |
| R1.1 | `api/tests/usenet/test_nzb_writer.py::test_the_head_carries_the_release_as_title_and_the_password_only_when_given` |
| R1.1 | `api/tests/test_run_spec.py::test_a_request_without_password_has_no_reference_password` |
| R1.2 | `api/tests/test_schemas.py::test_title_defaults_to_subject` |
| R1.2 | `api/tests/test_schemas.py::test_blank_title_defaults_to_subject` |
| R1.2 | `api/tests/test_parser.py::test_title_defaults_to_subject` |
| R1.2 | `api/tests/test_api_queue_launch.py::test_the_release_defaults_to_the_subject` |
| R1.2 | `api/tests/test_run_spec.py::test_the_title_defaults_to_the_subject` |
| R1.3 | `api/tests/test_validation.py::test_field_rejects_more_than_300_characters` |
| R1.3 | `api/tests/test_validation.py::test_field_rejects_control_characters` |
| R1.3 | `api/tests/test_validation.py::test_source_text_allows_line_separators_and_tabs` |
| R1.3 | `api/tests/test_validation.py::test_source_text_rejects_oversized_text` |
| R1.3 | `api/tests/test_schemas.py::test_field_over_300_characters_is_rejected` |
| R1.3 | `api/tests/test_schemas.py::test_control_characters_are_rejected` |
| R1.3 | `web/tests/lib/validation.test.ts::text fields (R1.3) > refuses a field longer than 300 characters` |
| R1.3 | `web/tests/lib/validation.test.ts::text fields (R1.3) > refuses control characters inside a field` |
| R1.4 | `api/tests/test_schemas.py::test_unknown_category_target_is_rejected` |
| R1.4 | `api/tests/test_schemas.py::test_category_target_defaults_to_none` |
| R1.5 | `api/tests/test_schemas.py::test_post_date_must_be_day_month_year` |
| R1.5 | `api/tests/test_schemas.py::test_post_age_is_not_a_run_field` |
| R1.5 | `api/tests/test_search_window.py::test_invalid_post_day_is_none` |
| R1.5 | `api/tests/test_schemas.py::test_unparseable_post_date_is_rejected` |
| R1.5 | `web/tests/lib/dates.test.ts::parsePostDay (R1.5) > refuses an impossible calendar date` |
| R1.5 | `api/tests/test_api_queue_launch.py::test_the_post_date_must_be_a_real_day_month_year` |
| R1.6 | `api/tests/test_validation.py::test_field_error_never_echoes_value` |
| R1.6 | `api/tests/test_schemas.py::test_validation_error_message_never_echoes_the_password` |
| R1.6 | `api/tests/test_schemas.py::test_validation_error_details_without_input_never_echo_the_password` |
| R1.6 | `api/tests/test_schemas.py::test_reference_password_is_masked_in_repr_and_dump` |
| R1.6 | `api/tests/test_api_queue_launch.py::test_a_refused_request_never_echoes_the_password` |
| R1.7 | `api/tests/test_run_spec.py::test_the_poster_reaches_the_spec_as_a_tie_breaker` |
| R1.7 | `api/tests/test_run_spec.py::test_a_spec_without_poster_has_none` |
| R1.7 | `api/tests/test_poster.py::test_a_manual_entry_stores_the_poster` |
| R1.7 | `api/tests/test_poster.py::test_the_poster_of_a_manual_entry_reaches_the_search` |
| R1.7 | `api/tests/test_poster.py::test_a_manual_entry_without_poster_searches_without_one` |
| R1.7 | `api/tests/test_poster.py::test_a_poster_with_a_control_character_is_refused` |
| R1.7 | `api/tests/test_poster.py::test_a_poster_over_300_characters_is_refused` |
| R1.7 | `api/tests/test_poster.py::test_the_poster_of_a_feed_item_is_stored_and_reaches_the_search` |
| R1.7 | `web/tests/lib/grab-form.test.ts::run request > sends the poster as a tie-breaker (R1.7)` |
| R1.7 | `web/tests/lib/grab-form.test.ts::run request > leaves the poster out when there is none (R1.7)` |
| R1.7 | `web/tests/lib/grab-form.test.ts::run request > leaves an unusable poster out instead of failing the request (R1.7)` |
| R1.8 | `api/tests/test_schemas.py::test_reference_password_keeps_edge_spaces` |
| R1.8 | `api/tests/test_schemas.py::test_text_fields_are_still_trimmed` |
| R1.8 | `api/tests/test_schemas.py::test_reference_password_with_inner_spaces_is_kept_verbatim` |
| R1.8 | `api/tests/test_api_queue_launch.py::test_a_blank_password_is_refused` |
| R2.1 | `api/tests/test_groups.py::test_short_prefix_is_expanded` |
| R2.1 | `api/tests/test_groups.py::test_group_is_lowercased_and_trimmed` |
| R2.1 | `web/tests/lib/validation.test.ts::groups (R2) > expands the a.b. shorthand (R2.1)` |
| R2.2 | `api/tests/test_groups.py::test_invalid_group_shape_is_rejected` |
| R2.3 | `api/tests/test_groups.py::test_strict_list_dedupes_after_normalization_keeping_order` |
| R2.3 | `api/tests/test_groups.py::test_extract_dedupes_multiline_duplicates` |
| R2.3 | `web/tests/lib/validation.test.ts::groups (R2) > deduplicates after normalization, keeping the first order (R2.3)` |
| R2.4 | `api/tests/test_groups.py::test_strict_list_is_capped` |
| R2.4 | `web/tests/lib/validation.test.ts::groups (R2) > flags more than 10 distinct groups (R2.4)` |
| R2.5 | `api/tests/test_groups.py::test_strict_list_rejects_any_invalid_group` |
| R2.5 | `api/tests/test_groups.py::test_extract_counts_but_drops_arbitrary_words` |
| R2.5 | `api/tests/test_api_queue_launch.py::test_an_invalid_group_is_refused` |
| R3.1 | `api/tests/test_parser.py::test_nzblnk_takes_priority_over_labels` |
| R3.1 | `api/tests/test_parser.py::test_nzblnk_keeps_label_fields_it_does_not_carry` |
| R3.1 | `api/tests/test_parser.py::test_malformed_nzblnk_falls_back_to_labels` |
| R3.1 | `api/tests/test_nzblnk.py::test_malformed_uri_is_rejected` |
| R3.2 | `api/tests/test_parser.py::test_full_inline_example` |
| R3.2 | `api/tests/test_parser.py::test_multiline_unaccented_variant_matches_inline` |
| R3.2 | `api/tests/test_parser.py::test_ocr_damaged_accents_in_labels` |
| R3.2 | `api/tests/test_parser.py::test_label_word_inside_value_is_not_a_label` |
| R3.2 | `api/tests/test_parser.py::test_label_with_glued_words_is_recognized` |
| R3.2 | `api/tests/test_parser.py::test_glued_subject_label_does_not_become_groups_label` |
| R3.3 | `api/tests/test_parser.py::test_copy_icon_artifacts_are_trimmed` |
| R3.3 | `api/tests/test_parser.py::test_a_value_stops_at_a_tab` |
| R3.3 | `api/tests/test_parser.py::test_a_value_in_the_cell_after_empty_tab_cells_is_found` |
| R3.3 | `api/tests/test_parser.py::test_a_tab_separated_value_raises_no_invalid_field_warning` |
| R3.3 | `api/tests/test_parser.py::test_tab_separated_groups_are_all_kept` |
| R3.3 | `api/tests/test_parser.py::test_brackets_inside_subject_are_kept` |
| R3.4 | `api/tests/test_parser.py::test_multiline_groups_are_deduped_until_next_label` |
| R3.5 | `api/tests/test_label_priority.py::test_there_is_no_separate_title_field` |
| R3.6 | `api/tests/test_parser.py::test_parser_never_outputs_forum_password` |
| R3.6 | `api/tests/test_parser.py::test_password_label_ends_previous_value` |
| R3.6 | `api/tests/test_parser.py::test_parsed_fields_model_has_no_password_field` |
| R3.6 | `api/tests/test_nzblnk.py::test_password_parameter_is_never_exposed` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_password_parameter_is_read` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_absent_password_parameter_gives_none` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_repeated_password_parameter_is_refused` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_password_with_control_characters_is_refused` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_blank_password_parameter_is_refused` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_pasted_link_fills_the_reference_password` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_prefilled_password_is_flagged_for_proofreading` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_link_without_password_gives_none_and_no_warning` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_unusable_password_is_dropped_with_a_warning` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_malformed_link_gives_no_password` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_password_label_of_the_forum_is_read_only_into_the_reference_password` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_password_is_never_logged` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_screenshot_link_gives_the_password` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > fills the reference password from a pasted NZBLNK link` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > asks to proofread the password filled in from the link` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > fills the password from a screenshot whose text holds a link password` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > clears an earlier password when the new text has no link password` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > mentions NZBLNK links in the paste zone` |
| R3.6 | `api/tests/test_password_label.py::test_the_nzblnk_password_wins_over_the_label` |
| R3.6 | `api/tests/test_password_label.py::test_no_label_warning_when_the_nzblnk_password_wins` |
| R3.6 | `api/tests/test_password_label.py::test_the_label_is_used_when_the_nzblnk_has_no_password` |
| R3.6 | `api/tests/test_password_label.py::test_the_password_label_value_is_never_logged` |
| R3.6 | `api/tests/test_password_label.py::test_the_password_of_a_screenshot_is_never_logged` |
| R3.6 | `api/tests/test_password_label.py::test_the_nzblnk_password_of_a_screenshot_wins_over_the_label` |
| R3.6 | `api/tests/test_parse_nzblnk_password.py::test_screenshot_link_password_is_flagged_for_proofreading` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > fills the reference password from a pasted text` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > fills the reference password from a screenshot answer` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > asks to proofread a password read from a text` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > warns that the text recognition may misread a password read from a screenshot` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > explains an unusable password label value` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > clears an earlier password when the new screenshot has none` |
| R3.6 | `web/tests/components/password-label.test.tsx::Search page: password from the label (ADR 0017) > words the warnings in French` |
| R3.6 | `web/tests/components/nzblnk-password.test.tsx::NZBLNK password (ADR 0017) > warns that the text recognition may misread a link password read from a screenshot` |
| R3.7 | `api/tests/test_parser.py::test_missing_values_stay_unresolved` |
| R3.7 | `api/tests/test_parser.py::test_overlong_value_is_left_unresolved` |
| R3.7 | `api/tests/test_parser.py::test_invalid_age_is_kept_raw_with_warning` |
| R3.8 | `api/tests/test_parser.py::test_a_repeated_label_keeps_its_first_occurrence` |
| R3.9 | `api/tests/test_parser.py::test_orphan_group_line_before_label_is_attached_first` |
| R3.9 | `api/tests/test_parser.py::test_orphan_group_line_does_not_change_previous_field` |
| R3.9 | `api/tests/test_parser.py::test_orphan_group_line_with_copy_artifacts_is_attached` |
| R3.9 | `api/tests/test_parser.py::test_line_with_a_non_group_token_is_not_attached` |
| R3.9 | `api/tests/test_parser.py::test_first_line_of_previous_field_is_never_taken_as_group` |
| R3.9 | `api/tests/test_parser.py::test_orphan_lines_after_ignored_label_are_not_attached` |
| R3.9 | `api/tests/test_parser.py::test_only_lines_directly_before_the_label_are_attached` |
| R3.9 | `api/tests/test_parser.py::test_group_lines_without_groups_label_are_ignored` |
| R3.9 | `api/tests/test_groups.py::test_groups_only_line_rejects_any_other_token` |
| R3.10 | `api/tests/test_ocr.py::test_dark_theme_is_inverted_to_dark_text_on_light` |
| R3.10 | `api/tests/test_ocr.py::test_small_screenshot_is_upscaled_by_an_integer_factor` |
| R3.10 | `api/tests/test_ocr.py::test_upscale_never_exceeds_the_pixel_budget` |
| R3.10 | `api/tests/test_ocr.py::test_coloured_text_on_dark_theme_is_as_bright_as_white_text` |
| R3.10 | `api/tests/test_ocr.py::test_rebuild_lines_puts_a_centred_label_on_its_own_line` |
| R3.10 | `api/tests/test_ocr.py::test_sparse_pass_runs_tesseract_in_sparse_tsv_mode` |
| R3.10 | `api/tests/test_api_parse.py::test_complete_first_pass_skips_the_sparse_pass` |
| R3.10 | `api/tests/test_api_parse.py::test_sparse_pass_is_kept_when_it_resolves_more_fields` |
| R3.10 | `api/tests/test_api_parse.py::test_sparse_pass_is_dropped_when_not_better` |
| R3.10 | `api/tests/test_ocr.py::test_real_tesseract_reads_dark_forum_screenshot` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_lowercase_l_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_uppercase_i_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_digit_one_only_is_not_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_zero_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_uppercase_o_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_lowercase_o_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_pasted_text_is_never_flagged` |
| R3.11 | `api/tests/test_api_parse.py::test_screenshot_subject_with_i_or_l_is_flagged` |
| R3.11 | `api/tests/test_api_parse.py::test_screenshot_subject_without_ambiguous_characters_is_not_flagged` |
| R3.11 | `web/tests/components/hyperlegible.test.tsx::subject character check (R3.11) > highlights exactly the I, l, 0, O and o positions` |
| R3.11 | `web/tests/components/hyperlegible.test.tsx::subject character check (R3.11) > names zero and the letters O and o for screen readers` |
| R3.11 | `api/tests/test_api_parse.py::test_kept_sparse_pass_is_flagged_too` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_lowercase_i_is_flagged` |
| R3.11 | `api/tests/test_parser.py::test_subject_with_uppercase_l_is_flagged` |
| R3.11 | `web/tests/components/character-check-il.test.tsx::character check of i and L (R3.11) > highlights a lowercase i and an uppercase L` |
| R3.11 | `web/tests/components/character-check-il.test.tsx::character check of i and L (R3.11) > names the lowercase i and the uppercase L for screen readers` |
| R3.12 | `api/tests/test_password_label.py::test_the_default_password_aliases_are_the_password_labels` |
| R3.12 | `api/tests/test_password_label.py::test_the_default_aliases_are_the_builtin_dictionary_entry` |
| R3.12 | `api/tests/test_password_label.py::test_a_password_alias_is_not_in_the_default_ignored_list` |
| R3.12 | `api/tests/test_password_label.py::test_the_default_ignored_list_keeps_the_other_labels` |
| R3.12 | `api/tests/test_password_label.py::test_the_password_field_is_optional` |
| R3.12 | `api/tests/test_parse_labels.py::test_the_default_label_fields_are_the_builtin_aliases` |
| R3.12 | `api/tests/test_parse_labels.py::test_the_default_ignored_labels_are_the_builtin_ones` |
| R3.12 | `api/tests/test_parse_labels.py::test_explicit_default_labels_parse_exactly_like_no_labels` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_custom_alias_is_recognised_for_the_subject` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_custom_alias_is_recognised_for_the_release` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_custom_alias_is_recognised_for_the_groups` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_custom_alias_matches_without_accents_or_case` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_removed_default_alias_is_no_longer_recognised` |
| R3.12 | `api/tests/test_parse_labels.py::test_without_its_alias_a_default_label_ends_nothing_and_extracts_nothing` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_field_without_alias_is_never_extracted` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_field_keeps_its_value_when_another_field_is_customised` |
| R3.12 | `api/tests/test_parse_labels.py::test_an_ignored_label_added_stops_the_previous_value` |
| R3.12 | `api/tests/test_parse_labels.py::test_an_ignored_label_is_never_extracted` |
| R3.12 | `api/tests/test_parse_labels.py::test_a_removed_ignored_label_no_longer_ends_the_value` |
| R3.12 | `api/tests/test_parse_labels.py::test_the_label_regex_is_cached_by_content` |
| R3.12 | `api/tests/test_parse_labels.py::test_other_labels_get_another_regex` |
| R3.12 | `api/tests/test_api_parsing_settings.py::test_the_saved_labels_drive_the_text_parse` |
| R3.12 | `api/tests/test_api_parsing_settings.py::test_the_default_labels_no_longer_apply_once_replaced` |
| R3.12 | `web/tests/lib/parsing-form.test.ts::default labels > hold the ten fields in the order of the server` |
| R3.12 | `web/tests/lib/parsing-form.test.ts::default labels > start the subject labels with the long forum label and end with Header` |
| R3.12 | `web/tests/lib/parsing-form.test.ts::default labels > list the eleven ignored labels, the size first (the password labels moved to their own field)` |
| R3.12 | `web/tests/lib/parsing-form.test.ts::default labels > pass the client validation` |
| R3.12 | `web/tests/lib/parsing-form.test.ts::default labels > build back exactly the settings they came from` |
| R3.13 | `api/tests/test_password_label.py::test_the_password_field_accepts_at_most_twenty_aliases` |
| R3.13 | `api/tests/test_password_label.py::test_a_password_alias_cannot_be_another_field_alias` |
| R3.13 | `api/tests/test_password_label.py::test_a_password_alias_cannot_be_an_ignored_label` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_of_80_characters_is_accepted` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_longer_than_80_characters_is_refused_at_its_place` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_empty_alias_is_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_a_blank_alias_is_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_with_a_label_separator_is_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_with_a_control_character_is_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_twenty_aliases_per_field_are_accepted` |
| R3.13 | `api/tests/test_parse_labels.py::test_more_than_twenty_aliases_per_field_are_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_more_than_a_hundred_ignored_labels_are_refused` |
| R3.13 | `api/tests/test_parse_labels.py::test_the_subject_needs_an_alias` |
| R3.13 | `api/tests/test_parse_labels.py::test_the_groups_need_an_alias` |
| R3.13 | `api/tests/test_parse_labels.py::test_the_other_fields_may_have_no_alias` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_used_by_two_fields_is_refused_after_folding` |
| R3.13 | `api/tests/test_parse_labels.py::test_spaces_do_not_make_two_aliases_different` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_ignored_label_cannot_be_a_field_alias` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_alias_spelled_twice_in_one_list_is_accepted` |
| R3.13 | `api/tests/test_parse_labels.py::test_an_unknown_field_is_refused` |
| R3.13 | `api/tests/test_api_parsing_settings.py::test_invalid_labels_are_a_422_located_on_the_alias` |
| R3.13 | `api/tests/test_api_parsing_settings.py::test_a_missing_required_label_is_a_422_located_on_the_field` |
| R3.13 | `api/tests/test_api_parsing_settings.py::test_a_duplicate_label_is_a_422_located_on_the_second_alias` |
| R3.13 | `api/tests/test_api_parsing_settings.py::test_labels_without_the_fields_are_refused` |
| R3.13 | `api/tests/test_api_parsing_settings.py::test_a_422_changes_nothing_and_never_echoes_a_value` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias folding > ignores case, accents and spaces` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses an empty alias` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses a blank alias` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > accepts 80 characters and refuses 81` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses the separator %j` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses a control character` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses an alias already used by another field, after folding` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses an alias already used by an ignored label` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > ignores the spaces when comparing` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > accepts the same alias twice in one list, as the defaults do` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses 21 aliases in a field and accepts 20` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > refuses 101 ignored labels` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > requires an alias for %s` |
| R3.13 | `web/tests/lib/parsing-form.test.ts::alias validation > lets %s have no alias` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_an_exact_entry_removes_every_occurrence` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_an_exact_entry_ignores_the_case` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_an_exact_entry_is_a_literal_text_not_a_pattern` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_regex_entry_removes_every_match` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_regex_entry_ignores_the_case` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_entries_apply_in_list_order` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_the_spaces_left_by_a_removal_are_collapsed` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_the_edges_are_trimmed_after_a_removal` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_value_left_empty_is_absent` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_value_no_entry_touched_is_returned_unchanged` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_without_entries_nothing_changes` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_group_left_empty_is_dropped` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_group_left_invalid_is_dropped` |
| R3.14 | `api/tests/test_parse_exclusions.py::test_a_group_left_valid_is_kept` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_subject_is_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_release_is_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_category_label_is_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_a_category_cleaned_still_resolves_its_target` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_each_group_is_cleaned_and_one_left_empty_is_dropped` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_a_group_dropped_leaves_the_others` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_languages_are_not_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_poster_is_not_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_post_date_is_never_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_post_age_is_never_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_nzblnk_values_are_never_cleaned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_a_subject_emptied_is_absent_and_warned` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_a_release_emptied_falls_back_to_the_subject` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_an_emptied_field_covered_by_an_nzblnk_is_not_reported` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_no_warning_when_the_exclusions_leave_every_value` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_empty_exclusions_give_the_same_parse_as_none` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_the_password_label_still_never_reaches_a_field` |
| R3.15 | `api/tests/test_parse_exclusions.py::test_exclusions_never_touch_a_value_without_a_match` |
| R3.15 | `api/tests/test_api_parsing_settings.py::test_the_saved_exclusions_drive_the_text_parse` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_a_pattern_of_200_characters_is_accepted` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_a_pattern_longer_than_200_characters_is_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_an_empty_pattern_is_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_a_pattern_with_a_control_character_is_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_a_hundred_entries_are_accepted` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_more_than_a_hundred_entries_are_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_an_invalid_regex_is_refused_at_its_place` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_a_regex_matching_the_empty_text_is_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_the_same_text_is_valid_as_an_exact_entry` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_an_unknown_entry_key_is_refused` |
| R3.16 | `api/tests/test_parse_exclusions.py::test_the_exclusions_are_empty_by_default` |
| R3.16 | `api/tests/test_api_parsing_settings.py::test_an_invalid_exclusion_is_a_422_located_on_the_pattern` |
| R3.16 | `api/tests/test_api_parsing_settings.py::test_an_exclusion_matching_the_empty_text_is_a_422` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > refuses an empty pattern` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > accepts 200 characters and refuses 201` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > refuses a control character` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > refuses 101 entries and accepts 100` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > only hints at an invalid regular expression, without blocking` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > only hints at a regular expression matching the empty text` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > does not compile an exact entry` |
| R3.16 | `web/tests/lib/parsing-form.test.ts::exclusion validation > accepts a usable regular expression` |
| R3.17 | `api/tests/test_password_label.py::test_the_preview_answers_the_password_found_with_the_unsaved_labels` |
| R3.17 | `api/tests/test_password_label.py::test_the_preview_answers_no_password_when_the_label_is_not_mapped` |
| R3.17 | `api/tests/test_password_label.py::test_the_preview_flags_the_password_read_from_a_label` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > shows the password found masked` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > does not put the password anywhere in the page while masked` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > reveals the password with the toggle and hides it again` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > shows (empty) when no password was found` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > explains the password warning of the test` |
| R3.17 | `web/tests/components/password-label.test.tsx::Parsing test box: reference password (ADR 0017) > is translated in French, toggle included` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_uses_the_saved_values_when_none_are_given` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_uses_the_unsaved_labels` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_uses_the_unsaved_exclusions` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_an_empty_unsaved_exclusion_list_overrides_the_saved_one` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_has_the_shape_of_the_text_parse` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_saves_nothing` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_reports_the_emptied_fields` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_returns_the_password_only_as_the_reference_password` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_refuses_invalid_unsaved_labels_with_their_location` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_refuses_an_empty_text` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_never_logs_the_text` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_requires_a_session` |
| R3.17 | `api/tests/test_api_parsing_settings.py::test_the_preview_requires_the_csrf_token` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > sends the text with the unsaved labels and exclusions` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > saves nothing` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > shows the resulting fields in a table` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > marks a field that was not found as empty` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > translates the warnings and names the fields emptied by the exclusions` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > says when there is no warning` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > asks for a text first` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > does not call the server while the form has errors` |
| R3.17 | `web/tests/components/parsing-tab.test.tsx::test box > shows the server refusal of the test` |
| R3.18 | `web/tests/components/password-label.test.tsx::Parsing tab: password label field (ADR 0017) > lists the password aliases among the forum fields` |
| R3.18 | `web/tests/components/password-label.test.tsx::Parsing tab: password label field (ADR 0017) > does not mark the password field as required` |
| R3.18 | `web/tests/components/password-label.test.tsx::Parsing tab: password label field (ADR 0017) > says that the value fills the reference password and is never logged` |
| R3.18 | `web/tests/components/password-label.test.tsx::Parsing tab: password label field (ADR 0017) > saves the password aliases with the other labels` |
| R3.18 | `web/tests/components/password-label.test.tsx::Parsing tab: password label field (ADR 0017) > refuses a password alias already used by another field` |
| R3.18 | `web/tests/lib/parsing-form.test.ts::update body > trims the aliases` |
| R3.18 | `web/tests/lib/parsing-form.test.ts::update body > keeps the patterns as typed, spaces included` |
| R3.18 | `web/tests/lib/parsing-form.test.ts::update body > keeps the order of the exclusions` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > is a settings tab placed before the Indexer tab` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > shows the four sections` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > shows the saved labels of a field, one per line` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > marks the subject and the groups as required, not the poster` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > shows the saved ignored labels` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::Parsing settings tab > keeps Save disabled until something changes` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > saves an edited label together with the other values` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > adds a label to a field and puts the focus on it` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > removes a label` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > sends an empty list for a field whose labels were all removed` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > stops adding labels at 20 per field` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > refuses an empty label without calling the server` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > refuses a label with a colon` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > refuses a label already used by another field` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > refuses a subject without any label` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > restores the default labels of the fields, and only those` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::ignored labels editor > adds and saves an ignored label` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::ignored labels editor > removes an ignored label` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::ignored labels editor > restores the default ignored labels, and only those` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > starts empty` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > saves the entries with their regex flag` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > moves an entry up and down` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > cannot move the first entry up nor the last down` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > removes an entry` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > refuses an empty pattern` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > refuses a pattern longer than 200 characters` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > only hints at a regular expression the browser cannot read, and still sends it` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > hints at a regular expression matching the empty text` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::exclusions editor > clears the list with its reset button` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::saving > shows the confirmation and disables Save again` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::saving > shows the server refusal located on the entry, in the language of the page` |
| R3.18 | `web/tests/components/parsing-tab.test.tsx::saving > names the field of a refused label` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > names the tab Analyse and its sections in French` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > translates the field names, the required mark and the buttons` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > keeps the forum labels as they appear on the forum` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > translates the client validation messages` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > translates the server refusals` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > translates the result of the test, its warnings and the emptied fields` |
| R3.18 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > confirms a save in French` |
| R3.19 | `api/tests/test_password_label.py::test_the_value_of_the_password_label_is_found` |
| R3.19 | `api/tests/test_password_label.py::test_every_default_alias_is_recognised` |
| R3.19 | `api/tests/test_password_label.py::test_the_label_is_recognised_without_accents_and_case` |
| R3.19 | `api/tests/test_password_label.py::test_a_custom_alias_is_recognised` |
| R3.19 | `api/tests/test_password_label.py::test_an_alias_removed_from_the_password_field_is_no_longer_read` |
| R3.19 | `api/tests/test_password_label.py::test_the_edges_of_the_value_are_trimmed` |
| R3.19 | `api/tests/test_password_label.py::test_the_inner_spaces_of_the_value_are_kept_as_written` |
| R3.19 | `api/tests/test_password_label.py::test_the_decoration_of_the_value_is_kept_as_written` |
| R3.19 | `api/tests/test_password_label.py::test_the_value_stops_at_the_end_of_the_line` |
| R3.19 | `api/tests/test_password_label.py::test_the_value_on_the_line_after_the_label_is_read` |
| R3.19 | `api/tests/test_password_label.py::test_the_value_stops_at_the_next_label` |
| R3.19 | `api/tests/test_password_label.py::test_the_exclusions_are_not_applied_to_the_password` |
| R3.19 | `api/tests/test_password_label.py::test_the_first_password_label_wins` |
| R3.19 | `api/tests/test_password_label.py::test_a_second_label_is_not_used_when_the_first_value_is_unusable` |
| R3.19 | `api/tests/test_password_label.py::test_an_empty_value_gives_nothing_and_no_warning` |
| R3.19 | `api/tests/test_password_label.py::test_a_text_without_password_label_gives_nothing` |
| R3.19 | `api/tests/test_password_label.py::test_a_value_longer_than_the_field_limit_is_invalid` |
| R3.19 | `api/tests/test_password_label.py::test_a_value_of_the_field_limit_is_accepted` |
| R3.19 | `api/tests/test_password_label.py::test_a_value_with_a_control_character_is_invalid` |
| R3.19 | `api/tests/test_password_label.py::test_a_text_with_a_password_label_fills_the_reference_password` |
| R3.19 | `api/tests/test_password_label.py::test_the_password_read_from_a_label_is_flagged_for_proofreading` |
| R3.19 | `api/tests/test_password_label.py::test_the_forum_password_never_reaches_a_parsed_field` |
| R3.19 | `api/tests/test_password_label.py::test_a_text_without_password_label_has_no_password_and_no_warning` |
| R3.19 | `api/tests/test_password_label.py::test_an_unusable_label_value_is_dropped_with_a_warning` |
| R3.19 | `api/tests/test_password_label.py::test_a_text_with_only_a_password_label_is_not_a_label_source` |
| R3.19 | `api/tests/test_password_label.py::test_the_labels_saved_in_the_settings_decide_the_password_label` |
| R3.19 | `api/tests/test_password_label.py::test_a_screenshot_with_a_password_label_fills_the_reference_password` |
| R3.19 | `api/tests/test_password_label.py::test_the_password_read_from_a_screenshot_is_flagged_for_proofreading` |
| R3.19 | `api/tests/test_password_label.py::test_a_screenshot_without_password_label_has_no_password` |
| R3.19 | `api/tests/test_password_label.py::test_an_unusable_label_value_of_a_screenshot_is_dropped_with_a_warning` |
| R3.19 | `api/tests/test_password_label.py::test_an_inline_slash_separator_is_removed` |
| R3.19 | `api/tests/test_password_label.py::test_an_inline_pipe_separator_is_removed` |
| R3.19 | `api/tests/test_password_label.py::test_a_slash_glued_to_the_password_is_kept` |
| R3.19 | `api/tests/test_password_label.py::test_a_slash_inside_the_password_is_kept` |
| R3.19 | `api/tests/test_password_label.py::test_a_value_made_only_of_a_separator_gives_nothing` |
| R3.19 | `api/tests/test_password_label.py::test_the_label_is_used_when_the_nzblnk_password_is_unusable` |
| R3.20 | `api/tests/test_label_priority.py::test_the_default_release_aliases_end_with_title_and_titre` |
| R3.20 | `api/tests/test_label_priority.py::test_release_wins_over_titre_when_titre_is_first_in_the_text` |
| R3.20 | `api/tests/test_label_priority.py::test_release_wins_over_titre_when_titre_is_last_in_the_text` |
| R3.20 | `api/tests/test_label_priority.py::test_titre_alone_fills_the_release` |
| R3.20 | `api/tests/test_label_priority.py::test_the_order_of_the_aliases_decides_between_title_and_titre` |
| R3.20 | `api/tests/test_label_priority.py::test_the_alias_first_in_the_list_wins_for_another_field` |
| R3.20 | `api/tests/test_label_priority.py::test_a_reordered_list_changes_the_winner` |
| R3.20 | `api/tests/test_label_priority.py::test_the_priority_applies_to_the_date` |
| R3.20 | `api/tests/test_label_priority.py::test_the_priority_applies_to_the_groups` |
| R3.20 | `api/tests/test_label_priority.py::test_the_groups_of_a_lower_alias_are_not_merged` |
| R3.20 | `api/tests/test_label_priority.py::test_the_orphan_group_lines_follow_the_winning_groups_label` |
| R3.20 | `api/tests/test_label_priority.py::test_the_priority_applies_to_the_password_label` |
| R3.20 | `api/tests/test_label_priority.py::test_within_one_alias_the_first_occurrence_wins` |
| R3.20 | `api/tests/test_label_priority.py::test_within_one_alias_an_empty_occurrence_is_passed_over` |
| R3.20 | `api/tests/test_label_priority.py::test_an_empty_higher_alias_gives_way_to_a_filled_lower_one` |
| R3.20 | `api/tests/test_label_priority.py::test_the_value_of_a_lower_alias_does_not_leak_into_the_previous_field` |
| R3.20 | `api/tests/test_label_priority.py::test_the_value_of_a_lower_alias_stops_at_the_next_label` |
| R3.20 | `api/tests/test_api_parsing_settings.py::test_the_preview_follows_the_unsaved_alias_order` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > moves a label down and up` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > cannot move the first label up nor the last one down` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > gives the move buttons a title as well as a name` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > saves the new order of the labels` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > does not move the ignored labels (their order does not matter)` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::forum labels editor > says that the highest label wins, under each list` |
| R3.20 | `web/tests/components/parsing-tab.test.tsx::test box > sends the unsaved order of the labels to the test` |
| R3.20 | `web/tests/i18n/french-parsing.test.tsx::French rendering of the Parsing tab > translates the move buttons and the priority hint of the labels` |
| R3.21 | `api/tests/test_label_migration.py::test_the_saved_titre_aliases_join_the_release_list` |
| R3.21 | `api/tests/test_label_migration.py::test_the_titre_key_is_gone_after_the_next_save` |
| R3.21 | `api/tests/test_label_migration.py::test_an_alias_already_in_the_release_list_is_skipped` |
| R3.21 | `api/tests/test_label_migration.py::test_the_comparison_ignores_accents_case_and_spaces` |
| R3.21 | `api/tests/test_label_migration.py::test_the_release_aliases_stay_first_when_the_limit_is_reached` |
| R3.21 | `api/tests/test_label_migration.py::test_fields_without_titre_are_untouched` |
| R3.21 | `api/tests/test_label_migration.py::test_a_saved_titre_is_still_refused_by_the_api_model` |
| R4.1 | `api/tests/test_search_window.py::test_forum_age_format_is_parsed` |
| R4.1 | `api/tests/test_search_window.py::test_invalid_age_is_none` |
| R4.1 | `api/tests/test_search_window.py::test_absurd_age_is_none` |
| R4.2 | `api/tests/test_search_window.py::test_date_dmy_without_time` |
| R4.2 | `api/tests/test_search_window.py::test_invalid_date_is_none` |
| R4.2 | `api/tests/test_search_window.py::test_date_with_seconds_and_utc_is_an_exact_instant` |
| R4.2 | `api/tests/test_search_window.py::test_the_zero_zones_keep_the_time` |
| R4.2 | `api/tests/test_search_window.py::test_an_offset_is_converted_to_utc` |
| R4.2 | `api/tests/test_search_window.py::test_a_zone_sticks_to_the_time_without_space` |
| R4.2 | `api/tests/test_search_window.py::test_seconds_without_a_zone_stay_a_wall_clock_time` |
| R4.2 | `api/tests/test_search_window.py::test_a_zone_without_seconds_is_accepted` |
| R4.2 | `api/tests/test_search_window.py::test_the_other_separators_take_seconds_and_a_zone` |
| R4.2 | `api/tests/test_search_window.py::test_the_iso_date_takes_seconds_and_a_zone` |
| R4.2 | `api/tests/test_search_window.py::test_the_iso_date_with_seconds_and_an_offset_is_converted` |
| R4.2 | `api/tests/test_search_window.py::test_an_invalid_time_or_zone_is_none` |
| R4.2 | `api/tests/test_nzblnk.py::test_date_unix_timestamp_is_accepted` |
| R4.2 | `api/tests/test_parser.py::test_date_label_with_time_gives_post_time` |
| R4.2 | `api/tests/test_parser.py::test_date_label_without_time_has_no_post_time` |
| R4.2 | `api/tests/test_nzblnk.py::test_unix_timestamp_date_is_exposed_exactly` |
| R4.2 | `api/tests/test_nzblnk.py::test_day_date_has_no_timestamp` |
| R4.2 | `web/tests/components/post-time-field.test.tsx::post time field (24 h text input) > normalizes 9:05 to 09:05 on blur` |
| R4.2 | `web/tests/components/post-time-field.test.tsx::post time field (24 h text input) > is a text input, not a native time input` |
| R4.2 | `web/tests/components/post-time-field.test.tsx::post time field (24 h text input) > accepts 23:45 and sends it as a timestamp` |
| R4.2 | `web/tests/lib/post-time.test.ts::parsePostTime > rejects out-of-range times` |
| R4.3 | `api/tests/test_search_window.py::test_age_from_forum_gives_post_day` |
| R4.3 | `api/tests/test_search_window.py::test_age_crossing_midnight_gives_previous_day` |
| R4.3 | `api/tests/test_parser.py::test_forum_age_is_converted_to_post_day` |
| R4.3 | `api/tests/test_parser.py::test_full_example_deduces_post_day_from_age` |
| R4.3 | `api/tests/test_parser.py::test_date_label_wins_over_age` |
| R4.3 | `api/tests/test_parser.py::test_nzblnk_date_wins_over_labels` |
| R4.3 | `api/tests/test_parser.py::test_age_gives_a_post_timestamp` |
| R4.3 | `api/tests/test_parser.py::test_age_timestamp_is_rounded_down_to_the_minute` |
| R4.3 | `api/tests/test_parser.py::test_date_label_time_wins_over_age` |
| R4.3 | `api/tests/test_parser.py::test_nzblnk_unix_date_gives_exact_timestamp_without_warning` |
| R4.3 | `api/tests/test_parser.py::test_nzblnk_unix_date_fills_the_post_day` |
| R4.3 | `api/tests/test_parser.py::test_nzblnk_unix_date_wins_over_label_time_and_age` |
| R4.3 | `api/tests/test_parser.py::test_date_label_with_time_gives_no_timestamp` |
| R4.3 | `api/tests/test_parser.py::test_no_age_means_no_timestamp_and_no_warning` |
| R4.3 | `api/tests/test_parser.py::test_a_date_label_with_seconds_and_utc_gives_an_exact_timestamp` |
| R4.3 | `api/tests/test_parser.py::test_a_date_label_with_seconds_and_utc_fills_the_utc_post_day` |
| R4.3 | `api/tests/test_parser.py::test_each_zone_form_gives_the_same_instant` |
| R4.3 | `api/tests/test_parser.py::test_an_offset_can_change_the_utc_day` |
| R4.3 | `api/tests/test_parser.py::test_seconds_without_a_zone_stay_a_wall_clock_time` |
| R4.3 | `api/tests/test_parser.py::test_the_slash_and_iso_dates_take_seconds_and_a_zone` |
| R4.3 | `api/tests/test_parser.py::test_an_invalid_time_is_a_date_warning` |
| R4.3 | `api/tests/test_parser.py::test_an_invalid_offset_is_a_date_warning` |
| R4.3 | `api/tests/test_parser.py::test_an_instant_in_the_future_is_dropped_with_a_warning` |
| R4.3 | `api/tests/test_parser.py::test_an_nzblnk_day_of_another_day_drops_the_instant_of_the_label` |
| R4.3 | `api/tests/test_parser.py::test_ocr_text_with_spaces_around_the_colons_is_read_the_same` |
| R4.4 | `api/tests/test_search_window.py::test_future_post_day_is_rejected` |
| R4.4 | `api/tests/test_search_window.py::test_tomorrow_is_tolerated_for_time_zones` |
| R4.4 | `api/tests/test_run_spec.py::test_prepare_run_rejects_a_future_post_date` |
| R4.4 | `api/tests/test_parser.py::test_future_date_is_dropped_with_warning` |
| R4.4 | `api/tests/test_search_window.py::test_timestamp_in_the_future_is_rejected` |
| R4.4 | `api/tests/test_search_window.py::test_timestamp_within_clock_skew_tolerance_is_accepted` |
| R4.4 | `api/tests/test_run_spec.py::test_prepare_run_rejects_a_future_post_timestamp` |
| R4.4 | `api/tests/test_parser.py::test_nzblnk_unix_date_in_the_future_gives_no_timestamp` |
| R4.4 | `web/tests/lib/dates.test.ts::isFutureDay (R4.4) > refuses the day after tomorrow` |
| R4.4 | `api/tests/test_api_queue_launch.py::test_a_post_time_in_the_future_is_a_400` |
| R4.4 | `api/tests/test_api_queue_launch.py::test_a_post_date_in_the_future_is_a_400` |
| R4.5 | `api/tests/test_search_window.py::test_post_day_window_has_six_hour_margins` |
| R4.5 | `api/tests/test_search_window.py::test_a_day_only_window_has_the_post_day_and_no_timestamp` |
| R4.5 | `api/tests/test_search_window.py::test_window_without_timestamp_keeps_day_and_six_hour_margins` |
| R4.5 | `api/tests/usenet/test_window_bounds.py::test_the_window_of_a_day_covers_the_24_hours_of_the_day_plus_margins` |
| R4.5 | `api/tests/usenet/test_engine.py::test_a_day_window_is_searched_around_the_middle_of_the_day` |
| R4.6 | `api/tests/test_search_window.py::test_window_with_timestamp_uses_one_hour_margins` |
| R4.6 | `api/tests/test_search_window.py::test_window_with_timestamp_keeps_it_as_the_reference_moment` |
| R4.6 | `api/tests/test_schemas.py::test_post_timestamp_is_optional` |
| R4.6 | `api/tests/test_schemas.py::test_post_timestamp_null_is_accepted` |
| R4.6 | `api/tests/test_schemas.py::test_post_timestamp_is_accepted` |
| R4.6 | `api/tests/test_api_queue_launch.py::test_a_post_time_of_the_same_day_is_accepted` |
| R4.6 | `api/tests/usenet/test_window_bounds.py::test_the_window_of_a_timestamp_is_centered_on_it_with_the_timestamp_margins` |
| R4.6 | `api/tests/usenet/test_window_bounds.py::test_the_article_range_contains_the_window_and_the_reference_is_inside` |
| R4.6 | `api/tests/test_run_spec.py::test_a_post_time_gives_the_timestamp_margins` |
| R4.7 | `api/tests/test_parser.py::test_age_timestamp_comes_with_the_estimate_warning` |
| R4.7 | `api/tests/test_parser.py::test_label_day_without_time_keeps_its_day_and_takes_the_age_time` |
| R4.7 | `api/tests/test_parser.py::test_age_timestamp_is_dropped_when_label_day_is_over_a_day_away` |
| R4.7 | `api/tests/test_parser.py::test_a_date_label_with_an_explicit_zone_has_no_warning` |
| R4.7 | `api/tests/test_parser.py::test_a_date_label_with_a_zone_wins_over_the_age` |
| R4.7 | `api/tests/test_parser.py::test_an_nzblnk_timestamp_wins_over_a_date_label_with_a_zone` |
| R4.8 | `api/tests/test_search_window.py::test_timestamp_bounds_are_ten_digits` |
| R4.8 | `api/tests/test_search_window.py::test_timestamp_utc_day_one_day_apart_matches` |
| R4.8 | `api/tests/test_search_window.py::test_timestamp_utc_day_two_days_apart_does_not_match` |
| R4.8 | `api/tests/test_schemas.py::test_post_timestamp_out_of_range_is_rejected` |
| R4.8 | `api/tests/test_schemas.py::test_post_timestamp_must_be_an_integer` |
| R4.8 | `api/tests/test_schemas.py::test_post_timestamp_two_days_from_the_post_date_is_rejected` |
| R4.8 | `api/tests/test_schemas.py::test_post_timestamp_one_day_from_the_post_date_is_accepted` |
| R4.8 | `api/tests/test_api_queue_launch.py::test_a_post_timestamp_of_another_day_is_a_mismatch_located_on_it` |
| R4.8 | `api/tests/test_api_queue_launch.py::test_a_post_timestamp_out_of_range_has_its_code` |
| R4.9 | `api/tests/test_settings_models.py::test_search_window_defaults` |
| R4.9 | `api/tests/test_settings_models.py::test_settings_stored_without_a_search_window_load_with_the_defaults` |
| R4.9 | `api/tests/test_settings_models.py::test_search_window_survives_a_storage_round_trip` |
| R4.9 | `api/tests/test_search_window.py::test_window_uses_the_configured_day_margins` |
| R4.9 | `api/tests/test_search_window.py::test_window_uses_the_configured_timestamp_margins` |
| R4.9 | `api/tests/test_search_window.py::test_timestamp_margins_do_not_change_a_day_only_window` |
| R4.9 | `api/tests/test_search_window.py::test_day_margins_do_not_change_a_timestamp_window` |
| R4.9 | `api/tests/test_run_spec.py::test_prepare_run_reads_the_margins_from_the_settings_it_is_given` |
| R4.9 | `api/tests/test_api_settings.py::test_get_returns_the_default_search_window` |
| R4.9 | `api/tests/test_api_settings.py::test_a_partial_search_window_update_keeps_the_other_values` |
| R4.9 | `api/tests/test_settings_models.py::test_partial_search_window_update_keeps_the_other_values` |
| R4.9 | `api/tests/test_settings_models.py::test_search_window_update_leaves_the_other_sections_untouched` |
| R4.9 | `web/tests/lib/search-window-form.test.ts::search window form > has the documented defaults` |
| R4.9 | `web/tests/lib/search-window-form.test.ts::search window form > builds a partial update with the changed margins only` |
| R4.9 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > sends only the changed margins` |
| R4.9 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > restores the defaults in the form without saving` |
| R4.9 | `web/tests/components/post-time-field.test.tsx::post time hint with the saved search window > uses the saved symmetric timestamp margins` |
| R4.9 | `web/tests/components/post-time-field.test.tsx::post time hint with the saved search window > uses the saved day margins when no time is set` |
| R4.9 | `web/tests/components/post-time-field.test.tsx::post time hint with the saved search window > falls back to the defaults when the settings cannot be read` |
| R4.9 | `api/tests/usenet/test_window_bounds.py::test_the_article_range_contains_the_window_and_the_reference_is_inside` |
| R4.10 | `api/tests/test_settings_models.py::test_zero_hours_back_is_refused` |
| R4.10 | `api/tests/test_settings_models.py::test_more_than_168_hours_is_refused` |
| R4.10 | `api/tests/test_settings_models.py::test_hours_back_bounds_are_accepted` |
| R4.10 | `api/tests/test_settings_models.py::test_hours_forward_bounds_are_accepted` |
| R4.10 | `api/tests/test_settings_models.py::test_hours_must_be_whole_non_negative_numbers` |
| R4.10 | `api/tests/test_api_settings.py::test_invalid_search_window_is_a_422_and_changes_nothing` |
| R4.10 | `api/tests/test_api_settings.py::test_search_window_error_names_the_field_without_echoing_the_value` |
| R4.10 | `web/tests/lib/search-window-form.test.ts::search window form > refuses 0 hours before` |
| R4.10 | `web/tests/lib/search-window-form.test.ts::search window form > refuses 0 hours after` |
| R4.10 | `web/tests/lib/search-window-form.test.ts::search window form > accepts 1 hour after` |
| R4.10 | `api/tests/test_settings_models.py::test_zero_hours_forward_is_refused` |
| R4.10 | `api/tests/test_db_migration_v4.py::test_a_saved_zero_hours_after_becomes_one` |
| R4.10 | `api/tests/test_db_migration_v4.py::test_other_margins_are_kept` |
| R4.10 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > refuses 0 hours after and does not call the API` |
| R4.10 | `web/tests/lib/search-window-form.test.ts::search window form > refuses 169 hours` |
| R4.10 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > refuses 0 hours before and does not call the API` |
| R4.10 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > refuses 169 hours after` |
| R4.11 | `api/tests/test_settings_models.py::test_overview_defaults_are_15_seconds_and_3_retries` |
| R4.11 | `api/tests/test_settings_models.py::test_settings_stored_without_overview_values_load_with_the_defaults` |
| R4.11 | `api/tests/test_settings_models.py::test_partial_overview_update_keeps_the_window_margins` |
| R4.11 | `api/tests/test_settings_models.py::test_public_view_shows_the_overview_values` |
| R4.11 | `api/tests/test_api_settings.py::test_overview_values_can_be_updated_alone` |
| R4.11 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > shows the Usenet server requests group with the saved values` |
| R4.11 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > sends only the changed overview value` |
| R4.11 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > restores the overview defaults 15 s and 3 retries` |
| R4.11 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > renders the Usenet server requests group in French` |
| R4.11 | `api/tests/usenet/test_engine.py::test_a_chunk_that_breaks_is_retried_and_the_search_goes_on` |
| R4.11 | `api/tests/usenet/test_nntp_client.py::test_a_command_the_server_never_answers_times_out_and_closes_the_connection` |
| R4.11 | `api/tests/usenet/test_pool.py::test_a_command_that_keeps_failing_fails_the_search_after_its_retries` |
| R4.12 | `api/tests/test_settings_models.py::test_zero_overview_value_is_refused` |
| R4.12 | `api/tests/test_settings_models.py::test_overview_value_above_the_maximum_is_refused` |
| R4.12 | `api/tests/test_settings_models.py::test_overview_bounds_are_accepted` |
| R4.12 | `api/tests/test_settings_models.py::test_overview_timeout_must_be_a_whole_positive_number` |
| R4.12 | `api/tests/test_api_settings.py::test_invalid_overview_values_are_a_422_and_change_nothing` |
| R4.12 | `web/tests/lib/search-window-form.test.ts::overview request settings > refuses a timeout of 0 seconds` |
| R4.12 | `web/tests/lib/search-window-form.test.ts::overview request settings > refuses a timeout above 300 seconds and accepts 300` |
| R4.12 | `web/tests/lib/search-window-form.test.ts::overview request settings > refuses 0 retries and 11 retries, accepts 1 and 10` |
| R4.12 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > refuses a timeout of 0 and does not call the API` |
| R4.12 | `web/tests/components/search-window-tab.test.tsx::Search settings tab > refuses 11 retries` |
| R4.9 | `api/tests/test_settings_models.py::test_post_time_utc_is_off_by_default` |
| R4.9 | `api/tests/test_settings_models.py::test_settings_stored_without_post_time_utc_read_it_as_false` |
| R4.9 | `api/tests/test_api_settings.py::test_post_time_utc_round_trips` |
| R4.9 | `web/tests/lib/search-window-form.test.ts::post_time_utc form value (R4.9) > reads a missing value as false` |
| R4.9 | `web/tests/components/search-window-utc-tab.test.tsx::Search settings: post times in UTC by default (R4.9) > restores the default (unchecked) in the form without saving` |
| R4.9 | `web/tests/components/search-window-utc-tab.test.tsx::Search settings: post times in UTC by default (R4.9) > saves only the changed box` |
| R4.9 | `web/tests/components/search-window-utc-tab.test.tsx::Search settings: post times in UTC by default (R4.9) > is labelled in French` |
| R4.13 | `api/tests/test_api_settings.py::test_non_boolean_post_time_utc_is_a_422_without_echo` |
| R4.13 | `api/tests/test_api_settings.py::test_post_time_utc_update_keeps_the_other_values` |
| R4.13 | `api/tests/test_api_settings.py::test_other_updates_keep_post_time_utc` |
| R4.13 | `api/tests/test_settings_models.py::test_non_boolean_post_time_utc_is_refused` |
| R4.13 | `web/tests/lib/grab-form.test.ts::post time in UTC (R4.13, R4.14) > sends the UTC timestamp when the box is checked` |
| R4.13 | `web/tests/lib/grab-form.test.ts::post time in UTC (R4.13, R4.14) > sends the browser-zone timestamp when the box is unchecked` |
| R4.13 | `web/tests/lib/grab-form.test.ts::post time in UTC (R4.13, R4.14) > keeps the typed day as post_date in both cases` |
| R4.13 | `web/tests/lib/post-time.test.ts::UTC reading of the typed day and time (R4.13) > postTimestamp reads UTC when asked` |
| R4.13 | `web/tests/lib/post-time.test.ts::UTC reading of the typed day and time (R4.13) > a UTC time has no daylight saving gap (02:30 on the spring-forward day stays 02:30)` |
| R4.13 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > sends the typed day and time as UTC when checked` |
| R4.13 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > sends the typed day and time in the browser zone when unchecked` |
| R4.13 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > sits under the post time, as a labelled checkbox described by its hint` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > is unchecked by default` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > starts checked when the saved setting says UTC` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > starts unchecked when the settings cannot be read` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > follows the saved setting on a form typed by hand` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > keeps a choice made before the settings arrive` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > goes back to the saved default after a successful Add to queue` |
| R4.14 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box (R4.13, R4.14) > is kept when leaving the page and coming back` |
| R4.14 | `web/tests/lib/grab-form.test.ts::post time in UTC (R4.13, R4.14) > a chosen box wins over the saved default` |
| R4.15 | `web/tests/lib/post-time.test.ts::UTC reading of the typed day and time (R4.13) > dayAndTimeAt goes back to the same instant in both zones (across the fall-back day)` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > writes an exact timestamp in the browser zone when the box is unchecked` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > writes an exact timestamp in UTC when the box is checked` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > converts the untouched prefill when the box is checked, keeping the instant` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > converts back when the box is unchecked again` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > reinterprets the text, without converting it, once the time was edited` |
| R4.15 | `web/tests/lib/grab-form.test.ts::UTC box and prefilled time (R4.15) > reinterprets a wall-clock time without zone (forum label)` |
| R4.15 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box and a prefilled time (R4.15) > converts the untouched prefill when the box is toggled, keeping the instant` |
| R4.15 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box and a prefilled time (R4.15) > reinterprets the text without converting it once the time was edited` |
| R4.15 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box and a prefilled time (R4.15) > reinterprets a wall-clock time from a forum label` |
| R4.15 | `web/tests/components/post-time-utc.test.tsx::Time is in UTC box and a prefilled time (R4.15) > writes an exact timestamp in UTC when the setting says UTC` |
| R4.16 | `web/tests/lib/post-time.test.ts::searchWindowLines (R4.16) > gives the browser zone line and the UTC line for a local time` |
| R4.16 | `web/tests/lib/post-time.test.ts::searchWindowLines (R4.16) > drops the browser line when the browser is UTC` |
| R4.16 | `web/tests/lib/post-time.test.ts::searchWindowLines (R4.16) > wraps over midnight in each zone on its own` |
| R4.16 | `web/tests/components/post-time-utc.test.tsx::window hint with both zones (R4.16) > shows the browser zone line and the UTC line, under a first line` |
| R4.16 | `web/tests/components/post-time-utc.test.tsx::window hint with both zones (R4.16) > shows both lines too when the box is checked, for the UTC reading` |
| R4.16 | `web/tests/components/post-time-utc.test.tsx::window hint with both zones (R4.16) > shows the lines as separate elements` |
| R4.16 | `web/tests/components/post-time-utc.test.tsx::window hint with both zones (R4.16) > shows only the UTC line when the browser is UTC` |
| R5.1 | `api/tests/test_categories.py::test_series_label_maps_to_sonarr` |
| R5.1 | `api/tests/test_categories.py::test_movies_label_maps_to_radarr` |
| R5.1 | `api/tests/test_categories.py::test_forum_path_with_series_maps_to_sonarr` |
| R5.1 | `api/tests/test_categories.py::test_forum_path_with_movies_maps_to_radarr` |
| R5.2 | `api/tests/test_categories.py::test_matching_ignores_accents_and_case` |
| R5.2 | `api/tests/test_categories.py::test_prefix_rule_does_not_match_mid_label` |
| R5.2 | `api/tests/test_categories.py::test_first_matching_rule_wins` |
| R5.2 | `api/tests/test_categories.py::test_glob_with_many_stars_stays_fast` |
| R5.3 | `api/tests/test_categories.py::test_unknown_label_is_unresolved` |
| R5.3 | `api/tests/test_parser.py::test_unknown_category_is_left_for_the_user` |
| R5.4 | `api/tests/test_categories.py::test_rule_category_overrides_configured_name` |
| R5.4 | `api/tests/test_categories.py::test_none_target_sends_without_category` |
| R5.4 | `api/tests/test_categories.py::test_empty_configured_name_means_no_category` |
| R5.4 | `api/tests/test_run_spec.py::test_prepare_run_applies_the_matching_rule_category` |
| R5.4 | `api/tests/test_run_spec.py::test_prepare_run_ignores_rule_category_when_user_changed_target` |
| R5.4 | `api/tests/test_run_spec.py::test_prepare_run_without_label_uses_configured_name` |
| R5.4 | `web/tests/lib/grab-form.test.ts::run request > sends the forum category label so a rule's NZBGet category applies (R5.4)` |
| R5.4 | `api/tests/test_queue_manual.py::test_the_target_gives_the_settings_category` |
| R5.4 | `api/tests/test_queue_manual.py::test_a_forced_client_category_wins` |
| R6.1 | `api/tests/usenet/test_engine.py::test_the_same_post_is_found_whatever_commands_the_server_has` |
| R6.1 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R6.2 | `api/tests/test_api_queue_launch.py::test_an_unconfigured_usenet_provider_is_a_409` |
| R6.2 | `api/tests/test_queue_worker.py::test_a_missing_usenet_provider_is_usenet_not_configured` |
| R6.2 | `api/tests/usenet/test_engine.py::test_an_incomplete_provider_fails_the_search_at_once` |
| R6.3 | `api/tests/usenet/test_nntp_client.py::test_a_command_with_a_line_break_is_never_sent` |
| R6.3 | `api/tests/usenet/test_nntp_client.py::test_the_tls_certificate_is_verified` |
| R6.3 | `api/tests/usenet/test_engine.py::test_no_secret_reaches_the_log` |
| R6.3 | `api/tests/usenet/test_engine.py::test_wrong_credentials_fail_the_search_without_echoing_them` |
| R6.4 | `api/tests/test_run_spec.py::test_prepare_run_resolves_the_category_from_settings` |
| R6.4 | `api/tests/test_run_spec.py::test_prepare_run_rejects_a_future_post_date` |
| R6.4 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R6.4 | `api/tests/usenet/test_engine.py::test_the_nzb_carries_the_release_and_the_reference_password` |
| R6.4 | `api/tests/test_run_spec.py::test_the_spec_carries_the_request_fields` |
| R6.5 | `api/tests/usenet/test_engine.py::test_a_second_run_while_one_is_in_progress_is_refused` |
| R6.5 | `api/tests/test_queue_manual.py::test_entries_are_processed_in_arrival_order` |
| R6.5 | `api/tests/test_queue_manual.py::test_a_priority_entry_never_interrupts_the_one_in_progress` |
| R6.5 | `api/tests/usenet/test_engine.py::test_a_second_run_while_one_is_in_progress_is_refused` |
| R6.6 | `api/tests/usenet/test_engine.py::test_every_connection_is_closed_at_the_end_of_the_run` |
| R6.6 | `api/tests/usenet/test_engine.py::test_cancelling_a_run_closes_every_connection_and_frees_the_runner` |
| R6.6 | `api/tests/usenet/test_engine.py::test_a_run_over_the_time_limit_ends_timeout` |
| R6.6 | `api/tests/usenet/test_pool.py::test_closing_the_pool_closes_every_connection` |
| R6.7 | `api/tests/test_queue_worker.py::test_a_run_over_the_time_limit_is_search_timeout` |
| R6.7 | `api/tests/test_api_queue.py::test_cancel_of_a_searching_item_stops_its_run_then_cancels` |
| R6.7 | `api/tests/usenet/test_engine.py::test_a_run_over_the_time_limit_ends_timeout` |
| R6.7 | `api/tests/usenet/test_engine.py::test_cancelling_a_run_closes_every_connection_and_frees_the_runner` |
| R6.7 | `api/tests/usenet/test_wiring.py::test_the_run_time_limit_is_read_from_the_environment` |
| R6.7 | `api/tests/usenet/test_wiring.py::test_cancelling_an_entry_during_the_search_stops_the_native_run` |
| R6.8 | `api/tests/test_api_queue_launch.py::test_no_route_reads_or_follows_a_run` |
| R6.8 | `api/tests/test_queue_manual.py::test_a_sent_entry_has_its_times_and_run` |
| R6.9 | `api/tests/test_queue_worker.py::test_error_code_of_a_timeout` |
| R6.9 | `api/tests/test_queue_worker.py::test_error_code_of_a_cancelled_run_is_interrupted` |
| R6.10 | `api/tests/usenet/test_engine.py::test_groups_are_searched_in_order_until_one_has_the_post` |
| R6.10 | `api/tests/usenet/test_engine.py::test_a_group_the_server_does_not_have_is_skipped_with_a_warning` |
| R6.11 | `api/tests/usenet/test_engine.py::test_the_nzb_carries_the_release_and_the_reference_password` |
| R6.11 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R6.12 | `api/tests/usenet/test_engine.py::test_an_nzb_over_the_size_cap_fails_the_run` |
| R6.13 | `api/tests/test_nzb_summary.py::test_the_namespace_is_optional` |
| R6.13 | `api/tests/test_nzb_summary.py::test_the_standard_namespace_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_foreign_namespace_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_the_standard_nzb_doctype_written_by_the_search_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_document_without_doctype_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_doctype_with_an_internal_subset_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_an_entity_declaration_is_refused_even_after_the_standard_doctype` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_second_doctype_is_refused_even_after_the_standard_one` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_lowercase_doctype_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_utf16_cannot_hide_a_doctype` |
| R6.13 | `api/tests/test_nzb_summary.py::test_billion_laughs_is_refused_before_any_expansion` |
| R6.13 | `api/tests/test_nzb_summary.py::test_malformed_xml_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_empty_content_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_non_nzb_root_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_an_nzb_without_file_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_non_numeric_segment_size_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_an_oversized_document_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_error_messages_do_not_echo_the_content` |
| R6.13 | `api/tests/test_nzb_summary.py::test_an_indexer_nzb_1_0_doctype_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_the_https_namespace_of_the_indexers_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_an_indexer_nzb_in_latin_1_with_a_comment_is_read` |
| R6.13 | `api/tests/test_nzb_summary.py::test_any_external_doctype_is_accepted` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_system_doctype_with_an_internal_subset_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_standard_public_doctype_with_an_internal_subset_is_refused` |
| R6.13 | `api/tests/test_nzb_summary.py::test_a_standard_doctype_after_the_root_is_refused` |
| R6.13 | `api/tests/usenet/test_nzb_writer.py::test_the_nzb_passes_the_summary_and_reports_its_counters` |
| R6.13 | `api/tests/usenet/test_nzb_writer.py::test_untrusted_text_is_escaped_and_forbidden_characters_are_dropped` |
| R7.1 | `api/tests/test_redaction.py::test_known_secret_is_masked_anywhere_in_a_line` |
| R7.1 | `api/tests/test_redaction.py::test_every_secret_is_masked` |
| R7.1 | `api/tests/test_redaction.py::test_url_encoded_variants_are_masked` |
| R7.1 | `api/tests/test_redaction.py::test_lowercase_percent_encoding_is_masked` |
| R7.1 | `api/tests/test_redaction.py::test_ansi_sequences_are_stripped` |
| R7.1 | `api/tests/test_redaction.py::test_secret_split_by_ansi_codes_is_still_masked` |
| R7.1 | `api/tests/test_redaction.py::test_control_characters_are_removed` |
| R7.1 | `api/tests/test_redaction.py::test_long_lines_are_capped_after_redaction` |
| R7.1 | `api/tests/test_redaction.py::test_overlapping_secrets_leave_no_leftover` |
| R7.1 | `api/tests/test_queue_logs.py::test_the_reference_password_never_reaches_the_log` |
| R7.1 | `api/tests/test_queue_logs.py::test_the_usenet_credentials_never_reach_the_log` |
| R7.1 | `api/tests/test_queue_logs.py::test_the_stored_log_never_holds_a_secret` |
| R7.1 | `api/tests/usenet/test_engine.py::test_no_secret_reaches_the_log` |
| R7.1 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R7.2 | `api/tests/test_config_store.py::test_secrets_are_encrypted_at_rest_in_the_database` |
| R7.2 | `api/tests/test_config_store.py::test_round_trip` |
| R7.2 | `api/tests/test_config_store.py::test_missing_key_is_a_clear_error` |
| R7.2 | `api/tests/test_config_store.py::test_invalid_key_is_a_clear_error_that_does_not_echo_it` |
| R7.2 | `api/tests/test_config_store.py::test_wrong_key_gives_a_clear_error` |
| R7.2 | `api/tests/test_config_store.py::test_tampered_secret_is_refused` |
| R7.2 | `api/tests/test_config_store.py::test_from_env_without_key_fails` |
| R7.2 | `api/tests/test_config_store.py::test_no_key_is_ever_generated_implicitly` |
| R7.2 | `api/tests/test_api_startup.py::test_missing_secret_key_stops_the_startup_with_a_clear_message` |
| R7.2 | `api/tests/test_api_startup.py::test_invalid_secret_key_stops_the_startup_without_echoing_it` |
| R7.2 | `api/tests/test_api_settings.py::test_settings_are_saved_encrypted` |
| R7.2 | `api/tests/test_api_settings.py::test_unreadable_store_is_a_503_with_a_safe_message` |
| R7.2 | `api/tests/test_settings_storage.py::test_secrets_are_encrypted_in_their_rows` |
| R7.2 | `api/tests/test_settings_storage.py::test_no_secret_is_readable_anywhere_on_disk` |
| R7.2 | `api/tests/test_settings_storage.py::test_a_wrong_key_fails_clearly_when_secrets_are_stored` |
| R7.2 | `api/tests/test_settings_storage.py::test_a_wrong_key_fails_clearly_with_nothing_secret_stored` |
| R7.2 | `api/tests/test_settings_storage.py::test_settings_round_trip_through_a_new_store` |
| R7.2 | `api/tests/test_settings_storage.py::test_a_cleared_secret_has_no_row` |
| R7.2 | `api/tests/test_settings_storage.py::test_a_partial_update_keeps_the_other_values_and_secrets` |
| R7.3 | `api/tests/test_config_store.py::test_file_mode_is_0600_and_directory_0700` |
| R7.3 | `api/tests/test_config_store.py::test_existing_loose_directory_is_tightened` |
| R7.3 | `api/tests/test_config_store.py::test_the_data_directory_only_holds_the_database_files` |
| R7.3 | `api/tests/test_config_store.py::test_failed_write_rolls_back_and_keeps_the_previous_settings` |
| R7.3 | `api/tests/test_config_store.py::test_empty_database_returns_the_defaults` |
| R7.3 | `api/tests/test_config_store.py::test_from_env_reads_key_and_data_dir` |
| R7.3 | `api/tests/test_settings_storage.py::test_the_database_file_and_directory_are_private` |
| R7.3 | `api/tests/test_settings_storage.py::test_missing_sections_load_with_their_defaults` |
| R7.3 | `api/tests/test_db.py::test_the_file_is_0600_and_the_directory_0700` |
| R7.3 | `api/tests/test_db.py::test_a_failing_transaction_is_rolled_back` |
| R7.4 | `api/tests/test_settings_models.py::test_update_without_password_keeps_the_existing_secret` |
| R7.4 | `api/tests/test_settings_models.py::test_update_with_explicit_none_password_keeps_the_existing_secret` |
| R7.4 | `api/tests/test_settings_models.py::test_update_with_a_value_replaces_the_secret` |
| R7.4 | `api/tests/test_settings_models.py::test_update_with_clear_removes_the_secret` |
| R7.4 | `api/tests/test_settings_models.py::test_password_and_clear_together_are_refused` |
| R7.4 | `api/tests/test_settings_models.py::test_public_view_replaces_secrets_by_configured_flag` |
| R7.4 | `api/tests/test_settings_models.py::test_public_view_never_contains_a_secret_value` |
| R7.4 | `api/tests/test_settings_models.py::test_secrets_are_masked_in_repr_and_default_dump` |
| R7.4 | `api/tests/test_settings_models.py::test_storage_dump_contains_the_secret_in_clear` |
| R7.4 | `api/tests/test_config_store.py::test_update_without_password_keeps_the_stored_secret` |
| R7.4 | `api/tests/test_config_store.py::test_update_replaces_then_clears_the_secret` |
| R7.4 | `api/tests/test_config_store.py::test_public_view_from_store_has_no_secret_value` |
| R7.4 | `api/tests/test_api_settings.py::test_get_returns_the_defaults_when_nothing_is_saved` |
| R7.4 | `api/tests/test_api_settings.py::test_get_never_returns_a_secret_value` |
| R7.4 | `api/tests/test_api_settings.py::test_put_without_password_keeps_the_stored_secret` |
| R7.4 | `api/tests/test_api_settings.py::test_put_with_a_password_replaces_it_and_never_echoes_it` |
| R7.4 | `api/tests/test_api_settings.py::test_put_with_clear_password_removes_the_secret` |
| R7.4 | `api/tests/test_api_settings.py::test_password_and_clear_password_together_are_a_422` |
| R7.4 | `web/tests/lib/settings-form.test.ts::secret semantics (R7.4) > keeps the stored secret when the input is empty (no password key)` |
| R7.4 | `web/tests/lib/settings-form.test.ts::secret semantics (R7.4) > clears the secret on the explicit action` |
| R7.5 | `api/tests/test_run_spec.py::test_spec_repr_hides_secrets` |
| R7.5 | `api/tests/test_schemas.py::test_reference_password_is_masked_in_repr_and_dump` |
| R7.5 | `api/tests/test_api_queue_launch.py::test_the_response_never_holds_the_password` |
| R7.5 | `api/tests/test_queue_manual.py::test_the_password_is_stored_encrypted` |
| R7.5 | `api/tests/test_queue_manual.py::test_the_password_is_nowhere_in_clear_on_disk` |
| R7.5 | `api/tests/test_queue_manual.py::test_the_password_is_in_no_api_response` |
| R7.5 | `api/tests/test_queue_manual.py::test_a_manual_entry_repr_hides_the_password` |
| R7.5 | `api/tests/test_poster.py::test_the_repr_of_a_manual_entry_hides_everything` |
| R7.6 | `api/tests/test_settings_models.py::test_public_view_shows_the_search_window_values` |
| R7.6 | `api/tests/test_settings_storage.py::test_non_secret_values_are_stored_readable` |
| R7.7 | `api/tests/test_admin_store.py::test_the_hash_is_not_reversibly_encrypted` |
| R7.7 | `api/tests/test_admin_store.py::test_a_silent_rehash_keeps_the_password_change_date` |
| R7.7 | `api/tests/test_api_auth.py::test_stored_hash_is_argon2id_and_the_password_is_never_on_disk` |
| R8.1 | `api/tests/test_settings_models.py::test_valid_hosts_are_accepted` |
| R8.1 | `api/tests/test_settings_models.py::test_invalid_hosts_are_rejected` |
| R8.1 | `api/tests/test_settings_models.py::test_invalid_port_is_rejected` |
| R8.1 | `api/tests/test_settings_models.py::test_port_bounds_are_accepted` |
| R8.1 | `api/tests/test_settings_models.py::test_connections_out_of_range_are_rejected` |
| R8.1 | `api/tests/test_settings_models.py::test_empty_secret_and_control_characters_are_rejected` |
| R8.1 | `api/tests/test_settings_models.py::test_unknown_field_is_rejected` |
| R8.1 | `api/tests/test_settings_models.py::test_category_names_must_be_trimmed` |
| R8.1 | `api/tests/test_api_settings.py::test_invalid_settings_are_a_422_and_change_nothing` |
| R8.1 | `api/tests/test_api_settings.py::test_only_the_fields_sent_are_modified` |
| R8.1 | `api/tests/test_api_settings.py::test_categories_can_be_replaced` |
| R8.2 | `api/tests/test_settings_models.py::test_defaults` |
| R8.2 | `api/tests/test_settings_models.py::test_update_can_replace_category_rules` |
| R8.2 | `api/tests/test_settings_models.py::test_update_of_category_names_keeps_the_rules` |
| R8.2 | `api/tests/test_settings_models.py::test_update_changes_only_explicitly_set_fields` |
| R8.2 | `api/tests/test_settings_models.py::test_update_with_explicit_none_clears_an_optional_field` |
| R8.2 | `api/tests/test_settings_models.py::test_update_of_one_section_leaves_the_others_untouched` |
| R8.3 | `api/tests/test_settings_models.py::test_host_error_never_echoes_the_value` |
| R8.3 | `api/tests/test_settings_models.py::test_invalid_update_value_is_rejected_without_echo` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_the_labels_default_to_the_builtin_ones` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_the_exclusions_default_to_an_empty_list` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_a_database_without_the_sections_reads_the_defaults` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_saved_labels_are_returned_and_stored` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_saved_exclusions_are_returned_with_their_order` |
| R8.4 | `api/tests/test_api_parsing_settings.py::test_an_update_of_another_section_keeps_the_labels` |
| R9.1 | `api/tests/test_ocr.py::test_allowed_formats_are_accepted` |
| R9.1 | `api/tests/test_ocr.py::test_oversized_image_is_rejected_before_any_processing` |
| R9.1 | `api/tests/test_ocr.py::test_image_exactly_at_the_size_limit_passes_the_size_check` |
| R9.1 | `api/tests/test_ocr.py::test_unsupported_format_is_rejected` |
| R9.1 | `api/tests/test_ocr.py::test_non_image_data_is_rejected` |
| R9.1 | `api/tests/test_ocr.py::test_too_many_pixels_is_rejected` |
| R9.1 | `api/tests/test_ocr.py::test_pixel_limit_is_inclusive` |
| R9.1 | `api/tests/test_ocr.py::test_truncated_image_is_rejected` |
| R9.1 | `api/tests/test_ocr.py::test_animated_gif_uses_the_first_frame_only` |
| R9.1 | `api/tests/test_ocr.py::test_transparency_is_flattened_on_white` |
| R9.2 | `api/tests/test_ocr.py::test_tesseract_receives_the_image_on_stdin_and_args_are_a_list` |
| R9.2 | `api/tests/test_ocr.py::test_real_tesseract_recognizes_synthetic_text` |
| R9.3 | `api/tests/test_ocr.py::test_concurrency_is_limited` |
| R9.3 | `api/tests/test_ocr.py::test_timeout_kills_the_process` |
| R9.3 | `api/tests/test_ocr.py::test_tesseract_failure_is_sanitized` |
| R9.3 | `api/tests/test_ocr.py::test_missing_tesseract_binary_is_reported` |
| R9.3 | `api/tests/test_ocr.py::test_error_messages_never_contain_input_data` |
| R9.4 | `api/tests/test_ocr.py::test_ocr_output_is_cleaned_and_capped` |
| R10.1 | `api/tests/test_api_auth.py::test_environment_password_is_ignored_once_a_hash_is_stored` |
| R10.1 | `api/tests/test_api_auth.py::test_changed_password_survives_a_restart` |
| R10.1 | `api/tests/test_api_auth.py::test_stored_hash_is_argon2id_and_the_password_is_never_on_disk` |
| R10.1 | `api/tests/test_api_auth.py::test_production_hasher_is_argon2id` |
| R10.1 | `api/tests/test_api_auth.py::test_hash_is_upgraded_when_the_parameters_are_strengthened` |
| R10.1 | `api/tests/test_api_startup.py::test_first_start_without_admin_password_fails_clearly` |
| R10.1 | `api/tests/test_api_startup.py::test_weak_initial_admin_password_fails_without_echoing_it` |
| R10.1 | `api/tests/test_api_startup.py::test_admin_password_is_not_needed_after_the_first_start` |
| R10.1 | `api/tests/test_api_startup.py::test_the_plaintext_admin_password_is_not_kept_after_startup` |
| R10.1 | `api/tests/test_api_startup.py::test_default_admin_username_is_admin` |
| R10.1 | `api/tests/test_api_startup.py::test_admin_username_comes_from_the_environment` |
| R10.1 | `api/tests/test_api_startup.py::test_invalid_admin_username_is_refused` |
| R10.1 | `api/tests/test_admin_store.py::test_no_hash_before_the_first_start` |
| R10.1 | `api/tests/test_admin_store.py::test_hash_round_trip` |
| R10.1 | `api/tests/test_admin_store.py::test_the_hash_is_stored_as_a_hash_and_the_file_is_private` |
| R10.1 | `api/tests/test_admin_store.py::test_saving_the_hash_does_not_create_settings` |
| R10.1 | `api/tests/test_admin_store.py::test_saving_the_settings_keeps_the_hash` |
| R10.1 | `api/tests/test_admin_store.py::test_replacing_the_hash_keeps_a_single_row_and_the_creation_date` |
| R10.1 | `api/tests/test_admin_store.py::test_a_wrong_key_is_detected_even_without_any_stored_secret` |
| R10.1 | `api/tests/test_admin_store.py::test_an_empty_stored_hash_is_reported_as_corrupt` |
| R10.2 | `api/tests/test_api_auth.py::test_bad_user_and_bad_password_give_identical_responses` |
| R10.2 | `api/tests/test_api_auth.py::test_failure_message_does_not_reveal_which_part_was_wrong` |
| R10.2 | `api/tests/test_api_auth.py::test_every_login_attempt_costs_exactly_one_hash_verification` |
| R10.3 | `api/tests/test_api_auth.py::test_a_failed_login_is_delayed_by_a_fixed_pause` |
| R10.3 | `api/tests/test_api_auth.py::test_sixth_failed_login_from_an_ip_gets_429_with_retry_after` |
| R10.3 | `api/tests/test_api_auth.py::test_correct_password_is_refused_while_the_ip_is_blocked` |
| R10.3 | `api/tests/test_api_auth.py::test_login_works_again_once_the_window_has_passed` |
| R10.3 | `api/tests/test_api_auth.py::test_successful_login_resets_the_failure_count` |
| R10.3 | `api/tests/test_api_auth.py::test_global_failure_limit_blocks_other_addresses` |
| R10.3 | `api/tests/test_api_auth.py::test_wrong_current_passwords_count_toward_the_rate_limit` |
| R10.3 | `api/tests/test_api_auth.py::test_policy_refusals_do_not_count_toward_the_rate_limit` |
| R10.3 | `api/tests/test_login_throttle.py::test_fresh_client_is_not_blocked` |
| R10.3 | `api/tests/test_login_throttle.py::test_ip_is_blocked_after_too_many_failures` |
| R10.3 | `api/tests/test_login_throttle.py::test_other_ip_is_not_blocked_by_a_single_ip_limit` |
| R10.3 | `api/tests/test_login_throttle.py::test_global_limit_blocks_every_ip` |
| R10.3 | `api/tests/test_login_throttle.py::test_block_ends_when_the_window_has_elapsed` |
| R10.3 | `api/tests/test_login_throttle.py::test_retry_after_shrinks_as_time_passes` |
| R10.3 | `api/tests/test_login_throttle.py::test_success_clears_the_ip_failures` |
| R10.3 | `api/tests/test_login_throttle.py::test_forgiven_attempt_does_not_count` |
| R10.4 | `api/tests/test_api_auth.py::test_login_returns_the_session_state_and_a_csrf_token` |
| R10.4 | `api/tests/test_api_auth.py::test_session_cookie_is_httponly_samesite_strict_with_root_path` |
| R10.4 | `api/tests/test_api_auth.py::test_cookie_is_not_secure_over_plain_http_in_auto_mode` |
| R10.4 | `api/tests/test_api_auth.py::test_cookie_is_secure_over_https_in_auto_mode` |
| R10.4 | `api/tests/test_api_auth.py::test_cookie_secure_true_forces_the_flag_over_http` |
| R10.4 | `api/tests/test_api_auth.py::test_cookie_secure_false_never_sets_the_flag_even_over_https` |
| R10.4 | `api/tests/test_api_auth.py::test_session_endpoint_is_anonymous_without_cookie` |
| R10.4 | `api/tests/test_api_auth.py::test_session_endpoint_returns_the_csrf_token_of_the_session` |
| R10.4 | `api/tests/test_api_startup.py::test_cookie_secure_mode_must_be_known` |
| R10.4 | `api/tests/test_api_startup.py::test_cookie_secure_mode_is_case_insensitive` |
| R10.4 | `api/tests/test_sessions.py::test_session_tokens_and_csrf_tokens_are_random_and_distinct` |
| R10.4 | `api/tests/test_sessions.py::test_valid_session_is_found` |
| R10.4 | `api/tests/test_sessions.py::test_unknown_or_empty_token_is_not_found` |
| R10.4 | `api/tests/test_sessions.py::test_number_of_sessions_is_bounded` |
| R10.4 | `api/tests/test_sessions.py::test_tokens_are_not_kept_in_clear_as_keys` |
| R10.4 | `api/tests/test_api_auth.py::test_the_session_cookie_lasts_24_hours_after_login` |
| R10.4 | `api/tests/test_api_auth.py::test_the_rotated_cookie_keeps_the_end_of_the_session` |
| R10.4 | `api/tests/test_sessions.py::test_a_new_session_has_its_whole_lifetime_left` |
| R10.4 | `api/tests/test_sessions.py::test_the_time_left_counts_from_the_creation` |
| R10.4 | `api/tests/test_sessions.py::test_a_rotated_session_keeps_the_same_end` |
| R10.4 | `api/tests/test_sessions.py::test_the_time_left_is_never_negative` |
| R10.5 | `api/tests/test_api_auth.py::test_session_expires_after_24_idle_hours` |
| R10.5 | `api/tests/test_api_auth.py::test_the_session_stays_valid_until_its_24_hours_end` |
| R10.5 | `api/tests/test_api_auth.py::test_session_expires_after_24_hours_even_if_active` |
| R10.5 | `api/tests/test_api_auth.py::test_login_issues_a_new_session_id_each_time` |
| R10.5 | `api/tests/test_api_auth.py::test_login_invalidates_the_session_it_replaces` |
| R10.5 | `api/tests/test_api_auth.py::test_logout_invalidates_the_session_and_clears_the_cookie` |
| R10.5 | `api/tests/test_api_auth.py::test_password_change_rotates_the_current_session` |
| R10.5 | `api/tests/test_sessions.py::test_session_expires_after_the_idle_timeout` |
| R10.5 | `api/tests/test_sessions.py::test_activity_refreshes_the_idle_timer` |
| R10.5 | `api/tests/test_sessions.py::test_session_expires_after_the_absolute_lifetime_despite_activity` |
| R10.5 | `api/tests/test_sessions.py::test_rotation_changes_tokens_but_keeps_the_creation_time` |
| R10.5 | `api/tests/test_sessions.py::test_destroy_invalidates_the_session` |
| R10.5 | `api/tests/test_sessions.py::test_a_session_lasts_24_hours_by_default` |
| R10.6 | `api/tests/test_api_auth.py::test_password_change_switches_the_password` |
| R10.6 | `api/tests/test_api_auth.py::test_password_change_invalidates_every_other_session` |
| R10.6 | `api/tests/test_api_auth.py::test_wrong_current_password_is_refused` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_and_confirmation_must_match` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_shorter_than_five_characters_is_refused` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_of_exactly_five_characters_is_accepted` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_longer_than_three_hundred_characters_is_refused` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_of_exactly_three_hundred_characters_is_accepted` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_must_differ_from_the_current_one` |
| R10.6 | `api/tests/test_api_auth.py::test_new_password_with_control_characters_is_refused` |
| R10.6 | `api/tests/test_sessions.py::test_destroy_others_keeps_only_the_given_session` |
| R10.6 | `web/tests/lib/validation.test.ts::admin password policy (R10.6) > refuses fewer than 5 characters` |
| R10.6 | `web/tests/components/change-password-dialog.test.tsx::change password from the account menu > opens a Change password dialog from the account menu` |
| R10.6 | `web/tests/components/change-password-dialog.test.tsx::change password from the account menu > states the 5 to 300 characters policy` |
| R10.6 | `web/tests/components/change-password-dialog.test.tsx::change password from the account menu > sends the change to the server` |
| R10.7 | `api/tests/test_api_auth.py::test_password_errors_never_echo_a_password` |
| R10.7 | `api/tests/test_api_auth.py::test_login_logging_never_contains_credentials` |
| R10.7 | `api/tests/test_api_startup.py::test_config_repr_hides_the_admin_password` |
| R10.7 | `api/tests/test_queue_manual.py::test_no_secret_reaches_the_application_logs` |
| R11.1 | `api/tests/test_api_csrf_origin.py::test_private_route_requires_a_session` |
| R11.1 | `api/tests/test_api_errors_headers.py::test_health_check_is_public_and_minimal` |
| R11.1 | `api/tests/test_api_static.py::test_static_pages_do_not_need_authentication` |
| R11.1 | `web/tests/lib/api-client.test.ts::401 handling (R11.1) > calls the unauthorized handler and clears the token` |
| R11.1 | `api/tests/test_api_queue_launch.py::test_launching_needs_a_session` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_state_changing_route_without_csrf_token_is_refused` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_state_changing_route_with_a_wrong_csrf_token_is_refused` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_valid_csrf_token_is_accepted` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_csrf_token_of_another_session_is_refused` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_safe_requests_do_not_need_the_csrf_token` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_login_does_not_need_a_csrf_token` |
| R11.2 | `api/tests/test_api_csrf_origin.py::test_csrf_failure_comes_after_authentication_failure` |
| R11.2 | `web/tests/lib/api-client.test.ts::CSRF header (R11.2) > is not sent on GET` |
| R11.2 | `api/tests/test_api_queue_launch.py::test_launching_needs_the_csrf_token` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_foreign_origin_is_refused_on_an_authenticated_request` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_login_from_a_foreign_origin_is_refused` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_origin_must_match_scheme_host_and_port` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_unsafe_request_without_origin_and_referer_is_refused` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_same_origin_referer_is_accepted_when_origin_is_absent` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_foreign_referer_is_refused_when_origin_is_absent` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_safe_requests_are_not_subject_to_the_origin_check` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_extra_allowed_origin_from_the_environment_is_accepted` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_origin_outside_the_allowed_list_is_still_refused` |
| R11.3 | `api/tests/test_api_csrf_origin.py::test_malformed_allowed_origins_setting_fails_at_startup` |
| R11.3 | `api/tests/test_security.py::test_origin_is_normalized` |
| R11.3 | `api/tests/test_security.py::test_invalid_origins_are_refused` |
| R11.3 | `api/tests/test_security.py::test_request_origin_combines_scheme_and_host_header` |
| R11.3 | `api/tests/test_security.py::test_matching_origin_is_allowed` |
| R11.3 | `api/tests/test_security.py::test_other_origin_is_refused` |
| R11.3 | `api/tests/test_security.py::test_extra_origin_is_allowed` |
| R11.3 | `api/tests/test_security.py::test_referer_is_used_only_when_origin_is_absent` |
| R11.3 | `api/tests/test_security.py::test_foreign_referer_is_refused` |
| R11.3 | `api/tests/test_security.py::test_request_without_origin_nor_referer_is_refused` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_run_validation_error_never_echoes_the_reference_password` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_validation_error_details_only_hold_location_type_and_message` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_malformed_json_never_echoes_its_content` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_settings_validation_error_does_not_echo_the_value` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_login_validation_error_does_not_echo_the_password` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_unexpected_error_gives_a_generic_500_without_details` |
| R11.4 | `api/tests/test_api_errors_headers.py::test_500_response_still_carries_the_security_headers` |
| R11.4 | `api/tests/test_api_parse.py::test_parse_text_validation_error_does_not_echo_the_text` |
| R11.4 | `api/tests/test_api_auth.py::test_login_rejects_unknown_fields_and_missing_fields` |
| R11.5 | `api/tests/test_api_errors_headers.py::test_security_headers_are_on_every_response` |
| R11.5 | `api/tests/test_api_errors_headers.py::test_security_headers_are_on_a_refused_origin_response` |
| R11.5 | `api/tests/test_api_errors_headers.py::test_api_responses_are_never_cached` |
| R11.5 | `api/tests/test_api_errors_headers.py::test_csp_forbids_framing_and_base_tag_and_foreign_forms` |
| R11.5 | `api/tests/test_api_errors_headers.py::test_documentation_endpoints_are_not_exposed` |
| R11.5 | `api/tests/test_security.py::test_csp_has_the_mandatory_directives` |
| R11.5 | `api/tests/test_security.py::test_csp_refuses_inline_styles` |
| R11.6 | `api/tests/test_api_errors_headers.py::test_unknown_api_path_is_a_json_404_whatever_the_method` |
| R11.6 | `api/tests/test_api_errors_headers.py::test_declared_oversized_json_body_is_refused_with_413` |
| R11.6 | `api/tests/test_api_errors_headers.py::test_chunked_oversized_body_is_cut_at_the_limit` |
| R11.6 | `api/tests/test_api_errors_headers.py::test_invalid_content_length_is_a_400` |
| R11.6 | `api/tests/test_api_static.py::test_unknown_api_path_never_returns_the_ui_fallback` |
| R11.6 | `api/tests/test_api_parse.py::test_huge_request_is_cut_by_the_global_body_limit` |
| R11.7 | `api/tests/test_api_errors_headers.py::test_access_log_has_method_route_template_status_and_duration_only` |
| R11.7 | `api/tests/test_api_errors_headers.py::test_access_log_does_not_record_request_bodies` |
| R11.7 | `api/tests/test_api_parse.py::test_ocr_text_and_pasted_text_are_never_logged` |
| R11.8 | `api/tests/test_api_queue_launch.py::test_launching_answers_201_with_the_queue_item_shape` |
| R11.8 | `api/tests/test_api_queue_launch.py::test_no_route_reads_or_follows_a_run` |
| R11.9 | `api/tests/test_api_parse.py::test_text_is_parsed_into_fields` |
| R11.9 | `api/tests/test_api_parse.py::test_forum_password_is_answered_only_as_the_reference_password` |
| R11.9 | `api/tests/test_api_parse.py::test_category_rules_come_from_the_saved_settings` |
| R11.9 | `api/tests/test_api_parse.py::test_text_request_rejects_empty_and_oversized_text` |
| R11.9 | `api/tests/test_api_parse.py::test_image_goes_through_ocr_then_parser` |
| R11.9 | `api/tests/test_api_parse.py::test_ocr_errors_map_to_a_status_and_their_stable_code` |
| R11.9 | `api/tests/test_api_parse.py::test_image_over_ten_megabytes_is_refused_with_413` |
| R11.9 | `api/tests/test_api_parse.py::test_image_of_exactly_ten_megabytes_reaches_the_ocr` |
| R11.9 | `api/tests/test_api_parse.py::test_non_image_data_is_refused_by_the_real_engine` |
| R11.9 | `api/tests/test_api_parse.py::test_unsupported_image_format_is_refused_with_415` |
| R11.9 | `api/tests/test_api_parse.py::test_other_content_type_is_refused_with_415` |
| R11.9 | `api/tests/test_api_parse.py::test_multipart_without_the_image_part_is_a_400` |
| R11.9 | `api/tests/test_api_parse.py::test_multipart_without_boundary_is_a_400` |
| R11.9 | `api/tests/test_api_parse.py::test_truncated_multipart_is_a_400_not_a_crash` |
| R11.9 | `api/tests/test_api_parse.py::test_the_image_is_never_written_to_disk` |
| R11.10 | `api/tests/test_api_static.py::test_root_serves_index_html` |
| R11.10 | `api/tests/test_api_static.py::test_existing_file_is_served_with_its_media_type` |
| R11.10 | `api/tests/test_api_static.py::test_path_falls_back_to_dot_html` |
| R11.10 | `api/tests/test_api_static.py::test_path_falls_back_to_directory_index` |
| R11.10 | `api/tests/test_api_static.py::test_unknown_path_serves_404_html_with_status_404` |
| R11.10 | `api/tests/test_api_static.py::test_unknown_path_without_404_page_is_a_plain_404` |
| R11.10 | `api/tests/test_api_static.py::test_missing_static_directory_does_not_break_the_api` |
| R11.10 | `api/tests/test_api_static.py::test_html_is_revalidated_and_hashed_assets_are_immutable` |
| R11.10 | `api/tests/test_api_static.py::test_head_request_is_supported` |
| R11.10 | `api/tests/test_api_static.py::test_path_traversal_never_reaches_a_file_outside_the_static_dir` |
| R11.10 | `api/tests/test_api_static.py::test_resolver_refuses_suspicious_paths` |
| R11.10 | `api/tests/test_api_static.py::test_dotfiles_are_not_served` |
| R11.10 | `api/tests/test_api_static.py::test_symlink_escaping_the_static_dir_is_refused` |
| R11.10 | `api/tests/test_api_static.py::test_symlink_inside_the_static_dir_is_served` |
| R11.10 | `api/tests/test_api_static.py::test_api_routes_win_over_a_static_file_of_the_same_name` |
| R11.10 | `api/tests/test_api_static.py::test_decoded_traversal_paths_reaching_the_app_are_refused` |
| R11.10 | `api/tests/test_api_startup.py::test_static_dir_defaults_to_app_static` |
| R12.1 | `api/tests/test_api_settings.py::test_usenet_test_receives_the_saved_settings_and_returns_the_sanitized_result` |
| R12.1 | `api/tests/test_api_settings.py::test_nzbget_test_receives_the_saved_settings` |
| R12.1 | `api/tests/test_api_settings.py::test_usenet_test_without_saved_settings_says_not_configured` |
| R12.1 | `api/tests/test_api_settings.py::test_usenet_test_route_against_a_fake_nntp_server` |
| R12.1 | `api/tests/test_api_settings.py::test_usenet_test_route_reports_a_502` |
| R12.1 | `api/tests/test_api_settings.py::test_nzbget_test_route_against_a_fake_http_server` |
| R12.1 | `api/tests/test_api_settings.py::test_nzbget_test_route_maps_401` |
| R12.1 | `api/tests/test_nntp_check.py::test_server_banner_text_is_never_returned` |
| R12.1 | `api/tests/test_nntp_check.py::test_result_never_contains_the_credentials` |
| R12.1 | `api/tests/test_nntp_check.py::test_result_only_has_the_three_documented_keys` |
| R12.1 | `api/tests/test_nntp_check.py::test_incomplete_settings_are_not_tested` |
| R12.1 | `api/tests/test_nntp_check.py::test_other_greeting_code_is_reported_by_code_only` |
| R12.1 | `api/tests/test_nzbget_check.py::test_invalid_json_is_an_invalid_response_and_is_not_echoed` |
| R12.1 | `api/tests/test_nzbget_check.py::test_unexpected_json_shape_or_version_text_is_refused` |
| R12.1 | `api/tests/test_nzbget_check.py::test_oversized_response_is_refused` |
| R12.1 | `api/tests/test_nzbget_check.py::test_credentials_are_never_in_the_result` |
| R12.1 | `api/tests/test_nzbget_check.py::test_result_has_only_the_documented_keys` |
| R12.1 | `api/tests/test_nzbget_check.py::test_other_http_status_is_reported_by_code_only` |
| R12.2 | `api/tests/test_nntp_check.py::test_user_then_password_accepted_is_ok` |
| R12.2 | `api/tests/test_nntp_check.py::test_user_accepted_without_password_is_ok` |
| R12.2 | `api/tests/test_nntp_check.py::test_greeting_201_posting_prohibited_is_accepted` |
| R12.2 | `api/tests/test_nntp_check.py::test_authentication_failure_481` |
| R12.2 | `api/tests/test_nntp_check.py::test_greeting_502_is_the_too_many_connections_diagnostic` |
| R12.2 | `api/tests/test_nntp_check.py::test_502_after_authinfo_is_also_too_many_connections` |
| R12.2 | `api/tests/test_nntp_check.py::test_garbage_greeting_is_a_protocol_error` |
| R12.2 | `api/tests/test_nntp_check.py::test_empty_greeting_line_is_a_protocol_error` |
| R12.2 | `api/tests/test_nntp_check.py::test_tls_handshake_with_a_trusted_certificate_succeeds` |
| R12.2 | `api/tests/test_nntp_check.py::test_untrusted_certificate_is_a_certificate_diagnostic` |
| R12.2 | `api/tests/test_nntp_check.py::test_certificate_for_another_name_is_refused` |
| R12.2 | `api/tests/test_nntp_check.py::test_ssl_enabled_against_a_plain_server_is_a_tls_error` |
| R12.3 | `api/tests/test_nzbget_check.py::test_version_reply_is_ok_and_returns_the_version` |
| R12.3 | `api/tests/test_nzbget_check.py::test_request_is_a_jsonrpc_version_call_with_basic_auth` |
| R12.3 | `api/tests/test_nzbget_check.py::test_no_authorization_header_without_credentials` |
| R12.3 | `api/tests/test_nzbget_check.py::test_401_is_authentication_failed` |
| R12.3 | `api/tests/test_nzbget_check.py::test_redirects_are_not_followed` |
| R12.4 | `api/tests/test_nntp_check.py::test_silent_server_gives_a_timeout` |
| R12.4 | `api/tests/test_nntp_check.py::test_refused_connection` |
| R12.4 | `api/tests/test_nntp_check.py::test_unresolvable_host_is_host_unreachable` |
| R12.4 | `api/tests/test_nzbget_check.py::test_slow_server_gives_a_timeout` |
| R12.4 | `api/tests/test_nzbget_check.py::test_refused_connection` |
| R12.4 | `api/tests/test_nzbget_check.py::test_https_against_a_plain_server_is_a_tls_error` |
| R12.4 | `api/tests/test_nzbget_check.py::test_untrusted_certificate_is_a_certificate_diagnostic` |
| R13.1 | `api/tests/test_nzb_summary.py::test_counters_are_summed` |
| R13.1 | `api/tests/test_nzb_summary.py::test_groups_are_deduplicated_and_ordered` |
| R13.1 | `api/tests/test_nzb_summary.py::test_posters_are_deduplicated_in_order` |
| R13.1 | `api/tests/test_nzb_summary.py::test_posters_are_capped_at_five` |
| R13.1 | `api/tests/test_nzb_summary.py::test_posted_at_is_the_oldest_file_date_in_utc` |
| R13.1 | `api/tests/test_nzb_summary.py::test_posted_at_is_none_without_dates` |
| R13.1 | `api/tests/test_nzb_summary.py::test_largest_file_subject_is_the_one_with_the_most_bytes` |
| R13.1 | `api/tests/test_nzb_summary.py::test_largest_file_subject_is_truncated_to_300_characters` |
| R13.1 | `api/tests/test_nzb_summary.py::test_control_characters_are_removed_from_text` |
| R13.1 | `api/tests/test_nzb_summary.py::test_par2_is_detected_from_a_subject` |
| R13.1 | `api/tests/test_nzb_summary.py::test_no_par2_when_no_subject_mentions_it` |
| R13.1 | `api/tests/test_nzb_summary.py::test_the_meta_password_value_is_never_in_the_summary` |
| R13.1 | `api/tests/test_api_queue_launch.py::test_launching_answers_201_with_the_queue_item_shape` |
| R13.1 | `api/tests/test_api_queue_launch.py::test_an_unknown_field_is_refused` |
| R13.1 | `api/tests/test_api_queue_launch.py::test_priority_must_be_a_boolean` |
| R13.1 | `api/tests/test_api_queue_launch.py::test_a_queued_entry_is_processed_after_the_launch` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_a_post_date_in_the_future_is_a_400` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_a_post_time_in_the_future_is_a_400` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_an_unconfigured_usenet_provider_is_a_409` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_an_unconfigured_nzbget_is_a_409` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_a_409_stores_nothing` |
| R13.2 | `api/tests/test_api_queue_launch.py::test_a_refused_request_stores_nothing` |
| R13.3 | `api/tests/test_nzbget_push.py::test_the_append_parameters_are_exactly_those_of_the_nzbget_api` |
| R13.3 | `api/tests/test_nzbget_push.py::test_no_category_is_an_empty_string` |
| R13.3 | `api/tests/test_nzbget_push.py::test_without_a_password_the_pp_parameters_are_an_empty_object` |
| R13.3 | `api/tests/test_nzbget_push.py::test_the_request_repr_hides_the_nzb_and_the_password` |
| R13.3 | `api/tests/test_nzbget_push.py::test_a_positive_result_is_the_nzbget_id` |
| R13.3 | `api/tests/test_nzbget_push.py::test_the_call_goes_to_jsonrpc_with_basic_auth` |
| R13.3 | `api/tests/test_nzbget_push.py::test_a_result_of_zero_or_less_is_rejected` |
| R13.3 | `api/tests/test_nzbget_push.py::test_an_unexpected_reply_is_an_invalid_response` |
| R13.3 | `api/tests/test_nzbget_push.py::test_401_is_authentication_failed` |
| R13.3 | `api/tests/test_nzbget_push.py::test_another_http_status_is_an_http_error` |
| R13.3 | `api/tests/test_nzbget_push.py::test_a_redirect_is_not_followed` |
| R13.3 | `api/tests/test_nzbget_push.py::test_a_slow_server_is_a_timeout` |
| R13.3 | `api/tests/test_nzbget_push.py::test_a_refused_connection_is_reported` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_a_manual_entry_has_the_manual_source_and_no_feed` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_a_new_entry_is_queued_at_its_first_attempt` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_the_entry_holds_what_the_search_needs` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_priority_is_off_by_default` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_priority_can_be_asked` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_a_post_time_is_shown_as_the_publication_date` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_the_client_category_of_the_request_is_the_entry_category` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_without_a_forced_category_the_settings_category_of_the_target_is_shown` |
| R13.3 | `api/tests/test_api_queue_launch.py::test_an_empty_password_means_no_password` |
| R13.3 | `api/tests/test_queue_manual.py::test_the_password_is_stored_encrypted` |
| R13.3 | `api/tests/test_db_schema.py::test_new_entries_are_rss_items_without_priority_by_default` |
| R13.3 | `api/tests/test_db_schema.py::test_a_manual_entry_needs_no_feed` |
| R13.3 | `api/tests/test_db_schema.py::test_a_manual_entry_cannot_belong_to_a_feed` |
| R13.3 | `api/tests/test_db_schema.py::test_the_priority_is_zero_or_one` |
| R13.3 | `api/tests/test_poster.py::test_a_manual_entry_without_poster_stores_none` |
| R13.3 | `api/tests/test_poster.py::test_the_schema_v9_adds_the_poster_column_to_existing_entries` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_subject_is_the_search_subject` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_release_is_the_search_title` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_groups_are_the_search_groups` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_password_is_the_reference_password` |
| R13.4 | `api/tests/test_queue_manual.py::test_an_entry_without_password_runs_without_a_password` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_post_day_is_the_search_date` |
| R13.4 | `api/tests/test_queue_manual.py::test_a_post_time_is_the_search_date` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_target_gives_the_settings_category` |
| R13.4 | `api/tests/test_queue_manual.py::test_a_forced_client_category_wins` |
| R13.4 | `api/tests/test_queue_manual.py::test_without_target_the_search_has_no_category` |
| R13.4 | `api/tests/test_queue_manual.py::test_the_found_nzb_is_sent_and_the_download_id_recorded` |
| R13.4 | `api/tests/test_queue_manual.py::test_nzbget_receives_the_release_category_and_password` |
| R13.4 | `api/tests/test_queue_manual.py::test_nzbget_receives_no_password_when_there_is_none` |
| R13.4 | `api/tests/test_queue_manual.py::test_a_search_without_nzb_is_nzb_not_found` |
| R13.4 | `api/tests/test_queue_manual.py::test_nzbget_refusing_the_nzb_is_client_failed` |
| R13.5 | `api/tests/test_queue_manual.py::test_a_manual_entry_is_never_listed_by_newznab` |
| R13.5 | `api/tests/test_queue_manual.py::test_the_trigger_of_a_manual_entry_is_a_404_and_changes_nothing` |
| R13.5 | `api/tests/test_queue_manual.py::test_manual_entries_are_not_counted_in_the_newznab_total` |
| R13.6 | `api/tests/test_queue_manual.py::test_a_failed_manual_entry_can_be_retried_and_goes_through` |
| R13.6 | `api/tests/test_queue_manual.py::test_a_manual_entry_interrupted_by_a_restart_is_requeued_and_sent` |
| R13.6 | `api/tests/test_queue_manual.py::test_a_cancelled_manual_entry_is_never_searched` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::Jump the queue switch > is off by default` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::Jump the queue switch > explains itself with an accessible hint` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::Jump the queue switch > sends priority false when left off` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::Jump the queue switch > sends priority true when switched on` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::Jump the queue switch > goes back to off after a launch` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > posts the search fields to the queue` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > opens the Queue page on the new entry` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > clears step 1 once the entry is created` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > keeps step 1 and stays on the page when the launch fails` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > shows no search progress, review or download step on the page` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch > does not store the reference password in web storage` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch refusals > locates a 422 on the fields` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch refusals > offers no Settings link for another error` |
| R13.7 | `web/tests/components/grab-launch.test.tsx::launch refusals > keeps Launch disabled while the form is incomplete` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page wording > titles the page New download` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page wording > explains under the title that the request joins the queue and goes to NZBGet` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page wording > names the two parts Source and Post details` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page wording > offers the Add to queue action` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page wording > explains the page in French` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page layout > numbers the parts 1 and 2 in the stepper` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page layout > draws the source on a muted panel` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page layout > draws the post details on a card edged with the primary colour` |
| R13.7 | `web/tests/components/grab-layout.test.tsx::new download page layout > hides the step numbers from screen readers` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > shows the source first, the details ahead` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > cannot show the details before a source or a manual entry` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > moves to the details once a text is read, the source summarized` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > goes back to the source on a click, the details summarized` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > marks the source done with a check once the details are shown` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > shows only the panel of the current step` |
| R13.7 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > goes back to the details without losing what was typed` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps the form values when the search page is left and shown again` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps what the user typed by hand` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps the raw source text panel` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps the forum text typed in the text area` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps the parse warnings` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > keeps the Jump the queue switch` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > does not reset step 1 when New search is clicked on the search page` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > writes nothing of step 1 to the browser storage` |
| R13.8 | `web/tests/components/step-one-kept.test.tsx::step 1 kept across pages > revokes the screenshot preview URL when the whole area goes away, not before` |
| R13.9 | `web/tests/components/sidebar.test.tsx::search link > is always labelled New search and goes to the search page, whatever the page` |
| R13.9 | `web/tests/components/sidebar.test.tsx::search link > only shows step 1 when clicked on the search page (no confirmation, no reset)` |
| R13.10 | `web/tests/components/grab-stepper.test.tsx::stepper of the two steps > shows empty search fields when the fields are typed by hand` |
| R13.10 | `web/tests/components/grab-stepper.test.tsx::dynamic search fields > shows no marks for fields typed by hand` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::dynamic search fields > lists the blocks to fix or check first` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::dynamic search fields > marks a missing value to fix and a warned value to check` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::dynamic search fields > marks the values read from the source as detected` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::dynamic search fields > keeps a fixed block in place and drops its mark` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > asks to fix a block with an invalid or missing field` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > asks to check a block a parse warning concerns` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > puts the date and the time in one block` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > asks to check a field the exclusions emptied` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > ignores a warning that concerns no single field` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks that need attention > lists the blocks that need attention first, each group in the usual order` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks the source filled > are the blocks with a value` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks the source filled > include the password when the server found one` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::blocks the source filled > include the category once a target is resolved` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::undetermined category > is undetermined when the source gave none and none is chosen` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::undetermined category > is no longer undetermined once the user chose a destination` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::undetermined category > is not undetermined when the source gave the category` |
| R13.11 | `web/tests/lib/grab-attention.test.ts::undetermined category > asks to check the category block` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::undetermined category > asks to choose the destination when the source gave none` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::undetermined category > drops the notice once a destination is chosen` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::undetermined category > shows no notice when the source gave the category` |
| R13.11 | `web/tests/components/grab-stepper.test.tsx::undetermined category > shows no notice for fields typed by hand` |
| R14.1 | `api/tests/test_db.py::test_a_new_database_is_at_the_latest_schema_version` |
| R14.1 | `api/tests/test_db.py::test_the_database_uses_wal_and_foreign_keys` |
| R14.1 | `api/tests/test_db.py::test_migrating_twice_changes_nothing` |
| R14.1 | `api/tests/test_db.py::test_reopening_keeps_the_data` |
| R14.1 | `api/tests/test_db.py::test_a_database_from_a_newer_version_is_refused` |
| R14.1 | `api/tests/test_db.py::test_an_unknown_item_status_is_refused` |
| R14.1 | `api/tests/test_db.py::test_every_documented_item_status_is_accepted` |
| R14.1 | `api/tests/test_db.py::test_an_item_key_is_unique_per_feed_only` |
| R14.1 | `api/tests/test_db.py::test_an_item_needs_an_existing_feed` |
| R14.1 | `api/tests/test_db.py::test_deleting_a_feed_deletes_its_items` |
| R14.1 | `api/tests/test_db.py::test_the_documented_indexes_exist` |
| R14.1 | `api/tests/test_db.py::test_concurrent_async_writers_are_serialized_without_loss` |
| R14.1 | `api/tests/test_db.py::test_run_executes_off_the_event_loop_thread` |
| R14.1 | `api/tests/test_api_rss_feeds.py::test_feeds_persist_across_a_restart` |
| R14.1 | `api/tests/test_db_schema.py::test_an_rss_item_needs_a_feed` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_create_returns_201_with_the_contract_fields` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_media_type_sets_the_default_category_and_target` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_without_a_media_type_the_feed_is_other` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_explicit_category_and_target_override_the_defaults` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_invalid_feeds_are_refused_with_a_422` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_name_and_url_are_required_on_creation` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_a_partial_update_changes_only_the_given_fields` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_an_explicit_null_clears_a_nullable_field` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_updating_an_unknown_feed_is_a_404` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_the_routes_need_a_session` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_writes_need_the_csrf_token` |
| R14.2 | `api/tests/test_api_rss_feeds.py::test_standard_media_types_set_their_category_and_no_target` |
| R14.2 | `web/tests/components/feed-form-frames.test.tsx::media types > lists Movies and TV series first, then the other standard types` |
| R14.2 | `web/tests/components/feed-form-frames.test.tsx::media types > applies the books category 7000 without download target` |
| R14.2 | `api/tests/test_db_schema.py::test_every_newznab_media_type_is_accepted` |
| R14.2 | `api/tests/test_db_schema.py::test_an_unknown_media_type_is_refused` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_header_values_are_never_returned` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_header_values_are_encrypted_in_the_database` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_a_null_header_value_keeps_the_stored_one` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_a_new_header_value_replaces_the_stored_one` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_an_absent_header_name_is_removed` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_an_update_without_headers_keeps_them_all` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_an_empty_headers_object_removes_them_all` |
| R14.3 | `api/tests/test_api_rss_feeds.py::test_a_validation_error_never_echoes_a_header_value` |
| R14.4 | `api/tests/test_rss_parser.py::test_bare_ampersands_in_urls_are_escaped` |
| R14.4 | `api/tests/test_rss_parser.py::test_existing_entities_are_not_doubled` |
| R14.4 | `api/tests/test_rss_parser.py::test_numeric_entities_are_left_alone` |
| R14.4 | `api/tests/test_rss_parser.py::test_ampersands_inside_cdata_are_left_alone` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_semicolon_after_a_closing_tag_is_dropped` |
| R14.4 | `api/tests/test_rss_parser.py::test_doctype_and_entities_are_refused` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_doctype_is_refused_before_any_network_access` |
| R14.4 | `api/tests/test_rss_parser.py::test_an_oversize_document_is_refused` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_document_at_the_limit_is_accepted` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_document_that_is_not_xml_has_an_explicit_code` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_document_that_is_not_rss_has_an_explicit_code` |
| R14.4 | `api/tests/test_rss_parser.py::test_an_empty_feed_has_no_item_and_no_error` |
| R14.4 | `api/tests/test_rss_parser.py::test_a_declared_latin1_encoding_is_honoured` |
| R14.5 | `api/tests/test_rss_parser.py::test_the_sample_feed_yields_its_two_items` |
| R14.5 | `api/tests/test_rss_parser.py::test_a_repeated_group_is_deduplicated` |
| R14.5 | `api/tests/test_rss_parser.py::test_groups_are_normalized_with_the_groups_module` |
| R14.5 | `api/tests/test_rss_parser.py::test_several_distinct_groups_are_kept_in_order` |
| R14.5 | `api/tests/test_rss_parser.py::test_an_invalid_group_is_dropped_with_a_warning` |
| R14.5 | `api/tests/test_rss_parser.py::test_all_the_fields_of_the_sample_are_read` |
| R14.5 | `api/tests/test_rss_parser.py::test_the_release_falls_back_to_the_title` |
| R14.5 | `api/tests/test_rss_parser.py::test_the_title_falls_back_to_the_release` |
| R14.5 | `api/tests/test_rss_parser.py::test_pub_date_is_converted_to_utc` |
| R14.5 | `api/tests/test_rss_parser.py::test_a_gmt_pub_date_is_read` |
| R14.5 | `api/tests/test_rss_parser.py::test_an_invalid_date_gives_none_and_a_warning_but_keeps_the_item` |
| R14.5 | `api/tests/test_rss_parser.py::test_a_missing_date_is_tolerated_without_warning` |
| R14.5 | `api/tests/test_rss_parser.py::test_missing_optional_fields_are_tolerated` |
| R14.5 | `api/tests/test_rss_parser.py::test_an_item_without_title_nor_release_is_skipped_with_a_warning` |
| R14.5 | `api/tests/test_rss_parser.py::test_the_guid_is_the_dedup_key_when_present` |
| R14.5 | `api/tests/test_rss_parser.py::test_without_a_guid_the_dedup_key_is_a_stable_hash` |
| R14.5 | `api/tests/test_rss_parser.py::test_a_repeated_item_is_kept_once` |
| R14.5 | `api/tests/test_rss_parser.py::test_items_beyond_the_limit_are_ignored_with_a_warning` |
| R14.6 | `api/tests/test_rss_parser.py::test_the_raw_xml_never_holds_the_password_and_is_capped` |
| R14.6 | `api/tests/test_rss_parser.py::test_the_password_is_not_in_the_repr` |
| R14.6 | `api/tests/test_rss_refresh.py::test_the_item_password_is_stored_encrypted_and_can_be_revealed` |
| R14.6 | `api/tests/test_rss_refresh.py::test_an_item_without_a_password_has_none` |
| R14.6 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_never_returns_a_password` |
| R14.6 | `api/tests/test_queue_manual.py::test_the_password_is_stored_encrypted` |
| R14.6 | `api/tests/test_queue_manual.py::test_the_password_is_nowhere_in_clear_on_disk` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_plain_fetch_returns_the_body` |
| R14.7 | `api/tests/test_rss_fetch.py::test_the_default_user_agent_names_the_version` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_custom_user_agent_replaces_the_default` |
| R14.7 | `api/tests/test_rss_fetch.py::test_custom_headers_are_sent` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_non_http_scheme_is_refused_without_any_request` |
| R14.7 | `api/tests/test_rss_fetch.py::test_an_error_status_is_reported_with_its_code` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_redirect_is_followed` |
| R14.7 | `api/tests/test_rss_fetch.py::test_too_many_redirects_are_reported` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_redirect_to_another_scheme_is_refused` |
| R14.7 | `api/tests/test_rss_fetch.py::test_custom_headers_do_not_follow_a_redirect_to_another_origin` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_body_over_the_limit_is_refused_while_streaming` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_declared_length_over_the_limit_is_refused` |
| R14.7 | `api/tests/test_rss_fetch.py::test_transport_errors_have_stable_codes` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_tls_failure_is_classified` |
| R14.7 | `api/tests/test_rss_fetch.py::test_a_dns_failure_is_classified` |
| R14.7 | `api/tests/test_rss_fetch.py::test_error_messages_never_contain_the_url_or_secrets` |
| R14.7 | `api/tests/test_rss_fetch.py::test_header_values_are_not_in_the_source_repr` |
| R14.7 | `api/tests/test_api_rss_feeds.py::test_a_server_error_is_reported_with_a_code_and_no_secret` |
| R14.8 | `api/tests/test_rss_fetch.py::test_byparr_is_asked_for_cookies_only` |
| R14.8 | `api/tests/test_rss_fetch.py::test_byparr_cookies_and_user_agent_are_used_for_the_direct_fetch` |
| R14.8 | `api/tests/test_rss_fetch.py::test_an_unusable_byparr_answer_is_a_byparr_failure` |
| R14.8 | `api/tests/test_rss_fetch.py::test_a_byparr_http_error_is_a_byparr_failure` |
| R14.8 | `api/tests/test_rss_fetch.py::test_an_unreachable_byparr_is_reported_as_such` |
| R14.8 | `api/tests/test_rss_fetch.py::test_byparr_without_a_url_is_not_configured` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_uses_byparr_cookies` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_the_byparr_url_is_not_set_by_default` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_the_byparr_url_is_saved_and_can_be_cleared` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_an_invalid_byparr_url_is_refused` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_a_feed_can_use_byparr_once_its_url_is_set` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_turning_byparr_on_without_its_url_is_refused` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_a_feed_keeps_byparr_when_its_url_is_cleared` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_a_feed_no_longer_takes_its_own_byparr_url` |
| R14.8 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_reports_byparr_not_configured` |
| R14.8 | `api/tests/test_rss_refresh.py::test_a_refresh_fetches_through_the_byparr_url_of_the_settings` |
| R14.8 | `api/tests/test_db_migration_v6.py::test_the_url_of_the_first_feed_using_byparr_becomes_the_setting` |
| R14.8 | `api/tests/test_db_migration_v6.py::test_a_url_of_a_feed_not_using_byparr_is_taken_when_no_feed_uses_it` |
| R14.8 | `api/tests/test_db_migration_v6.py::test_no_byparr_url_anywhere_sets_nothing` |
| R14.8 | `api/tests/test_db_migration_v6.py::test_an_existing_byparr_setting_is_kept` |
| R14.8 | `api/tests/test_db_migration_v6.py::test_feeds_keep_their_byparr_choice_and_lose_their_url_column` |
| R14.8 | `api/tests/test_byparr_check.py::test_byparr_opening_the_test_page_is_ok_and_its_version_is_shown` |
| R14.8 | `api/tests/test_byparr_check.py::test_byparr_is_asked_to_open_prowlarr_s_ping_page_like_prowlarr` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_client_waits_longer_than_byparr_s_own_limit` |
| R14.8 | `api/tests/test_byparr_check.py::test_a_page_byparr_could_not_open_is_challenge_failed` |
| R14.8 | `api/tests/test_byparr_check.py::test_an_unset_url_is_not_configured_without_any_request` |
| R14.8 | `api/tests/test_byparr_check.py::test_an_unexpected_status_is_an_http_error_with_the_status` |
| R14.8 | `api/tests/test_byparr_check.py::test_an_answer_that_is_not_a_byparr_reply_is_invalid` |
| R14.8 | `api/tests/test_byparr_check.py::test_a_suspicious_version_is_not_exposed` |
| R14.8 | `api/tests/test_byparr_check.py::test_network_failures_are_fixed_codes` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_result_never_echoes_the_url_or_the_body` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_route_tests_the_saved_url` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_route_without_a_saved_url_says_not_configured` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_route_needs_a_session_and_a_csrf_token` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_the_default_byparr_timeout_is_60_seconds` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_a_timeout_from_10_to_300_seconds_is_accepted` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_a_timeout_out_of_bounds_is_refused` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_a_timeout_that_is_not_an_integer_is_refused` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_changing_the_timeout_keeps_the_url` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_changing_the_url_keeps_the_timeout` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_the_public_view_shows_the_timeout` |
| R14.8 | `api/tests/test_settings_byparr_timeout.py::test_a_feed_is_fetched_with_the_timeout_of_the_settings` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_saved_timeout_is_byparr_s_max_timeout` |
| R14.8 | `api/tests/test_byparr_check.py::test_the_route_sends_the_saved_timeout` |
| R14.8 | `api/tests/test_rss_fetch.py::test_byparr_gets_the_timeout_of_the_settings_and_monkarr_waits_longer` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr timeout (R14.8) > accepts %j seconds` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr timeout (R14.8) > refuses %j` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr timeout (R14.8) > reads a whole number of seconds` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr timeout (R14.8) > sends only a changed timeout` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::Byparr timeout field (R14.8) > shows the saved timeout, 60 seconds by default` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::Byparr timeout field (R14.8) > saves a changed timeout alone` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::Byparr timeout field (R14.8) > refuses a timeout out of bounds without calling the server` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::links the first Byparr word to the official repository` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::saves the unsaved URL before testing it` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::Byparr tab link and test (R14.8) > explains a test page Byparr could not open` |
| R14.8 | `web/tests/components/byparr-tab-test.test.tsx::opens the Byparr tab from ?tab=byparr` |
| R14.8 | `web/tests/lib/settings-tabs.test.ts::ignores a missing or unknown tab` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > shows an unset URL as an empty field` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > accepts an empty field (Byparr not set) and an http(s) URL` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > refuses what is not an http(s) URL, or one with credentials` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > refuses control characters` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > sends only a changed URL, trimmed` |
| R14.8 | `web/tests/lib/byparr-settings.test.ts::Byparr settings form (R14.8) > clears the URL when the field is emptied` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > is one of the settings tabs` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > shows the saved URL, or an empty field when none is set` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > saves only the byparr section with the typed URL` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > clears the URL when the field is emptied` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > refuses an invalid URL without calling the server` |
| R14.8 | `web/tests/components/byparr-tab.test.tsx::Byparr settings tab (R14.8) > renders in French` |
| R14.8 | `web/tests/components/feeds-page.test.tsx::Byparr fields > disables Use Byparr while Settings > Byparr has no URL, and links to it` |
| R14.8 | `web/tests/components/feeds-page.test.tsx::Byparr fields > shows the Byparr URL of the Settings and sends use_byparr only` |
| R14.8 | `web/tests/components/feeds-page.test.tsx::Byparr fields > lets a feed that uses Byparr turn it off once its URL is cleared, with a warning` |
| R14.8 | `web/tests/lib/feed-form.test.ts::feed request body > sends only use_byparr for Byparr, never a URL (it is a setting)` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_reports_the_items_without_saving` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_returns_at_most_five_items` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_sends_the_user_agent_and_headers` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_defaults_to_the_monkarr_user_agent` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_reuses_the_stored_secrets_of_a_feed` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_the_test_endpoint_does_not_touch_the_stored_feed` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_an_unknown_feed_id_in_the_test_is_a_422` |
| R14.9 | `api/tests/test_api_rss_feeds.py::test_a_document_that_is_not_a_feed_has_an_explicit_code` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_refresh_stores_the_items_and_the_status` |
| R14.10 | `api/tests/test_rss_refresh.py::test_items_are_stored_with_their_fields` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_second_refresh_does_not_duplicate_items` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_refresh_keeps_the_status_and_queue_data_of_known_items` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_refresh_updates_last_seen_at` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_new_item_in_the_feed_is_added` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_fresh_feed_is_not_fetched_again` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_stale_feed_is_fetched_again` |
| R14.10 | `api/tests/test_rss_refresh.py::test_freshness_survives_a_restart_through_last_checked_at` |
| R14.10 | `api/tests/test_rss_refresh.py::test_concurrent_callers_share_one_fetch` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_cancelled_caller_does_not_cancel_the_shared_fetch` |
| R14.10 | `api/tests/test_rss_refresh.py::test_refresh_feeds_skips_disabled_feeds` |
| R14.10 | `api/tests/test_rss_refresh.py::test_refresh_feeds_refreshes_each_feed_once` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_failure_keeps_the_cached_items_and_records_the_error` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_failure_counts_as_a_check_so_the_site_is_not_hammered` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_document_that_is_not_rss_is_a_failure_with_a_code` |
| R14.10 | `api/tests/test_rss_refresh.py::test_a_feed_deleted_during_the_refresh_does_not_break_it` |
| R14.10 | `api/tests/test_rss_refresh.py::test_search_only_returns_items_of_enabled_feeds` |
| R14.10 | `api/tests/test_rss_refresh.py::test_search_filters_by_the_feed_category` |
| R14.10 | `api/tests/test_rss_refresh.py::test_search_query_is_a_case_insensitive_substring_with_wildcards_escaped` |
| R14.10 | `api/tests/test_rss_refresh.py::test_search_orders_by_publication_date_then_paginates` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_delete_removes_the_feed_and_its_items` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_deleting_an_unknown_feed_is_a_404` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_deleting_a_feed_with_an_item_in_progress_is_a_409` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_a_queued_item_does_not_block_the_deletion` |
| R14.11 | `api/tests/test_rss_refresh.py::test_purge_removes_old_indexed_items_only` |
| R14.11 | `api/tests/test_rss_refresh.py::test_purge_keeps_recent_indexed_items` |
| R14.11 | `api/tests/test_rss_refresh.py::test_purge_never_removes_queued_searching_or_sending_items` |
| R14.11 | `api/tests/test_queue_history.py::test_a_stale_indexed_item_keeps_the_30_days_whatever_the_history` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_delete_removes_the_log_lines_of_its_items` |
| R14.11 | `api/tests/test_api_rss_feeds.py::test_delete_keeps_the_items_of_the_other_feeds` |
| R14.11 | `api/tests/test_rss_refresh.py::test_a_forgotten_feed_is_fetched_again_inside_the_cache_duration` |
| R14.12 | `api/tests/test_indexer_settings.py::test_a_rotated_key_verifies` |
| R14.12 | `api/tests/test_indexer_settings.py::test_a_wrong_key_does_not_verify` |
| R14.12 | `api/tests/test_indexer_settings.py::test_without_a_configured_key_nothing_verifies` |
| R14.12 | `api/tests/test_indexer_settings.py::test_rotating_invalidates_the_previous_key` |
| R14.12 | `api/tests/test_indexer_settings.py::test_keys_are_long_random_url_safe_strings` |
| R14.12 | `api/tests/test_indexer_settings.py::test_the_stored_value_is_the_sha256_of_the_key_never_the_key` |
| R14.12 | `api/tests/test_indexer_settings.py::test_an_oversized_candidate_never_verifies` |
| R14.12 | `api/tests/test_indexer_settings.py::test_rotating_keeps_the_other_settings` |
| R14.12 | `api/tests/test_indexer_settings.py::test_the_public_view_exposes_no_key_or_hash` |
| R14.12 | `api/tests/test_indexer_settings.py::test_the_key_route_returns_the_key_once_and_replaces_it` |
| R14.12 | `api/tests/test_indexer_settings.py::test_the_key_route_needs_session_and_csrf` |
| R14.12 | `api/tests/test_indexer_settings.py::test_the_key_route_needs_the_csrf_token` |
| R14.12 | `api/tests/test_indexer_settings.py::test_a_put_cannot_set_the_key_hash` |
| R14.13 | `api/tests/test_indexer_settings.py::test_indexer_defaults` |
| R14.13 | `api/tests/test_indexer_settings.py::test_a_settings_document_without_indexer_loads_with_the_defaults` |
| R14.13 | `api/tests/test_indexer_settings.py::test_rss_cache_outside_30_to_86400_is_refused` |
| R14.13 | `api/tests/test_indexer_settings.py::test_rss_cache_bounds_are_accepted` |
| R14.13 | `api/tests/test_indexer_settings.py::test_rss_cache_must_be_a_whole_number` |
| R14.13 | `api/tests/test_indexer_settings.py::test_an_invalid_public_url_is_refused` |
| R14.13 | `api/tests/test_indexer_settings.py::test_a_valid_public_url_is_normalized` |
| R14.13 | `api/tests/test_indexer_settings.py::test_the_indexer_section_is_updated_through_put` |
| R14.13 | `api/tests/test_indexer_settings.py::test_an_invalid_indexer_update_is_a_422_and_changes_nothing` |
| R14.13 | `api/tests/test_settings_storage.py::test_the_indexer_section_is_updated_partially` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_default_mapping_has_every_field_in_order` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_default_mapping_is_the_one_of_adr_0019` |
| R14.14 | `api/tests/test_rss_mapping.py::test_five_fields_are_required` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_default_mapping_gives_the_same_items_as_no_mapping` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_default_mapping_reads_the_sample_as_before` |
| R14.14 | `api/tests/test_rss_mapping.py::test_a_stored_value_that_is_not_a_mapping_reads_as_the_defaults` |
| R14.14 | `api/tests/test_rss_mapping.py::test_a_stored_mapping_missing_a_field_is_completed_with_the_default` |
| R14.14 | `api/tests/test_rss_mapping.py::test_a_stored_field_with_a_bad_shape_falls_back_to_the_default` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_default_mapping_is_valid` |
| R14.14 | `api/tests/test_rss_mapping.py::test_the_release_falls_back_to_the_title_with_the_default_mapping` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_feed_created_without_mapping_has_the_default_one` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_default_mapping_is_stored_as_null` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_given_mapping_is_stored_and_returned` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_an_update_without_mapping_keeps_the_stored_one` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_an_update_with_a_mapping_replaces_it_entirely` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_row_with_an_unreadable_mapping_reads_as_the_defaults` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_created_feed_without_mapping_returns_the_default_one` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_a_created_feed_returns_the_given_mapping` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_the_listing_returns_the_mapping` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_an_update_with_a_mapping_is_returned` |
| R14.14 | `api/tests/test_rss_mapping_service.py::test_an_update_without_mapping_keeps_it` |
| R14.15 | `api/tests/test_rss_mapping.py::test_valid_sources_are_parsed` |
| R14.15 | `api/tests/test_rss_mapping.py::test_invalid_sources_are_refused` |
| R14.15 | `api/tests/test_rss_mapping.py::test_a_source_of_exactly_200_characters_is_accepted` |
| R14.15 | `api/tests/test_rss_mapping.py::test_a_required_field_without_source_is_refused_with_its_location` |
| R14.15 | `api/tests/test_rss_mapping.py::test_an_optional_field_may_have_no_source` |
| R14.15 | `api/tests/test_rss_mapping.py::test_more_than_five_sources_are_refused_on_the_field` |
| R14.15 | `api/tests/test_rss_mapping.py::test_five_sources_are_accepted` |
| R14.15 | `api/tests/test_rss_mapping.py::test_an_invalid_source_is_located_by_field_and_index` |
| R14.15 | `api/tests/test_rss_mapping.py::test_an_error_never_echoes_the_source` |
| R14.15 | `api/tests/test_rss_mapping.py::test_a_missing_field_is_refused` |
| R14.15 | `api/tests/test_rss_mapping.py::test_an_unknown_field_is_refused_without_echoing_its_name` |
| R14.15 | `api/tests/test_rss_mapping.py::test_the_available_sources_are_all_valid_sources` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_a_required_field_without_source_is_a_422_with_code_and_location` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_an_invalid_source_is_a_422_located_by_field_and_index` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_too_many_sources_is_a_422` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_a_partial_mapping_is_a_422` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_a_null_mapping_is_a_422` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_an_invalid_mapping_on_update_changes_nothing` |
| R14.15 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_refuses_an_invalid_mapping` |
| R14.15 | `web/tests/lib/feed-mapping.test.ts::mapping validation > lets the password have no source, as in a manual search` |
| R14.15 | `web/tests/components/feed-mapping.test.tsx::suggestions and test panel > never flags an absent password as missing` |
| R14.16 | `api/tests/test_rss_mapping.py::test_element_names_are_matched_ignoring_case` |
| R14.16 | `api/tests/test_rss_mapping.py::test_only_direct_children_of_the_item_are_read` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_prefixed_source_reads_the_namespaced_element` |
| R14.16 | `api/tests/test_rss_mapping.py::test_the_prefix_is_resolved_through_the_namespace_uri_of_the_document` |
| R14.16 | `api/tests/test_rss_mapping.py::test_another_prefix_declared_for_the_same_uri_gives_the_same_result` |
| R14.16 | `api/tests/test_rss_mapping.py::test_an_unknown_prefix_matches_nothing` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_name_without_prefix_does_not_match_a_namespaced_element` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_prefixed_source_does_not_match_an_element_without_namespace` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_prefix_declared_on_the_channel_is_known` |
| R14.16 | `api/tests/test_rss_mapping.py::test_an_attribute_source_reads_the_attribute_value` |
| R14.16 | `api/tests/test_rss_mapping.py::test_an_attribute_source_falls_back_when_the_attribute_is_missing` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_filter_selects_the_element_by_attribute_value` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_filter_with_no_matching_element_gives_no_value` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_filter_value_is_compared_exactly` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_filter_without_attribute_reads_the_text` |
| R14.16 | `api/tests/test_rss_mapping.py::test_an_iso_date_from_a_namespaced_element_is_read` |
| R14.16 | `api/tests/test_rss_mapping.py::test_a_doctype_is_still_refused_in_a_document_with_namespaces` |
| R14.16 | `api/tests/test_rss_mapping.py::test_the_available_sources_list_elements_attributes_and_filtered_attributes` |
| R14.16 | `api/tests/test_rss_mapping.py::test_the_available_sources_use_the_prefix_of_the_document` |
| R14.16 | `api/tests/test_rss_mapping.py::test_an_element_in_a_default_namespace_is_not_offered` |
| R14.17 | `api/tests/test_rss_mapping.py::test_a_stored_field_with_a_bad_shape_falls_back_to_the_default` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_first_source_with_a_value_wins` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_empty_source_falls_back_to_the_next` |
| R14.17 | `api/tests/test_rss_mapping.py::test_a_missing_source_falls_back_to_the_next` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_order_of_the_sources_is_the_order_of_the_fallbacks` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_release_falls_back_to_the_title_with_the_default_mapping` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_item_without_a_release_value_is_skipped_with_a_warning` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_subject_can_come_from_another_element` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_display_title_falls_back_to_the_release` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_attribute_source_falls_back_when_the_attribute_is_missing` |
| R14.17 | `api/tests/test_rss_mapping.py::test_every_element_of_the_first_groups_source_is_taken` |
| R14.17 | `api/tests/test_rss_mapping.py::test_a_later_groups_source_is_used_only_when_the_first_is_empty` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_invalid_group_from_a_mapped_source_gives_a_warning` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_publication_date_accepts_rfc_822_and_iso_8601` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_iso_date_from_a_namespaced_element_is_read` |
| R14.17 | `api/tests/test_rss_mapping.py::test_an_invalid_date_gives_a_warning_and_no_date` |
| R14.17 | `api/tests/test_rss_mapping.py::test_the_matched_source_of_the_groups_is_the_one_read` |
| R14.18 | `api/tests/test_rss_mapping.py::test_the_password_element_is_removed_from_the_raw_xml` |
| R14.18 | `api/tests/test_rss_mapping.py::test_the_password_attribute_is_removed_from_the_raw_xml` |
| R14.18 | `api/tests/test_rss_mapping.py::test_a_password_in_a_plain_attribute_is_removed_from_the_raw_xml` |
| R14.18 | `api/tests/test_rss_mapping.py::test_a_password_in_any_fallback_source_is_removed_from_the_raw_xml` |
| R14.18 | `api/tests/test_rss_mapping_service.py::test_the_stored_raw_xml_never_holds_a_mapped_password` |
| R14.19 | `api/tests/test_rss_mapping_service.py::test_a_mapping_change_makes_the_next_refresh_fetch_inside_the_cache_window` |
| R14.19 | `api/tests/test_rss_mapping_service.py::test_an_unchanged_mapping_keeps_the_cache` |
| R14.19 | `api/tests/test_rss_mapping_service.py::test_a_mapping_change_forces_the_refresh_after_a_restart_too` |
| R14.19 | `api/tests/test_rss_mapping_service.py::test_a_mapping_change_re_reads_the_items_and_keeps_their_status` |
| R14.20 | `api/tests/test_rss_mapping.py::test_element_names_are_matched_ignoring_case` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_available_sources_list_elements_attributes_and_filtered_attributes` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_available_sources_use_the_prefix_of_the_document` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_available_sources_are_sorted_and_without_duplicates` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_available_sources_are_all_valid_sources` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_available_sources_are_capped_at_100` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_matched_source_is_the_one_that_gave_the_value` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_matched_source_is_the_fallback_when_the_first_gave_nothing` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_matched_source_is_none_when_no_source_gave_a_value` |
| R14.20 | `api/tests/test_rss_mapping.py::test_the_matched_source_of_the_groups_is_the_one_read` |
| R14.20 | `api/tests/test_rss_mapping.py::test_every_field_has_a_matched_entry` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_reads_the_feed_with_the_mapping_of_the_form` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_without_mapping_uses_the_defaults` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_without_mapping_uses_the_stored_one_of_the_feed` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_lists_the_available_sources` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_reports_the_missing_required_fields_per_item` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_shows_the_password_only_as_a_boolean` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_never_returns_a_password_from_an_element` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_keeps_the_existing_item_keys` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_refuses_an_invalid_mapping` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_does_not_save_the_mapping` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_reports_the_fallback_source_used` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_reports_null_for_a_field_without_value` |
| R14.20 | `api/tests/test_rss_mapping_service.py::test_the_test_endpoint_reports_the_password_source_without_its_value` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_subject_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_release_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_title_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_each_group_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_a_group_left_valid_is_kept_and_the_others_dropped` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_category_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_language_is_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_subtitles_are_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_password_is_never_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_link_and_the_guid_are_never_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_publication_date_is_never_cleaned` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_a_value_emptied_is_absent` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_an_item_whose_release_is_emptied_is_skipped` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_the_identity_of_an_item_does_not_depend_on_the_exclusions` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_without_exclusions_the_values_are_unchanged` |
| R14.21 | `api/tests/test_rss_exclusions.py::test_empty_exclusions_change_nothing` |
| R14.21 | `api/tests/test_poster.py::test_the_exclusions_never_change_the_poster` |
| R14.22 | `api/tests/test_api_parsing_settings.py::test_changing_the_exclusions_forgets_when_the_feeds_were_checked` |
| R14.22 | `api/tests/test_api_parsing_settings.py::test_saving_the_same_exclusions_keeps_the_check_dates` |
| R14.22 | `api/tests/test_api_parsing_settings.py::test_changing_the_labels_keeps_the_check_dates` |
| R14.22 | `api/tests/test_rss_exclusions.py::test_a_refresh_stores_the_cleaned_values` |
| R14.22 | `api/tests/test_rss_exclusions.py::test_an_exclusions_change_makes_the_next_refresh_fetch_inside_the_cache_window` |
| R14.22 | `api/tests/test_rss_exclusions.py::test_unchanged_exclusions_keep_the_cache` |
| R14.22 | `api/tests/test_rss_exclusions.py::test_an_exclusions_change_re_reads_the_items_and_keeps_their_status` |
| R14.23 | `api/tests/test_api_rss_feeds.py::test_a_new_feed_has_no_items` |
| R14.23 | `api/tests/test_api_rss_feeds.py::test_item_stats_count_the_items_of_the_feed_by_stage` |
| R14.23 | `api/tests/test_api_rss_feeds.py::test_item_stats_count_the_entries_removed_from_the_queue_view` |
| R14.23 | `api/tests/test_api_rss_feeds.py::test_item_stats_are_per_feed_and_ignore_manual_entries` |
| R14.23 | `web/tests/components/feeds-page.test.tsx::feed entries > shows how many entries of the feed the database holds` |
| R14.23 | `web/tests/components/feeds-page.test.tsx::feed entries > lists the stages that hold entries and leaves out the empty ones` |
| R14.23 | `web/tests/components/feeds-page.test.tsx::feed entries > shows a feed without entries as zero, without stages` |
| R14.23 | `web/tests/components/feeds-page.test.tsx::delete a feed > says in the confirmation how many entries are deleted with the feed` |
| R14.23 | `web/tests/i18n/french-feeds.test.tsx::French rendering of feeds, queue and indexer > renders the entries of a feed in French` |
| R14.24 | `api/tests/test_sizes.py::test_a_plain_number_is_bytes` |
| R14.24 | `api/tests/test_sizes.py::test_a_unit_is_a_multiple_of_1024` |
| R14.24 | `api/tests/test_sizes.py::test_french_units_and_a_decimal_comma_are_read` |
| R14.24 | `api/tests/test_sizes.py::test_units_ignore_case` |
| R14.24 | `api/tests/test_sizes.py::test_a_zero_size_is_no_size` |
| R14.24 | `api/tests/test_sizes.py::test_a_value_that_is_not_a_size_is_no_size` |
| R14.24 | `api/tests/test_sizes.py::test_a_size_beyond_one_pebibyte_is_refused` |
| R14.24 | `api/tests/test_rss_mapping.py::test_the_size_is_read_from_a_size_element_by_default` |
| R14.24 | `api/tests/test_rss_mapping.py::test_the_size_falls_back_to_the_enclosure_length` |
| R14.24 | `api/tests/test_rss_mapping.py::test_an_enclosure_length_of_zero_is_no_size` |
| R14.24 | `api/tests/test_rss_mapping.py::test_a_value_that_is_not_a_size_moves_on_to_the_next_source` |
| R14.24 | `api/tests/test_rss_mapping.py::test_a_size_with_a_unit_is_read_in_bytes` |
| R14.24 | `api/tests/test_rss_mapping.py::test_an_item_without_a_size_has_none` |
| R14.24 | `api/tests/test_rss_mapping.py::test_a_size_from_an_attribute_source_is_read` |
| R14.24 | `api/tests/test_rss_mapping.py::test_the_size_can_have_no_source` |
| R14.24 | `api/tests/test_rss_refresh.py::test_a_refresh_stores_the_size_of_the_items` |
| R14.24 | `api/tests/test_rss_refresh.py::test_a_refresh_updates_the_size_of_a_known_item` |
| R14.24 | `api/tests/test_newznab_api.py::test_a_known_size_is_advertised_as_attribute_and_enclosure_length` |
| R14.24 | `api/tests/test_newznab_api.py::test_a_size_with_a_unit_is_advertised_in_bytes` |
| R14.24 | `api/tests/test_newznab_api.py::test_an_unreadable_size_is_not_advertised` |
| R14.24 | `api/tests/test_newznab_api.py::test_an_unknown_size_is_not_advertised` |
| R14.24 | `api/tests/test_db_migration_v6.py::test_existing_items_have_no_size` |
| R14.24 | `api/tests/test_db_migration_v6.py::test_every_feed_is_read_again_at_the_next_refresh` |
| R14.24 | `web/tests/components/feed-mapping.test.tsx::suggestions and test panel > shows a size in readable units, and a dash when the item has none (R14.24)` |
| R14.24 | `web/tests/components/feed-mapping.test.tsx::suggestions and test panel > offers size as an optional mapping field with its defaults (R14.24)` |
| R14.25 | `api/tests/test_poster.py::test_the_default_mapping_reads_the_poster_from_the_author_element` |
| R14.25 | `api/tests/test_poster.py::test_the_default_mapping_falls_back_to_the_dc_creator_element` |
| R14.25 | `api/tests/test_poster.py::test_the_author_wins_over_the_dc_creator` |
| R14.25 | `api/tests/test_poster.py::test_an_item_without_author_has_no_poster` |
| R14.25 | `api/tests/test_poster.py::test_the_poster_is_capped_like_the_other_text_fields` |
| R14.25 | `api/tests/test_poster.py::test_the_matched_source_of_the_poster_is_reported` |
| R14.25 | `api/tests/test_poster.py::test_the_poster_of_a_feed_item_is_stored_and_reaches_the_search` |
| R15.1 | `api/tests/test_newznab_api.py::test_a_missing_key_is_error_100_with_http_200` |
| R15.1 | `api/tests/test_newznab_api.py::test_a_wrong_key_is_error_100` |
| R15.1 | `api/tests/test_newznab_api.py::test_a_wrong_key_is_not_echoed` |
| R15.1 | `api/tests/test_newznab_api.py::test_the_previous_key_stops_working_after_a_new_one` |
| R15.1 | `api/tests/test_newznab_api.py::test_a_missing_function_is_error_200` |
| R15.1 | `api/tests/test_newznab_api.py::test_an_unknown_function_is_error_202` |
| R15.1 | `api/tests/test_newznab_api.py::test_a_malformed_parameter_is_error_201` |
| R15.1 | `api/tests/test_newznab_api.py::test_the_key_is_checked_before_the_function` |
| R15.1 | `api/tests/test_newznab_api.py::test_responses_are_never_cached` |
| R15.1 | `api/tests/test_newznab_api.py::test_responses_keep_the_security_headers` |
| R15.1 | `api/tests/test_newznab_api.py::test_the_api_needs_no_session_and_no_origin` |
| R15.1 | `api/tests/test_newznab_query.py::test_a_bad_parameter_is_refused` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_root_server_and_limits` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_search_supports_q` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_tv_search_supports_season_and_episode` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_movie_search_is_available` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_lists_the_standard_categories_with_their_subcategories` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_adds_the_custom_category_of_an_enabled_feed` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_ignores_the_custom_category_of_a_disabled_feed` |
| R15.2 | `api/tests/test_newznab_query.py::test_only_non_standard_categories_are_custom` |
| R15.2 | `api/tests/test_newznab_api.py::test_caps_lists_the_standard_parent_categories_in_order` |
| R15.3 | `api/tests/test_newznab_api.py::test_search_without_a_feed_is_an_empty_rss` |
| R15.3 | `api/tests/test_newznab_api.py::test_search_refreshes_the_feed_and_lists_its_releases` |
| R15.3 | `api/tests/test_newznab_api.py::test_search_lists_the_newest_first` |
| R15.3 | `api/tests/test_newznab_api.py::test_tvsearch_alias_name_works` |
| R15.3 | `api/tests/test_newznab_api.py::test_movie_alias_name_works` |
| R15.3 | `api/tests/test_newznab_api.py::test_no_category_searches_every_enabled_feed` |
| R15.3 | `api/tests/test_newznab_api.py::test_a_parent_category_expands_to_its_subcategories` |
| R15.3 | `api/tests/test_newznab_api.py::test_a_subcategory_request_reaches_the_feed_of_its_parent` |
| R15.3 | `api/tests/test_newznab_api.py::test_another_category_does_not_match` |
| R15.3 | `api/tests/test_newznab_api.py::test_a_search_only_refreshes_the_feeds_of_the_requested_categories` |
| R15.3 | `api/tests/test_newznab_api.py::test_a_disabled_feed_is_neither_refreshed_nor_listed` |
| R15.3 | `api/tests/test_newznab_api.py::test_a_fresh_cache_is_not_fetched_again` |
| R15.3 | `api/tests/test_newznab_query.py::test_an_empty_cat_means_every_category` |
| R15.3 | `api/tests/test_newznab_query.py::test_categories_are_a_comma_separated_list` |
| R15.3 | `api/tests/test_newznab_query.py::test_a_parent_expands_to_its_subcategories` |
| R15.3 | `api/tests/test_newznab_query.py::test_a_subcategory_expands_to_itself_and_its_parent` |
| R15.3 | `api/tests/test_newznab_query.py::test_a_custom_category_expands_to_itself` |
| R15.3 | `api/tests/test_newznab_query.py::test_the_expansion_of_several_categories_is_their_union` |
| R15.4 | `api/tests/test_newznab_api.py::test_response_element_carries_offset_and_total` |
| R15.4 | `api/tests/test_newznab_api.py::test_limit_and_offset_page_the_results` |
| R15.4 | `api/tests/test_newznab_api.py::test_limit_is_capped_to_the_advertised_maximum` |
| R15.4 | `api/tests/test_newznab_api.py::test_q_matches_every_word_in_any_order` |
| R15.4 | `api/tests/test_newznab_api.py::test_q_ignores_case_and_accents` |
| R15.4 | `api/tests/test_newznab_api.py::test_q_treats_dots_underscores_dashes_and_spaces_alike` |
| R15.4 | `api/tests/test_newznab_api.py::test_q_without_a_match_gives_no_item` |
| R15.4 | `api/tests/test_newznab_api.py::test_tvsearch_season_and_episode_filter_the_release_name` |
| R15.4 | `api/tests/test_newznab_api.py::test_tvsearch_season_alone_matches_every_episode_of_it` |
| R15.4 | `api/tests/test_newznab_api.py::test_tvsearch_a_season_without_release_gives_nothing` |
| R15.4 | `api/tests/test_newznab_api.py::test_tvsearch_episode_one_does_not_match_episode_ten` |
| R15.4 | `api/tests/test_newznab_api.py::test_a_non_numeric_season_is_ignored` |
| R15.4 | `api/tests/test_newznab_api.py::test_search_mode_movie_ignores_season_and_episode` |
| R15.4 | `api/tests/test_newznab_query.py::test_normalize` |
| R15.4 | `api/tests/test_newznab_query.py::test_the_default_limit_and_offset` |
| R15.4 | `api/tests/test_newznab_query.py::test_limit_is_capped_to_100` |
| R15.4 | `api/tests/test_newznab_query.py::test_a_season_and_an_episode_are_read_as_numbers` |
| R15.4 | `api/tests/test_newznab_query.py::test_a_non_numeric_season_or_episode_is_ignored` |
| R15.4 | `api/tests/test_newznab_query.py::test_the_words_of_q_must_all_be_present` |
| R15.4 | `api/tests/test_newznab_query.py::test_q_also_searches_the_forum_title` |
| R15.4 | `api/tests/test_newznab_query.py::test_an_episode_filter_matches_the_season_and_episode_of_the_release` |
| R15.4 | `api/tests/test_newznab_query.py::test_an_episode_filter_does_not_match_a_longer_number` |
| R15.4 | `api/tests/test_newznab_query.py::test_an_episode_filter_accepts_a_separator_between_season_and_episode` |
| R15.4 | `api/tests/test_newznab_query.py::test_an_episode_alone_matches_in_any_season` |
| R15.4 | `api/tests/test_newznab_query.py::test_the_episode_filter_is_ignored_outside_a_tv_search` |
| R15.5 | `api/tests/test_newznab_api.py::test_the_custom_category_is_the_item_category` |
| R15.5 | `api/tests/test_newznab_api.py::test_enclosure_is_an_absolute_trigger_link_with_the_request_key` |
| R15.5 | `api/tests/test_newznab_api.py::test_enclosure_type_and_length` |
| R15.5 | `api/tests/test_newznab_api.py::test_enclosure_uses_the_configured_public_url` |
| R15.5 | `api/tests/test_newznab_api.py::test_an_unknown_size_is_not_advertised` |
| R15.5 | `api/tests/test_newznab_api.py::test_groups_are_exposed_as_attributes` |
| R15.5 | `api/tests/test_newznab_api.py::test_guid_is_stable_and_not_a_permalink` |
| R15.5 | `api/tests/test_newznab_api.py::test_link_is_the_forum_link_of_the_item` |
| R15.5 | `api/tests/test_newznab_api.py::test_pub_date_is_rfc_822` |
| R15.5 | `api/tests/test_newznab_api.py::test_an_item_without_pub_date_falls_back_to_its_first_sighting` |
| R15.5 | `api/tests/test_newznab_api.py::test_the_namespace_is_declared_on_the_document` |
| R15.5 | `api/tests/test_newznab_api.py::test_the_reference_password_never_appears` |
| R15.5 | `api/tests/test_newznab_api.py::test_special_characters_are_escaped_and_the_document_stays_valid` |
| R15.5 | `api/tests/test_newznab_api.py::test_the_feed_url_is_not_exposed` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_wrong_key_is_a_401` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_missing_key_is_a_401` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_wrong_key_is_never_echoed` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_wrong_key_does_not_queue_the_item` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_an_unknown_item_is_a_404` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_malformed_item_id_is_a_404` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_the_trigger_needs_no_session_and_no_origin` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_trigger_queues_the_item` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_trigger_counts_one_attempt_and_stamps_the_time` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_repeated_trigger_does_not_queue_twice` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_two_concurrent_triggers_make_one_queued_job` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_two_items_are_queued_independently` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_trigger_leaves_an_item_in_progress_or_sent_alone` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_a_trigger_requeues_a_failed_or_cancelled_item` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_the_trigger_does_no_network_work` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_an_incomplete_item_is_a_404` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_an_incomplete_item_is_marked_item_incomplete` |
| R15.6 | `api/tests/test_newznab_trigger.py::test_an_incomplete_item_is_not_queued` |
| R15.6 | `api/tests/test_api_queue.py::test_a_trigger_brings_a_removed_failed_item_back` |
| R15.6 | `api/tests/test_api_queue.py::test_a_removed_sent_item_stays_out_of_the_queue_after_a_trigger` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_is_an_nzb_with_a_file` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_has_exactly_one_file` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_file_names_its_nature` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_carries_the_groups_and_one_segment` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_date_is_the_publication_time` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_head_titles_the_release` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_placeholder_leaks_neither_password_nor_key_nor_real_subject` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_content_type_is_nzb` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_download_is_an_attachment_named_after_the_release` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_trigger_response_is_never_cached_and_keeps_security_headers` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_the_trigger_answers_fast` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_a_hostile_release_name_gives_a_safe_download_name` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_safe_filename` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_safe_filename_is_bounded` |
| R15.7 | `api/tests/test_newznab_trigger.py::test_content_disposition_ascii_fallback_and_utf8_name` |
| R16.1 | `api/tests/test_queue_manual.py::test_entries_are_processed_in_arrival_order` |
| R16.1 | `api/tests/test_queue_manual.py::test_a_priority_entry_goes_before_the_older_waiting_entries` |
| R16.1 | `api/tests/test_queue_manual.py::test_a_priority_entry_never_interrupts_the_one_in_progress` |
| R16.1 | `api/tests/test_queue_manual.py::test_a_priority_entry_goes_before_an_older_rss_item` |
| R16.1 | `api/tests/test_queue_manual.py::test_two_priority_entries_keep_their_arrival_order` |
| R16.1 | `api/tests/test_queue_manual.py::test_the_next_entry_is_the_priority_one_even_if_it_is_newer` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_file_name_is_the_search_subject` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_release_name_is_the_search_title` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_groups_are_the_search_groups` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_item_password_is_the_reference_password` |
| R16.2 | `api/tests/test_queue_worker.py::test_an_item_without_password_runs_without_a_password` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_publication_time_is_the_search_timestamp` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_feed_target_gives_the_settings_category` |
| R16.2 | `api/tests/test_queue_worker.py::test_a_movie_feed_uses_the_radarr_category` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_feed_client_category_overrides_the_settings_one` |
| R16.2 | `api/tests/test_queue_worker.py::test_a_feed_without_target_searches_without_category` |
| R16.2 | `api/tests/test_queue_worker.py::test_no_secret_reaches_the_logs` |
| R16.2 | `api/tests/test_queue_worker.py::test_the_oldest_queued_item_goes_first` |
| R16.2 | `api/tests/test_queue_worker.py::test_nothing_happens_when_the_queue_is_empty` |
| R16.2 | `api/tests/test_queue_store.py::test_claiming_moves_the_item_to_searching` |
| R16.2 | `api/tests/test_queue_store.py::test_an_item_is_claimed_once` |
| R16.3 | `api/tests/test_queue_worker.py::test_the_found_nzb_is_sent_to_client_and_recorded` |
| R16.3 | `api/tests/test_queue_worker.py::test_nzbget_receives_the_nzb_title_category_and_password` |
| R16.3 | `api/tests/test_queue_worker.py::test_the_sent_item_has_its_run_and_times` |
| R16.3 | `api/tests/test_queue_worker.py::test_the_item_is_not_sent_before_nzbget_confirmed` |
| R16.3 | `api/tests/test_queue_worker.py::test_a_failed_item_does_not_block_the_next_one` |
| R16.3 | `api/tests/test_queue_worker.py::test_two_items_are_processed_one_after_the_other` |
| R16.3 | `api/tests/test_queue_store.py::test_sent_is_only_recorded_from_sending` |
| R16.4 | `api/tests/test_queue_worker.py::test_no_nzb_found_is_nzb_not_found` |
| R16.4 | `api/tests/test_queue_worker.py::test_nzbget_refusal_is_client_failed` |
| R16.4 | `api/tests/test_queue_worker.py::test_an_unreachable_nzbget_is_client_failed` |
| R16.4 | `api/tests/test_queue_worker.py::test_an_unconfigured_nzbget_is_client_not_configured` |
| R16.4 | `api/tests/test_queue_worker.py::test_an_unexpected_failure_is_internal_error_without_its_text` |
| R16.4 | `api/tests/test_queue_worker.py::test_an_item_without_publication_date_is_no_post_date` |
| R16.4 | `api/tests/test_queue_worker.py::test_a_future_publication_date_is_post_date_in_future` |
| R16.4 | `api/tests/test_queue_worker.py::test_a_missing_usenet_provider_is_usenet_not_configured` |
| R16.4 | `api/tests/test_queue_worker.py::test_a_run_over_the_time_limit_is_search_timeout` |
| R16.4 | `api/tests/test_queue_worker.py::test_error_code_of_a_timeout` |
| R16.4 | `api/tests/test_queue_worker.py::test_error_code_of_a_cancelled_run_is_interrupted` |
| R16.4 | `api/tests/test_queue_worker.py::test_error_code_of_a_run_that_found_nothing` |
| R16.4 | `api/tests/test_queue_worker.py::test_every_error_code_the_worker_uses_has_a_fixed_message` |
| R16.4 | `api/tests/test_queue_store.py::test_an_unknown_error_code_gets_the_internal_error_message` |
| R16.4 | `api/tests/test_newznab_trigger.py::test_an_incomplete_item_is_marked_item_incomplete` |
| R16.4 | `api/tests/usenet/test_engine.py::test_a_post_outside_the_window_is_not_found` |
| R16.4 | `api/tests/usenet/test_engine.py::test_a_chunk_that_keeps_failing_fails_the_search` |
| R16.4 | `api/tests/usenet/test_wiring.py::test_an_entry_whose_post_is_not_there_fails_with_nzb_not_found` |
| R16.4 | `api/tests/usenet/test_wiring.py::test_an_entry_with_refused_credentials_fails_with_search_failed` |
| R16.4 | `api/tests/usenet/test_engine.py::test_a_run_over_the_time_limit_ends_timeout` |
| R16.4 | `api/tests/test_queue_worker.py::test_a_failed_search_is_search_failed` |
| R16.4 | `api/tests/test_queue_worker.py::test_error_code_of_a_failed_search` |
| R16.4 | `api/tests/test_queue_worker.py::test_error_code_of_an_internal_error_of_the_search` |
| R16.5 | `api/tests/test_queue_worker.py::test_an_interrupted_item_is_requeued_and_completed_after_a_restart` |
| R16.5 | `api/tests/test_queue_worker.py::test_recovery_clears_the_previous_run_and_error` |
| R16.5 | `api/tests/test_queue_worker.py::test_recovery_leaves_finished_and_queued_items_alone` |
| R16.5 | `api/tests/test_queue_manual.py::test_a_manual_entry_interrupted_by_a_restart_is_requeued_and_sent` |
| R16.6 | `api/tests/test_api_queue.py::test_every_queue_route_needs_a_session` |
| R16.6 | `api/tests/test_api_queue.py::test_unsafe_queue_routes_need_the_csrf_token` |
| R16.6 | `api/tests/test_api_queue.py::test_the_newznab_key_does_not_open_the_queue_api` |
| R16.6 | `api/tests/test_api_queue.py::test_an_empty_queue` |
| R16.6 | `api/tests/test_api_queue.py::test_indexed_items_are_not_in_the_queue` |
| R16.6 | `api/tests/test_api_queue.py::test_a_queue_item_has_exactly_the_contract_shape` |
| R16.6 | `api/tests/test_api_queue.py::test_a_queue_item_values` |
| R16.6 | `api/tests/test_api_queue.py::test_the_category_is_the_feed_target_and_the_settings_category` |
| R16.6 | `api/tests/test_api_queue.py::test_a_tv_feed_shows_the_sonarr_category` |
| R16.6 | `api/tests/test_api_queue.py::test_the_feed_client_category_is_shown` |
| R16.6 | `api/tests/test_api_queue.py::test_the_queue_lists_the_most_recently_triggered_first` |
| R16.6 | `api/tests/test_api_queue.py::test_the_queue_shows_at_most_200_items` |
| R16.6 | `api/tests/test_api_queue.py::test_the_queue_never_shows_a_password` |
| R16.6 | `api/tests/test_api_queue.py::test_retry_requeues_a_failed_or_cancelled_item` |
| R16.6 | `api/tests/test_api_queue.py::test_retry_refuses_the_other_statuses` |
| R16.6 | `api/tests/test_api_queue.py::test_retry_of_an_unknown_item_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_retry_of_an_item_outside_the_queue_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_a_retried_item_is_processed_by_the_worker` |
| R16.6 | `api/tests/test_api_queue.py::test_cancel_of_a_queued_item` |
| R16.6 | `api/tests/test_api_queue.py::test_a_cancelled_queued_item_is_never_searched` |
| R16.6 | `api/tests/test_api_queue.py::test_cancel_of_a_searching_item_stops_its_run_then_cancels` |
| R16.6 | `api/tests/test_api_queue.py::test_the_worker_moves_on_after_a_cancelled_search` |
| R16.6 | `api/tests/test_api_queue.py::test_cancel_of_a_sending_item` |
| R16.6 | `api/tests/test_api_queue.py::test_cancel_of_a_finished_item_is_a_409` |
| R16.6 | `api/tests/test_api_queue.py::test_cancel_of_an_unknown_item_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_remove_hides_a_finished_item_from_the_queue` |
| R16.6 | `api/tests/test_api_queue.py::test_remove_refuses_an_item_in_progress` |
| R16.6 | `api/tests/test_api_queue.py::test_remove_of_an_unknown_item_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_removing_twice_is_a_404_the_second_time` |
| R16.6 | `api/tests/test_api_queue.py::test_the_download_progress_of_a_sent_item` |
| R16.6 | `api/tests/test_api_queue.py::test_the_progress_reads_the_download_id_of_the_item` |
| R16.6 | `api/tests/test_api_queue.py::test_the_download_of_an_unsent_item_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_the_download_of_an_unknown_item_is_a_404` |
| R16.6 | `api/tests/test_api_queue.py::test_an_unreachable_nzbget_is_a_502` |
| R16.7 | `api/tests/test_queue_store.py::test_an_item_cancelled_while_searching_cannot_move_to_sending` |
| R16.7 | `api/tests/test_queue_store.py::test_a_cancelled_item_cannot_be_overwritten_by_an_error` |
| R16.7 | `api/tests/test_newznab_trigger.py::test_two_concurrent_triggers_make_one_queued_job` |
| R16.7 | `api/tests/test_queue_store.py::test_an_item_cancelled_while_sending_cannot_be_recorded_as_sent` |
| R16.7 | `api/tests/test_queue_store.py::test_a_stopped_download_is_only_recorded_for_its_own_nzbid` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows a manual entry as Manual` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows an RSS entry with the name of its feed` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows the priority badge only on a priority entry` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::expanding an entry > keeps every entry collapsed without ?item` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::expanding an entry > expands the entry named by ?item and only that one` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::expanding an entry > scrolls to the entry named by ?item` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::expanding an entry > ignores an invalid ?item` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::expanding an entry > toggles the details with the button` |
| R16.8 | `api/tests/test_api_queue_launch.py::test_launching_answers_201_with_the_queue_item_shape` |
| R16.8 | `api/tests/test_api_queue_launch.py::test_the_entry_is_listed_in_the_queue` |
| R16.8 | `api/tests/test_queue_logs.py::test_the_queue_counts_the_log_lines` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows an NZB file entry as NZB file` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows an RSS badge before the feed name of an RSS entry` |
| R16.8 | `web/tests/components/queue-entry.test.tsx::source and priority badges > shows no RSS badge on a manual or NZB file entry` |
| R16.8 | `web/tests/components/queue-tracking.test.tsx::times cell > shows the sending time, after the search, as the second time` |
| R16.8 | `web/tests/components/queue-tracking.test.tsx::times cell > shows no second time while the search runs` |
| R16.8 | `api/tests/test_queue_store.py::test_moving_to_sending_records_the_sending_time` |
| R16.8 | `api/tests/test_queue_store.py::test_a_searching_item_has_no_sending_time` |
| R16.8 | `api/tests/test_queue_store.py::test_a_retry_clears_the_sending_time` |
| R16.8 | `api/tests/test_queue_store.py::test_recovering_an_interrupted_send_clears_the_sending_time` |
| R16.8 | `api/tests/test_db_migration_v5.py::test_existing_entries_have_no_sending_time` |
| R16.9 | `api/tests/test_queue_redownload.py::test_a_duplicate_deletion_is_queued_again` |
| R16.9 | `api/tests/test_queue_redownload.py::test_the_requeued_entry_forgets_its_previous_download` |
| R16.9 | `api/tests/test_queue_redownload.py::test_the_requeued_entry_is_marked_forced` |
| R16.9 | `api/tests/test_queue_redownload.py::test_another_outcome_of_a_sent_entry_is_a_409` |
| R16.9 | `api/tests/test_queue_redownload.py::test_an_entry_that_was_not_sent_is_a_409` |
| R16.9 | `api/tests/test_queue_redownload.py::test_an_unknown_entry_is_a_404` |
| R16.9 | `api/tests/test_queue_redownload.py::test_a_removed_entry_is_a_404` |
| R16.9 | `api/tests/test_queue_redownload.py::test_the_route_needs_the_csrf_token` |
| R16.9 | `api/tests/test_queue_redownload.py::test_the_route_needs_a_session` |
| R16.10 | `api/tests/test_queue_redownload.py::test_a_first_send_keeps_the_duplicate_check` |
| R16.10 | `api/tests/test_queue_redownload.py::test_a_forced_entry_is_searched_again_and_sent_without_duplicate_check` |
| R16.10 | `api/tests/test_queue_redownload.py::test_the_force_ends_once_the_entry_is_sent` |
| R16.10 | `api/tests/test_queue_redownload.py::test_a_forced_entry_that_fails_stays_forced_for_its_retry` |
| R16.10 | `api/tests/test_queue_redownload.py::test_a_forced_nzb_file_entry_sends_its_own_nzb_again` |
| R16.10 | `api/tests/test_nzbget_push.py::test_the_duplicate_mode_is_all_by_default` |
| R16.10 | `api/tests/test_nzbget_push.py::test_a_forced_redownload_disables_the_duplicate_check` |
| R16.11 | `web/tests/lib/queue-status.test.ts::forced download of a duplicate deleted by NZBGet > is offered for the NZBGet status %s` |
| R16.11 | `web/tests/lib/queue-status.test.ts::forced download of a duplicate deleted by NZBGet > is not offered for the NZBGet status %s` |
| R16.11 | `web/tests/lib/queue-status.test.ts::forced download of a duplicate deleted by NZBGet > is not offered before NZBGet reported a final status` |
| R16.11 | `web/tests/lib/queue-status.test.ts::forced download of a duplicate deleted by NZBGet > is not offered for an entry %s` |
| R16.11 | `web/tests/components/queue-page.test.tsx::queue actions > offers to force the download of a sent item deleted by NZBGet as %s` |
| R16.11 | `web/tests/components/queue-page.test.tsx::queue actions > does not offer to force a download deleted for another reason` |
| R16.11 | `web/tests/components/queue-page.test.tsx::queue actions > forces the download then reloads the queue` |
| R16.11 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > offers to force a download deleted as a copy in French` |
| R16.12 | `web/tests/components/queue-page.test.tsx::queue actions > asks for a confirmation before removing and removes only after it` |
| R16.12 | `web/tests/components/queue-page.test.tsx::queue actions > does not remove when the confirmation is declined` |
| R16.12 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > asks for the removal confirmation in French` |
| R16.13 | `api/tests/test_api_queue_stop.py::test_an_entry_being_sent_can_be_cancelled` |
| R16.13 | `api/tests/test_api_queue_stop.py::test_an_nzb_accepted_after_the_cancel_is_deleted_in_nzbget` |
| R16.13 | `api/tests/test_api_queue_stop.py::test_an_entry_cancelled_while_sending_is_never_recorded_as_sent` |
| R16.13 | `api/tests/test_api_queue_stop.py::test_a_delete_nzbget_refuses_after_a_cancelled_send_is_logged_as_an_error` |
| R16.13 | `api/tests/test_api_queue_stop.py::test_a_send_nzbget_rejects_after_the_cancel_stays_cancelled` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_stopping_a_download_in_the_queue_deletes_it_in_nzbget` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_stopped_download_makes_the_entry_cancelled` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_stopping_a_download_in_post_processing_cancels_the_post_job` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_the_command_follows_the_live_phase_not_the_stored_one` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_stopped_download_is_written_in_the_entry_log` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_download_already_over_cannot_be_stopped` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_download_nzbget_forgot_cannot_be_stopped` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_settled_download_is_refused_without_asking_nzbget` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_command_nzbget_refuses_leaves_the_entry_sent` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_an_unreachable_nzbget_is_a_502_and_changes_nothing` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_download_cannot_be_stopped_without_nzbget_settings` |
| R16.14 | `api/tests/test_api_queue_stop.py::test_a_stopped_download_can_be_retried` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_download_in_the_queue_is_stopped_with_group_delete` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_download_in_post_processing_is_stopped_with_post_delete` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_the_body_is_the_editqueue_call_with_an_empty_param_and_the_nzbid` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_true_reply_is_ok` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_false_reply_is_refused` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_reply_that_is_not_a_boolean_is_an_invalid_response` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_body_that_is_not_json_is_an_invalid_response` |
| R16.14 | `api/tests/test_nzbget_edit.py::test_a_transport_failure_keeps_its_diagnostic` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is offered while NZBGet is at the phase %s` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is offered before the first NZBGet answer` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is not offered once the download is over (%s)` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is not offered once NZBGet forgot the download` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is not offered without an NZBGet id` |
| R16.15 | `web/tests/lib/queue-status.test.ts::stop of a download in NZBGet (ADR 0020) > is not offered for an entry %s` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > offers Stop for a download NZBGet has not finished` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > does not offer Stop for a download that is over (%s)` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > asks for a confirmation before stopping and stops only after it` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > does not stop when the confirmation is declined` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > says what happens to the NZB when an entry is cancelled while it is sent` |
| R16.15 | `web/tests/components/queue-page.test.tsx::stop of a download (ADR 0020) > shows why the download client could not stop the download` |
| R16.15 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > asks to stop a download in French` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > follows a searching entry` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > follows a sent entry still downloading in NZBGet` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > is done once NZBGet completed the download` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > stops at the download step when NZBGet failed` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > stops an error at the step where it happened` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > stops a cancelled entry at its step` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > writes the state of each step for screen readers` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::stepper > does not ask NZBGet for an entry that was not sent` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::existing progress panel > shows the NZBGet progress once the entry is sent` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::existing progress panel > shows no NZBGet progress while the entry is still being searched` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > lists the five steps in order` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > shows a sent entry as downloading while NZBGet is not finished` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > shows a sent entry as downloading before the first NZBGet answer` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > stops an error at the search step when the search failed` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > stops an error of an entry that never started at the queued step` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > stops a cancelled entry where it was` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::entry steps > ignores the NZBGet phase of an entry that was not sent` |
| R17.1 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > opens the log of the step in progress` |
| R17.1 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > opens the NZBGet progress of a finished download` |
| R17.1 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > shows the log instead when another reached step is clicked` |
| R17.1 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > closes the details of a step clicked again and says how to open them` |
| R17.1 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > offers no button for a step not reached yet` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an NZB file entry (ADR 0018) > has no searching step` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an NZB file entry (ADR 0018) > shows its short searching status on the sending step` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an NZB file entry (ADR 0018) > stops on the sending step when NZBGet refused it` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an NZB file entry (ADR 0018) > stops on the sending step for any other failure once started` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an NZB file entry (ADR 0018) > is done once NZBGet finished` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an entry cancelled after its search (ADR 0020) > stops at sending when it was cancelled while it was sent` |
| R17.1 | `web/tests/lib/queue-steps.test.ts::steps of an entry cancelled after its search (ADR 0020) > stops at downloading when its download was stopped in NZBGet` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::details of a stopped download (ADR 0020) > still shows the NZBGet progress where the download stopped` |
| R17.1 | `web/tests/components/queue-entry.test.tsx::details of a stopped download (ADR 0020) > does not ask NZBGet for an entry cancelled before NZBGet received it` |
| R17.2 | `api/tests/test_queue_logs.py::test_the_log_answer_has_exactly_the_contract_keys` |
| R17.2 | `api/tests/test_queue_logs.py::test_a_log_line_has_exactly_the_contract_keys` |
| R17.2 | `api/tests/test_queue_logs.py::test_the_sequence_starts_at_one_and_is_contiguous` |
| R17.2 | `api/tests/test_queue_logs.py::test_the_log_holds_the_search_output` |
| R17.2 | `api/tests/test_queue_logs.py::test_the_log_ends_with_the_send_to_nzbget` |
| R17.2 | `api/tests/test_queue_logs.py::test_lines_appear_while_the_entry_is_searching` |
| R17.2 | `api/tests/test_queue_logs.py::test_a_failed_entry_log_ends_with_its_fixed_error_message` |
| R17.2 | `api/tests/test_queue_logs.py::test_cancelling_a_searching_entry_closes_its_log` |
| R17.2 | `api/tests/test_queue_logs.py::test_an_rss_entry_has_a_log_too` |
| R17.2 | `api/tests/test_queue_logs.py::test_an_entry_that_fails_before_the_search_has_the_reason_in_its_log` |
| R17.2 | `api/tests/test_queue_logs.py::test_a_queued_entry_has_an_empty_log` |
| R17.2 | `api/tests/test_queue_logs.py::test_the_sequence_continues_across_attempts` |
| R17.2 | `api/tests/test_db_schema.py::test_logs_are_deleted_with_their_entry` |
| R17.2 | `api/tests/test_db_schema.py::test_a_log_line_needs_an_existing_entry` |
| R17.2 | `api/tests/test_db_schema.py::test_a_log_sequence_number_is_unique_per_entry` |
| R17.2 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R17.3 | `api/tests/test_queue_logs.py::test_an_attempt_keeps_at_most_the_cap_plus_the_truncation_line` |
| R17.3 | `api/tests/test_queue_logs.py::test_the_truncation_line_comes_last_and_once` |
| R17.3 | `api/tests/test_queue_logs.py::test_the_lines_before_the_cap_are_kept_in_order` |
| R17.3 | `api/tests/test_queue_logs.py::test_a_short_log_is_not_truncated` |
| R17.3 | `api/tests/test_queue_logs.py::test_each_attempt_has_its_own_cap` |
| R17.4 | `api/tests/test_queue_logs.py::test_the_first_attempt_has_no_separator` |
| R17.4 | `api/tests/test_queue_logs.py::test_a_retry_writes_one_attempt_separator` |
| R17.4 | `api/tests/test_queue_logs.py::test_the_separator_has_the_format_the_interface_recognises` |
| R17.4 | `api/tests/test_queue_logs.py::test_a_retry_keeps_the_lines_of_the_previous_attempt` |
| R17.4 | `api/tests/test_queue_logs.py::test_the_sequence_continues_across_attempts` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_answer_has_exactly_the_contract_keys` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_attempt_is_the_entry_attempt_number` |
| R17.5 | `api/tests/test_queue_logs.py::test_polling_the_log_of_a_searching_entry_never_touches_the_search` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_reports_the_current_attempt` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_is_not_done_while_the_entry_is_in_progress` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_is_done_with_its_last_line_once_the_entry_is_finished` |
| R17.5 | `api/tests/test_queue_logs.py::test_after_returns_only_the_later_lines` |
| R17.5 | `api/tests/test_queue_logs.py::test_after_the_last_line_returns_nothing` |
| R17.5 | `api/tests/test_queue_logs.py::test_a_negative_after_is_refused` |
| R17.5 | `api/tests/test_queue_logs.py::test_a_non_numeric_after_is_refused` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_of_an_unknown_entry_is_a_404` |
| R17.5 | `api/tests/test_queue_logs.py::test_the_log_of_a_removed_entry_is_a_404` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > reads the whole log first, then from the last line` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > does not repeat a line the server sends again` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > polls every 2 s while the entry is active` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > stops polling once the server says the entry is done` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > does not read the log of a collapsed entry` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > stops polling when the entry is collapsed` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > pauses while the document is hidden and reads again when it is shown` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > slows down after repeated failures and reports them` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > reads the log once more when the entry stops being active` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > is a log region that does not announce every line` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > says when there is no line yet` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > styles warning and error lines and names their level for screen readers` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > shows an attempt line as a separator` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > renders a line as text, never as HTML` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > auto-scroll > follows the end of the log while the user stays at the bottom` |
| R17.6 | `web/tests/components/queue-entry.test.tsx::log > auto-scroll > stays where the user scrolled up` |
| R17.6 | `web/tests/components/queue-step-bar.test.tsx::step bar of the details > keeps the screen-reader prefixes of the log inside its scroll box` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > shows the source and priority badges in French` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > shows the stepper and the log of an expanded entry in French` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the queue entries > translates the toggle of the details` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the launch and of the Queue settings > renders the Jump the queue switch in French` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the launch and of the Queue settings > renders the Settings link of a 409 in French` |
| R17.7 | `web/tests/i18n/french-queue.test.tsx::French rendering of the launch and of the Queue settings > renders the Queue tab in French` |
| R18.1 | `web/tests/components/queue-settings-tab.test.tsx::Queue settings tab > is one of the settings tabs` |
| R18.1 | `web/tests/components/queue-settings-tab.test.tsx::Queue settings tab > shows the saved history duration` |
| R18.1 | `web/tests/components/queue-settings-tab.test.tsx::Queue settings tab > keeps Save disabled until the value changes` |
| R18.1 | `web/tests/components/queue-settings-tab.test.tsx::Queue settings tab > saves only the queue section` |
| R18.1 | `web/tests/components/queue-settings-tab.test.tsx::Queue settings tab > shows the server refusal` |
| R18.1 | `web/tests/lib/queue-settings-form.test.ts::queue settings form > reads the saved value as text` |
| R18.1 | `web/tests/lib/queue-settings-form.test.ts::queue settings form > parses a number of days or returns null` |
| R18.1 | `web/tests/lib/queue-settings-form.test.ts::queue settings form > sends only a changed value` |
| R18.1 | `api/tests/test_queue_settings.py::test_the_history_lasts_30_days_by_default` |
| R18.1 | `api/tests/test_queue_settings.py::test_a_settings_document_without_queue_loads_with_the_default` |
| R18.1 | `api/tests/test_queue_settings.py::test_history_days_within_1_to_365_are_accepted` |
| R18.1 | `api/tests/test_queue_settings.py::test_history_days_outside_1_to_365_are_refused` |
| R18.1 | `api/tests/test_queue_settings.py::test_history_days_must_be_a_whole_number` |
| R18.1 | `api/tests/test_queue_settings.py::test_an_unknown_queue_field_is_refused` |
| R18.1 | `api/tests/test_queue_settings.py::test_the_value_survives_a_new_store` |
| R18.1 | `api/tests/test_queue_settings.py::test_a_database_saved_before_the_section_existed_reads_the_default` |
| R18.1 | `api/tests/test_queue_settings.py::test_the_value_is_stored_in_clear_as_a_non_secret` |
| R18.1 | `api/tests/test_queue_settings.py::test_another_section_update_keeps_the_history_days` |
| R18.1 | `api/tests/test_queue_settings.py::test_the_public_view_shows_the_default` |
| R18.1 | `api/tests/test_queue_settings.py::test_the_value_is_updated_through_put` |
| R18.1 | `api/tests/test_queue_settings.py::test_an_invalid_value_is_a_422_that_changes_nothing` |
| R18.1 | `api/tests/test_queue_settings.py::test_an_invalid_value_is_not_echoed` |
| R18.2 | `api/tests/test_queue_worker.py::test_finished_items_older_than_30_days_are_purged` |
| R18.2 | `api/tests/test_queue_worker.py::test_a_hidden_old_item_is_purged_too` |
| R18.2 | `api/tests/test_queue_worker.py::test_recent_finished_items_are_kept` |
| R18.2 | `api/tests/test_queue_worker.py::test_an_old_queued_item_is_never_purged` |
| R18.2 | `api/tests/test_queue_worker.py::test_retention_runs_at_most_once_a_day` |
| R18.2 | `api/tests/test_api_queue.py::test_a_removed_item_is_kept_in_the_database_until_the_purge` |
| R18.2 | `api/tests/test_queue_history.py::test_a_finished_entry_older_than_the_history_is_purged` |
| R18.2 | `api/tests/test_queue_history.py::test_a_finished_entry_within_the_history_is_kept` |
| R18.2 | `api/tests/test_queue_history.py::test_the_history_setting_sets_the_limit` |
| R18.2 | `api/tests/test_queue_history.py::test_a_longer_history_keeps_what_30_days_would_purge` |
| R18.2 | `api/tests/test_queue_history.py::test_every_finished_status_is_purged` |
| R18.2 | `api/tests/test_queue_history.py::test_a_hidden_old_entry_is_purged_too` |
| R18.2 | `api/tests/test_queue_history.py::test_the_logs_are_purged_with_their_entry` |
| R18.2 | `api/tests/test_queue_history.py::test_the_logs_of_a_kept_entry_are_kept` |
| R18.2 | `api/tests/test_queue_history.py::test_an_active_entry_is_never_purged` |
| R18.4 | `api/tests/test_queue_history.py::test_an_old_rss_item_follows_its_feed_not_the_history_setting` |
| R18.2 | `api/tests/test_queue_history.py::test_a_stale_indexed_item_keeps_the_30_days_whatever_the_history` |
| R18.2 | `api/tests/test_queue_history.py::test_a_recent_indexed_item_is_kept_with_a_short_history` |
| R18.2 | `api/tests/test_queue_history.py::test_the_purge_runs_at_most_once_a_day` |
| R18.2 | `api/tests/test_queue_history.py::test_a_finished_entry_older_than_the_history_is_purged` |
| R18.3 | `api/tests/test_queue_manual.py::test_the_password_is_stored_encrypted` |
| R18.3 | `api/tests/test_api_nzb.py::test_the_nzb_and_the_password_are_stored_encrypted` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_new_feed_keeps_its_entries_30_days` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_retention_from_0_to_365_days_is_accepted` |
| R18.4 | `api/tests/test_feed_retention.py::test_another_retention_is_refused` |
| R18.4 | `api/tests/test_feed_retention.py::test_an_update_changes_the_retention_and_keeps_it_when_omitted` |
| R18.4 | `api/tests/test_feed_retention.py::test_an_indexed_item_unseen_longer_than_its_feed_keeps_is_purged` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_feed_at_0_never_purges_its_indexed_items` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_finished_entry_older_than_its_feed_keeps_is_purged` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_finished_entry_within_its_feed_retention_is_kept` |
| R18.4 | `api/tests/test_feed_retention.py::test_the_feed_retention_wins_over_a_longer_history_setting` |
| R18.4 | `api/tests/test_feed_retention.py::test_a_feed_at_0_keeps_its_finished_entries_for_ever` |
| R18.4 | `api/tests/test_feed_retention.py::test_an_active_entry_is_never_purged_by_its_feed` |
| R18.4 | `api/tests/test_feed_retention.py::test_each_feed_applies_its_own_retention` |
| R18.4 | `api/tests/test_feed_retention.py::test_the_logs_go_with_an_entry_its_feed_purged` |
| R18.4 | `api/tests/test_db_migration_v8.py::test_an_existing_feed_keeps_its_entries_30_days` |
| R18.4 | `api/tests/test_db_migration_v8.py::test_a_retention_out_of_bounds_is_refused_by_the_database` |
| R18.4 | `web/tests/lib/feed-form.test.ts::feed retention (R18.4) > keeps the entries of a new feed 30 days` |
| R18.4 | `web/tests/lib/feed-form.test.ts::feed retention (R18.4) > shows the saved retention of a feed` |
| R18.4 | `web/tests/lib/feed-form.test.ts::feed retention (R18.4) > accepts %j days` |
| R18.4 | `web/tests/lib/feed-form.test.ts::feed retention (R18.4) > refuses %j` |
| R18.4 | `web/tests/lib/feed-form.test.ts::feed retention (R18.4) > sends 0 to keep the entries for ever` |
| R18.4 | `web/tests/components/feeds-page.test.tsx::feed retention field (R18.4) > offers 30 days by default and sends a typed retention` |
| R18.4 | `web/tests/components/feeds-page.test.tsx::feed retention field (R18.4) > refuses a retention over 365 days without calling the server` |
| R19.1 | `api/tests/test_api_queue_download.py::test_the_progress_has_exactly_the_contract_shape` |
| R19.1 | `api/tests/test_api_queue_download.py::test_the_progress_needs_a_session` |
| R19.1 | `api/tests/test_api_queue_download.py::test_an_unknown_entry_is_a_404` |
| R19.1 | `api/tests/test_api_queue_download.py::test_an_entry_not_sent_yet_is_a_404_download_not_found` |
| R19.1 | `api/tests/test_api_queue_download.py::test_the_progress_values_of_a_downloading_nzb` |
| R19.1 | `api/tests/test_api_queue_download.py::test_a_finished_download_comes_from_the_history` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_a_queued_nzb_costs_one_call_to_listgroups_with_zero_log_entries` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_a_downloading_nzb_also_reads_the_status` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_a_post_processing_nzb_does_not_read_the_status` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_a_finished_nzb_reads_the_history_without_hidden_entries` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_log_is_read_only_when_the_entry_has_messages` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_log_is_read_with_the_nzbid_and_the_last_50_entries` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_log_of_a_history_entry_is_read_too` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_queue_is_searched_before_the_history` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_nzb_is_found_among_other_entries` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_an_nzb_in_neither_list_is_unknown` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_an_unknown_nzb_has_no_values` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_saved_nzbget_settings_are_handed_to_the_transport` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_the_lists_are_read_with_a_larger_response_cap` |
| R19.2 | `api/tests/test_nzbget_progress.py::test_a_malformed_entry_is_ignored` |
| R19.2 | `api/tests/test_api_queue_download.py::test_the_rpc_calls_use_the_nzbid_of_the_send_and_the_saved_settings` |
| R19.2 | `api/tests/test_api_queue_download.py::test_the_real_transport_reads_the_progress_from_a_fake_server` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_a_queue_status_maps_to_its_phase` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_a_history_status_maps_to_its_phase` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_a_queued_nzb_reports_its_phase_and_raw_status` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_a_history_entry_reports_its_final_status_verbatim` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_post_processing_reports_stage_progress_and_info` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_the_post_stage_is_empty_outside_post_processing` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_the_final_status_is_empty_while_in_the_queue` |
| R19.3 | `api/tests/test_nzbget_progress.py::test_post_info_is_cleaned_and_capped` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_a_64_bit_value_is_low_plus_high_times_2_to_the_32` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_a_64_bit_value_without_high_part_is_the_low_part` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_a_missing_64_bit_value_is_none` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_sizes_above_4_gib_combine_both_halves` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_percent_is_downloaded_share_with_one_decimal` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_percent_is_zero_when_nothing_is_downloaded_yet` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_percent_is_unknown_when_the_total_is_zero` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_percent_is_one_hundred_in_post_processing` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_percent_is_one_hundred_for_a_final_status` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_eta_is_remaining_over_rate_while_downloading` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_eta_rounds_down_to_whole_seconds` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_there_is_no_eta_when_the_rate_is_zero` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_the_rate_combines_low_and_high_parts` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_the_rate_falls_back_to_the_deprecated_field` |
| R19.4 | `api/tests/test_nzbget_progress.py::test_the_health_comes_from_the_entry` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_only_warnings_and_errors_are_kept` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_messages_are_ordered_oldest_first_newest_last` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_a_message_time_is_an_utc_datetime` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_a_long_message_is_cut_to_500_characters` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_control_characters_are_stripped_from_messages` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_the_nzbget_password_is_masked_in_messages` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_the_nzbget_password_is_masked_in_post_info` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_malformed_log_entries_are_ignored` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_a_failing_log_call_keeps_the_rest_of_the_answer` |
| R19.5 | `api/tests/test_nzbget_progress.py::test_a_failing_status_call_keeps_the_rest_of_the_answer` |
| R19.5 | `api/tests/test_api_queue_download.py::test_messages_are_returned_in_the_contract_shape` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_an_unreachable_nzbget_is_a_diagnostic` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_an_authentication_failure_is_a_diagnostic` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_a_reply_that_is_not_json_is_an_invalid_response` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_a_reply_without_result_is_an_invalid_response` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_a_result_that_is_not_a_list_is_an_invalid_response` |
| R19.6 | `api/tests/test_nzbget_progress.py::test_the_error_carries_only_the_diagnostic_code` |
| R19.6 | `api/tests/test_api_queue_download.py::test_an_unreachable_nzbget_is_a_502_with_the_diagnostic` |
| R19.6 | `api/tests/test_api_queue_download.py::test_no_credential_reaches_the_response_or_the_logs` |
| R19.7 | `api/tests/test_api_queue_download.py::test_two_reads_within_a_second_call_nzbget_once` |
| R19.7 | `api/tests/test_api_queue_download.py::test_a_read_after_the_cache_delay_asks_nzbget_again` |
| R19.7 | `api/tests/test_api_queue_download.py::test_the_cache_is_per_entry` |
| R19.7 | `api/tests/test_api_queue_download.py::test_a_failed_read_is_not_cached` |
| R20.1 | `api/tests/test_download_tracking.py::test_a_hanging_monitor_never_delays_a_queued_search` |
| R20.2 | `api/tests/test_download_tracking.py::test_an_entry_sent_just_under_7_days_ago_is_still_followed` |
| R20.2 | `api/tests/test_download_tracking.py::test_an_entry_sent_more_than_7_days_ago_is_not_followed` |
| R20.2 | `api/tests/test_download_tracking.py::test_nothing_is_read_when_nzbget_is_not_configured` |
| R20.2 | `api/tests/test_download_tracking.py::test_a_non_final_phase_is_polled_again` |
| R20.2 | `api/tests/test_queue_redownload.py::test_a_retry_clears_the_client_status` |
| R20.3 | `api/tests/test_download_tracking.py::test_the_phase_is_stored_while_downloading` |
| R20.3 | `api/tests/test_download_tracking.py::test_the_snapshot_is_the_whole_progress_with_the_nzbget_messages` |
| R20.3 | `api/tests/test_download_tracking.py::test_the_last_check_time_is_stored` |
| R20.3 | `api/tests/test_download_tracking.py::test_the_phase_follows_nzbget_from_one_round_to_the_next` |
| R20.3 | `api/tests/test_download_snapshot.py::test_the_snapshot_keeps_the_messages_and_the_other_fields` |
| R20.3 | `api/tests/test_download_snapshot.py::test_a_snapshot_over_64_kib_is_capped` |
| R20.3 | `api/tests/test_download_snapshot.py::test_the_cap_drops_the_oldest_messages_first` |
| R20.3 | `api/tests/test_download_snapshot.py::test_a_small_snapshot_is_not_trimmed` |
| R20.3 | `api/tests/test_download_snapshot.py::test_a_corrupt_snapshot_is_ignored` |
| R20.3 | `api/tests/test_download_snapshot.py::test_the_encoded_snapshot_is_never_flagged_saved` |
| R20.3 | `api/tests/test_queue_redownload.py::test_the_client_status_of_a_settled_download_is_listed` |
| R20.3 | `api/tests/test_db_migration_v3.py::test_the_status_is_read_from_the_stored_snapshot` |
| R20.3 | `api/tests/test_db_migration_v3.py::test_an_entry_without_a_valid_snapshot_has_no_status` |
| R20.3 | `api/tests/test_db_migration_v3.py::test_no_entry_is_forced_after_the_migration` |
| R20.4 | `api/tests/test_download_tracking.py::test_a_final_phase_settles_the_entry_and_stops_the_polling` |
| R20.5 | `api/tests/test_download_tracking.py::test_an_nzb_nzbget_forgot_is_settled_as_gone` |
| R20.5 | `api/tests/test_download_tracking.py::test_a_gone_entry_keeps_its_last_phase` |
| R20.5 | `api/tests/test_download_tracking.py::test_a_gone_entry_keeps_its_last_snapshot` |
| R20.5 | `api/tests/test_download_tracking.py::test_a_gone_entry_is_not_polled_any_more` |
| R20.5 | `api/tests/test_download_tracking.py::test_an_nzb_never_seen_and_already_forgotten_is_gone_without_a_phase` |
| R20.5 | `api/tests/test_download_tracking.py::test_an_nzbget_error_is_not_taken_for_a_forgotten_download` |
| R20.6 | `api/tests/test_download_tracking.py::test_an_nzbget_error_keeps_the_state` |
| R20.6 | `api/tests/test_download_tracking.py::test_the_entry_is_read_again_after_an_error` |
| R20.7 | `api/tests/test_download_tracking.py::test_an_entry_never_polled_has_no_phase` |
| R20.7 | `api/tests/test_download_snapshot.py::test_a_live_progress_is_not_saved_by_default` |
| R20.7 | `api/tests/test_download_snapshot.py::test_a_decoded_snapshot_is_flagged_saved` |
| R20.7 | `api/tests/test_api_queue.py::test_a_queue_item_has_exactly_the_contract_shape` |
| R20.7 | `api/tests/test_api_queue_download.py::test_the_progress_has_exactly_the_contract_shape` |
| R20.8 | `api/tests/test_download_tracking.py::test_the_download_endpoint_answers_live_when_nzbget_knows_the_nzb` |
| R20.8 | `api/tests/test_download_tracking.py::test_a_live_answer_is_stored_too` |
| R20.8 | `api/tests/test_download_tracking.py::test_the_stored_snapshot_is_answered_when_nzbget_forgot_the_nzb` |
| R20.8 | `api/tests/test_download_tracking.py::test_the_saved_answer_keeps_the_time_of_the_last_live_read` |
| R20.8 | `api/tests/test_download_tracking.py::test_the_saved_answer_is_given_after_the_entry_was_settled_as_gone` |
| R20.8 | `api/tests/test_download_tracking.py::test_a_forgotten_nzb_without_any_snapshot_is_a_404` |
| R20.8 | `api/tests/test_download_tracking.py::test_an_unreadable_nzbget_is_still_a_502_even_with_a_snapshot` |
| R20.8 | `api/tests/test_api_queue_stop.py::test_a_stopped_download_can_still_be_read` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_hides_a_finished_entry` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_keeps_an_unfinished_entry` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_answers_the_number_of_entries_hidden` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_hides_exactly_the_finished_entries` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_with_nothing_to_clear_removes_nothing` |
| R20.9 | `api/tests/test_queue_clear.py::test_clearing_twice_removes_nothing_the_second_time` |
| R20.9 | `api/tests/test_queue_clear.py::test_a_cleared_entry_is_kept_until_the_purge` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_requires_the_csrf_token` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_refuses_a_wrong_csrf_token` |
| R20.9 | `api/tests/test_queue_clear.py::test_clear_requires_a_session` |
| R20.10 | `web/tests/lib/queue-status.test.ts::status badge of a sent entry > shows the download phase %s` |
| R20.10 | `web/tests/lib/queue-status.test.ts::status badge of a sent entry > keeps Sent to NZBGet for the phase %s` |
| R20.10 | `web/tests/lib/queue-status.test.ts::status badge of a sent entry > ignores the download phase of an entry that is not sent` |
| R20.10 | `web/tests/components/queue-tracking.test.tsx::status badge from the download phase > mentions that NZBGet no longer has a gone entry, next to its last phase` |
| R20.10 | `web/tests/components/queue-tracking.test.tsx::stepper from the list > is done for the phase %s without any NZBGet answer` |
| R20.10 | `web/tests/components/queue-tracking.test.tsx::stepper from the list > stops at the download step for the phase %s` |
| R20.10 | `web/tests/components/queue-tracking.test.tsx::French rendering of the download tracking > translates the clear flow` |
| R20.11 | `web/tests/components/queue-tracking.test.tsx::details of a sent entry > shows the last known state notice when the answer is a saved snapshot` |
| R20.11 | `web/tests/components/queue-tracking.test.tsx::polling of a saved snapshot > stops polling once the answer is a saved snapshot` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::details of a sent entry > shows the groups in the details, not in the table` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::details of a sent entry > styles the details row with its own background and a left accent border` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::details of a sent entry > lightens the open row and edges it with the same accent as its details` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::times cell > puts each time label on its own line above its date` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::row click > opens the details on a click on the row and closes them on another` |
| R20.12 | `web/tests/components/queue-tracking.test.tsx::row click > does not toggle the details when an action button of the row is clicked` |
| R20.13 | `web/tests/lib/queue-status.test.ts::finished entries cleared by Clear finished > counts a sent entry that NZBGet no longer knows` |
| R20.13 | `web/tests/lib/queue-status.test.ts::finished entries cleared by Clear finished > keeps a sent entry in the phase %s` |
| R20.13 | `web/tests/components/queue-tracking.test.tsx::Clear finished > is disabled while nothing is finished` |
| R20.13 | `web/tests/components/queue-tracking.test.tsx::Clear finished > clears, reloads the list and reports the number of removed entries` |
| R20.13 | `web/tests/components/queue-tracking.test.tsx::Clear finished > does nothing when the confirmation is declined` |
| R21.1 | `api/tests/test_version.py::test_config_reads_the_version` |
| R21.1 | `api/tests/test_version.py::test_malformed_version_stops_startup` |
| R21.1 | `api/tests/test_version.py::test_dev_placeholder_is_shown_as_dev` |
| R21.1 | `api/tests/test_version.py::test_release_version_is_shown_as_written` |
| R21.1 | `api/tests/test_version.py::test_missing_pyproject_means_dev` |
| R21.1 | `api/tests/test_version.py::test_unreadable_pyproject_stops_startup` |
| R21.1 | `api/tests/test_api_about.py::test_about_returns_the_version_and_the_author` |
| R21.2 | `api/tests/test_version.py::test_author_joins_the_names_of_the_authors_table` |
| R21.2 | `api/tests/test_version.py::test_missing_authors_give_no_author` |
| R21.2 | `api/tests/test_version.py::test_repository_pyproject_holds_the_dev_placeholder_and_the_author` |
| R21.2 | `web/tests/components/about.test.tsx::about dialog > shows the author when the server declares one` |
| R21.2 | `web/tests/components/about.test.tsx::about dialog > shows the author before the version` |
| R21.2 | `web/tests/components/about.test.tsx::about dialog > shows no author row when the server declares none` |
| R21.2 | `web/tests/scripts/set-version.test.ts::repository manifests (ADR 0009) > declares nyxko-dev as author and the dev placeholder in package.json` |
| R21.3 | `web/tests/scripts/set-version.test.ts::set-version script (ADR 0009) > writes the tag into pyproject.toml` |
| R21.3 | `web/tests/scripts/set-version.test.ts::set-version script (ADR 0009) > writes the tag into package.json` |
| R21.3 | `web/tests/scripts/set-version.test.ts::set-version script (ADR 0009) > drops a leading v from the tag` |
| R21.3 | `web/tests/scripts/set-version.test.ts::set-version script (ADR 0009) > keeps the other fields, the author included` |
| R21.3 | `web/tests/scripts/set-version.test.ts::set-version script (ADR 0009) > refuses a tag that is not a version and changes nothing` |
| R21.4 | `web/tests/components/about.test.tsx::about dialog: source code (R21.4) > links to the GitHub repository in a new tab` |
| R21.4 | `web/tests/components/about.test.tsx::about dialog: source code (R21.4) > names the row Source code, after the version` |
| R21.4 | `web/tests/i18n/french.test.tsx::French rendering > renders the source code row of the about dialog in French` |
| R21.5 | `web/tests/lib/app-version.test.ts::application version of the login page (ADR 0009) > shows a release version as it is` |
| R21.5 | `web/tests/lib/app-version.test.ts::application version of the login page (ADR 0009) > shows dev for the placeholder of a source build` |
| R21.5 | `web/tests/lib/app-version.test.ts::application version of the login page (ADR 0009) > shows dev without a version` |
| R21.5 | `web/tests/lib/app-version.test.ts::application version of the login page (ADR 0009) > shows dev for a value that is not a tag: %j` |
| R21.5 | `web/tests/components/login-version.test.tsx::login page version (ADR 0009) > shows the application version under the form` |
| R21.5 | `web/tests/components/login-version.test.tsx::login page version (ADR 0009) > is translated in French` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file recognition > recognizes an NZB by its extension, whatever the case` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file recognition > recognizes an NZB by its media type` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file recognition > does not take an image for an NZB` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file reading > encodes the bytes in base64` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file reading > encodes a file larger than one chunk` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file reading > reads a file as base64` |
| R22.1 | `web/tests/lib/grab-nzb.test.ts::NZB file reading > refuses an empty file` |
| R22.1 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > reads a dropped NZB file and sends it to the inspection in base64` |
| R22.1 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > accepts an NZB file from the file picker` |
| R22.1 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > refuses a dropped file that is neither an image nor an NZB` |
| R22.1 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > refuses an empty NZB file without calling the server` |
| R22.1 | `api/tests/test_api_nzb.py::test_inspecting_needs_the_csrf_token` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_base64_nzb_is_decoded` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_malformed_base64_value_is_refused` |
| R22.2 | `api/tests/test_nzb_upload.py::test_an_empty_file_is_refused` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_file_over_16_mib_is_refused` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_document_that_is_not_an_nzb_is_refused` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_doctype_with_an_entity_is_refused` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_packed_nzb_unpacks_to_the_same_bytes` |
| R22.2 | `api/tests/test_nzb_upload.py::test_a_stored_nzb_that_expands_beyond_the_cap_is_refused` |
| R22.2 | `api/tests/test_api_nzb.py::test_inspecting_an_invalid_nzb_is_a_422` |
| R22.2 | `api/tests/test_api_nzb.py::test_inspecting_an_nzb_with_an_entity_is_a_422` |
| R22.2 | `api/tests/test_api_nzb.py::test_a_body_beyond_the_nzb_cap_is_a_413` |
| R22.2 | `web/tests/lib/grab-nzb.test.ts::NZB file reading > refuses a file over 16 MiB without reading it` |
| R22.2 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > shows the reason of a refused NZB and stays on step 1` |
| R22.3 | `api/tests/test_api_nzb.py::test_inspecting_prefills_the_release_password_and_category` |
| R22.3 | `api/tests/test_api_nzb.py::test_inspecting_returns_the_summary` |
| R22.3 | `api/tests/test_api_nzb.py::test_inspecting_stores_nothing` |
| R22.3 | `api/tests/test_nzb_upload.py::test_the_file_name_loses_its_folders_and_control_characters` |
| R22.3 | `api/tests/test_nzb_upload.py::test_the_summary_counts_the_files_and_groups` |
| R22.4 | `api/tests/test_nzb_upload.py::test_the_nzb_suffix_is_dropped_from_the_release` |
| R22.4 | `api/tests/test_nzb_upload.py::test_no_file_name_gives_nothing` |
| R22.4 | `api/tests/test_nzb_upload.py::test_the_release_is_the_nzb_name_first` |
| R22.4 | `api/tests/test_nzb_upload.py::test_the_nzb_title_is_a_name_too` |
| R22.4 | `api/tests/test_nzb_upload.py::test_without_name_the_release_is_the_file_name` |
| R22.4 | `api/tests/test_nzb_upload.py::test_without_name_nor_file_name_the_release_is_the_largest_file_subject` |
| R22.5 | `api/tests/test_nzb_upload.py::test_a_password_between_double_braces_is_read_from_the_file_name` |
| R22.5 | `api/tests/test_nzb_upload.py::test_the_password_comes_from_the_nzb_first` |
| R22.5 | `api/tests/test_nzb_upload.py::test_without_nzb_password_it_comes_from_the_file_name` |
| R22.5 | `api/tests/test_nzb_upload.py::test_an_unusable_nzb_password_falls_back_on_the_file_name_with_a_warning` |
| R22.5 | `api/tests/test_nzb_upload.py::test_no_password_gives_none` |
| R22.6 | `api/tests/test_nzb_upload.py::test_a_season_or_episode_marker_guesses_sonarr` |
| R22.6 | `api/tests/test_nzb_upload.py::test_a_year_guesses_radarr` |
| R22.6 | `api/tests/test_nzb_upload.py::test_a_series_marker_wins_over_a_year` |
| R22.6 | `api/tests/test_nzb_upload.py::test_a_name_without_marker_guesses_nothing` |
| R22.6 | `api/tests/test_nzb_upload.py::test_the_nzb_category_goes_through_the_category_rules` |
| R22.6 | `api/tests/test_nzb_upload.py::test_an_unknown_nzb_category_falls_back_on_the_guess` |
| R22.6 | `api/tests/test_nzb_upload.py::test_a_guessed_category_is_flagged` |
| R22.6 | `api/tests/test_nzb_upload.py::test_without_category_nor_guess_the_target_is_none` |
| R22.7 | `api/tests/test_nzb_upload.py::test_the_fingerprint_is_the_sha256_of_the_file` |
| R22.7 | `api/tests/test_api_nzb.py::test_an_nzb_already_in_the_queue_is_flagged_as_a_duplicate` |
| R22.7 | `api/tests/test_api_nzb.py::test_a_new_nzb_has_no_duplicate` |
| R22.7 | `api/tests/test_api_nzb.py::test_a_duplicate_can_still_be_added` |
| R22.7 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > flags a duplicate with a link to the entry` |
| R22.8 | `api/tests/test_api_nzb.py::test_adding_answers_201_with_the_queue_item_shape` |
| R22.8 | `api/tests/test_api_nzb.py::test_the_entry_shows_the_file_name_and_the_nzb_groups` |
| R22.8 | `api/tests/test_api_nzb.py::test_adding_an_invalid_nzb_is_a_422_and_stores_nothing` |
| R22.8 | `api/tests/test_api_nzb.py::test_the_release_is_mandatory` |
| R22.8 | `api/tests/test_api_nzb.py::test_an_unconfigured_nzbget_is_a_409` |
| R22.8 | `api/tests/test_api_nzb.py::test_the_usenet_provider_is_not_needed` |
| R22.8 | `web/tests/lib/grab-nzb.test.ts::NZB form > needs a release name` |
| R22.8 | `web/tests/lib/grab-nzb.test.ts::NZB form > refuses a password with a control character` |
| R22.8 | `web/tests/lib/grab-nzb.test.ts::NZB form > builds the queue request with the NZB, the trimmed release and the password` |
| R22.8 | `web/tests/lib/grab-nzb.test.ts::NZB form > omits an empty password and an empty category label` |
| R22.8 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > adds the NZB to the queue with the checked fields and opens the entry` |
| R22.9 | `api/tests/test_api_nzb.py::test_the_nzb_and_the_password_are_stored_encrypted` |
| R22.9 | `api/tests/test_api_nzb.py::test_no_answer_returns_the_password` |
| R22.9 | `api/tests/test_api_nzb.py::test_the_entry_is_sent_without_any_search` |
| R22.9 | `api/tests/test_api_nzb.py::test_nzbget_receives_the_provided_nzb_with_its_password_and_category` |
| R22.9 | `api/tests/test_api_nzb.py::test_a_forced_client_category_wins` |
| R22.9 | `api/tests/test_api_nzb.py::test_the_log_says_that_no_search_was_made` |
| R22.9 | `api/tests/test_api_nzb.py::test_a_refused_send_is_an_nzbget_error` |
| R22.9 | `api/tests/test_api_nzb.py::test_a_retry_sends_the_same_nzb_again` |
| R22.10 | `web/tests/lib/grab-nzb.test.ts::NZB form > is prefilled from the inspection` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > shows only the fields an NZB needs, prefilled` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > asks to check a guessed destination and a password read from the file` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > summarizes the file in the side panel` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > closes the source into the file name` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > is cleared once added, back to step 1` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::NZB file (ADR 0018) > keeps Add to queue disabled without a release name` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::undetermined category > asks to choose the destination of an NZB that tells none` |
| R22.10 | `web/tests/components/grab-stepper.test.tsx::undetermined category > shows no notice for a guessed NZB destination` |
| R23.1 | `api/tests/test_settings_sabnzbd.py::test_nzbget_is_the_default_active_client` |
| R23.1 | `api/tests/test_settings_sabnzbd.py::test_an_unknown_client_is_refused` |
| R23.1 | `api/tests/test_settings_sabnzbd.py::test_the_active_client_alone_can_be_changed` |
| R23.1 | `api/tests/test_download_clients.py::test_the_active_client_is_the_one_saved` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_the_sabnzbd_defaults` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_a_url_base_path_is_accepted` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_an_invalid_url_base_is_refused` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_an_invalid_url_base_is_a_422` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_the_api_key_never_shows_in_a_repr_or_a_dump` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_the_public_view_only_says_the_api_key_is_configured` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_an_update_without_api_key_keeps_it` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_an_update_with_an_api_key_replaces_it` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_clear_api_key_removes_it` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_an_api_key_and_clear_api_key_together_are_refused` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_the_api_key_is_stored_encrypted` |
| R23.2 | `api/tests/test_settings_sabnzbd.py::test_the_api_saves_sabnzbd_and_never_echoes_the_key` |
| R23.2 | `api/tests/test_sabnzbd_client.py::test_sabnzbd_is_configured_once_its_api_key_is_saved` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd URL base (mirror of the server) > accepts %j` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd URL base (mirror of the server) > refuses %j` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd URL base (mirror of the server) > refuses a URL base longer than 100 characters` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd form validation > refuses a new API key together with clearing it` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd update > keeps the stored API key when the input is empty` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd update > replaces the API key when one is typed` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd update > clears the API key on the explicit action` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd update > drops the trailing slash of the URL base` |
| R23.2 | `web/tests/lib/download-client-settings.test.ts::SABnzbd update > never prefills the API key from the saved settings` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_the_found_nzb_goes_to_sabnzbd_not_nzbget` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_the_entry_records_sabnzbd_and_its_nzo_id` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_the_log_names_sabnzbd` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_a_refused_nzb_is_client_failed` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_an_nzb_file_entry_is_sent_to_sabnzbd` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_an_rss_grab_without_the_client_settings_fails_before_any_send` |
| R23.3 | `api/tests/test_queue_sabnzbd.py::test_the_stored_client_is_kept_in_the_database` |
| R23.3 | `api/tests/test_download_clients.py::test_the_nzbget_id_is_given_as_text` |
| R23.3 | `api/tests/test_download_clients.py::test_an_nzbid_is_a_positive_integer` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_an_accepted_nzb_gives_the_nzo_id` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_the_nzb_is_uploaded_as_the_release_file` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_the_release_category_and_password_are_sent` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_no_password_parameter_without_a_password` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_no_category_parameter_without_a_category` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_a_refused_nzb_is_rejected` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_an_answer_without_id_is_rejected` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_a_wrong_api_key_is_auth_failed` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_an_id_that_is_not_an_nzo_id_is_invalid` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_an_unreachable_sabnzbd_is_its_diagnostic` |
| R23.4 | `api/tests/test_sabnzbd_client.py::test_the_request_never_shows_the_password_nor_the_nzb` |
| R23.4 | `api/tests/test_queue_sabnzbd.py::test_sabnzbd_receives_the_release_category_and_password` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_the_url_joins_scheme_host_port_and_base` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_an_ipv6_host_is_bracketed` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_a_call_asks_for_json_with_the_api_key` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_the_url_base_prefixes_the_api_path` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_an_nzb_is_posted_as_a_multipart_file` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_another_http_status_is_http_error` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_a_reply_over_the_cap_is_invalid` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_a_closed_port_is_connection_refused` |
| R23.4 | `api/tests/test_sabnzbd_http.py::test_the_request_repr_shows_only_its_mode` |
| R23.5 | `api/tests/test_queue_sabnzbd.py::test_a_search_is_refused_while_the_active_client_is_not_configured` |
| R23.5 | `api/tests/test_queue_sabnzbd.py::test_the_refusal_names_the_active_client` |
| R23.6 | `api/tests/test_queue_sabnzbd.py::test_after_a_switch_new_entries_go_to_the_new_client` |
| R23.6 | `api/tests/test_queue_sabnzbd.py::test_an_entry_sent_before_a_switch_is_still_followed_in_its_client` |
| R23.6 | `api/tests/test_queue_sabnzbd.py::test_an_entry_sent_before_a_switch_is_stopped_in_its_client` |
| R23.6 | `api/tests/test_download_clients.py::test_an_entry_talks_to_the_client_it_was_sent_to` |
| R23.6 | `api/tests/test_download_clients.py::test_a_stored_id_that_is_not_an_nzbid_is_never_sent_to_nzbget` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_queue_status_maps_to_its_phase` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_job_of_a_paused_queue_is_paused` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_queued_job_of_a_running_queue_stays_queued` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_history_job_in_post_processing_is_post_processing` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_finished_history_job_reports_its_final_status` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_the_progress_names_its_client_and_id` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_the_queue_is_read_first_and_filtered_by_the_id` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_the_history_is_read_when_the_queue_does_not_have_the_job` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_slot_of_another_job_is_not_taken` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_job_in_neither_list_is_none` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_an_invalid_stored_id_is_never_sent` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_sabnzbd_5_uuid_job_id_is_followed` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_an_unreachable_sabnzbd_raises_a_client_error` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_wrong_api_key_is_auth_failed` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_an_api_key_refused_with_http_403_is_auth_failed` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_a_reply_without_slots_is_invalid` |
| R23.7 | `api/tests/test_sabnzbd_progress.py::test_the_action_line_is_the_post_processing_info` |
| R23.7 | `api/tests/test_queue_sabnzbd.py::test_the_progress_is_read_from_sabnzbd` |
| R23.7 | `api/tests/test_queue_sabnzbd.py::test_the_monitor_settles_a_completed_sabnzbd_job` |
| R23.7 | `api/tests/test_queue_sabnzbd.py::test_a_job_sabnzbd_forgot_is_gone` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_sizes_are_read_from_the_megabytes` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_percent_is_computed_from_the_sizes` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_speed_and_time_left_are_given_while_downloading` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_a_paused_job_has_no_speed_nor_time_left` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_health_is_estimated_from_the_missing_megabytes` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_post_processing_progress_is_not_reported` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_a_history_job_gives_its_size` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_a_job_failed_before_any_data_has_no_size_and_no_percent` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_a_job_failed_midway_gives_the_share_downloaded` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_the_time_left_is_parsed` |
| R23.8 | `api/tests/test_sabnzbd_progress.py::test_an_invalid_size_is_unknown` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_the_labels_of_a_queued_job_are_warnings` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_the_stage_lines_are_info_and_the_failure_an_error_last` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_the_failure_message_is_not_repeated_as_a_stage_line` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_the_messages_are_dated_when_the_job_completed` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_at_most_fifty_messages_are_kept_the_newest` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_the_api_key_is_masked_in_the_messages` |
| R23.9 | `api/tests/test_sabnzbd_progress.py::test_control_characters_are_stripped_from_the_messages` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_queued_job_is_deleted_with_its_files` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_post_processing_job_has_its_post_processing_aborted` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_job_sabnzbd_no_longer_has_is_refused` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_delete_that_did_not_touch_the_job_is_refused` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_stop_with_a_wrong_api_key_is_auth_failed` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_a_stop_of_an_unreachable_sabnzbd_is_its_diagnostic` |
| R23.10 | `api/tests/test_sabnzbd_client.py::test_an_invalid_id_is_never_sent_to_stop` |
| R23.10 | `api/tests/test_queue_sabnzbd.py::test_stop_deletes_the_job_in_sabnzbd` |
| R23.10 | `api/tests/test_queue_sabnzbd.py::test_stop_during_post_processing_aborts_it` |
| R23.11 | `api/tests/test_sabnzbd_client.py::test_a_duplicate_cannot_be_forced_in_sabnzbd` |
| R23.11 | `api/tests/test_queue_sabnzbd.py::test_a_sabnzbd_entry_cannot_be_forced` |
| R23.11 | `web/tests/lib/download-client-settings.test.ts::forced download by client (ADR 0021) > is possible in NZBGet` |
| R23.11 | `web/tests/lib/download-client-settings.test.ts::forced download by client (ADR 0021) > is never possible in SABnzbd` |
| R23.11 | `web/tests/lib/download-client-settings.test.ts::forced download by client (ADR 0021) > is not offered for a SABnzbd entry, whatever its final status` |
| R23.11 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > never offers to force a duplicate deleted in SABnzbd` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_a_reachable_sabnzbd_with_a_good_key_is_ok_with_its_version` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_the_key_is_proven_by_a_call_that_needs_it` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_without_api_key_nothing_is_called` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_a_refused_api_key_is_auth_failed` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_an_api_key_refused_with_http_403_is_auth_failed` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_an_unexpected_version_text_is_invalid` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_an_unreachable_sabnzbd_gives_its_diagnostic` |
| R23.12 | `api/tests/test_sabnzbd_check.py::test_the_message_never_contains_the_api_key` |
| R23.12 | `api/tests/test_sabnzbd_http.py::test_an_http_401_is_auth_failed` |
| R23.12 | `api/tests/test_sabnzbd_http.py::test_an_http_403_with_a_text_body_is_auth_failed` |
| R23.12 | `api/tests/test_queue_sabnzbd.py::test_the_sabnzbd_test_route_checks_the_saved_settings` |
| R23.12 | `api/tests/test_settings_sabnzbd.py::test_the_sabnzbd_test_without_a_key_says_not_configured` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_a_sent_entry_becomes_sent_to_client` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_nzbid_becomes_a_text_download_id_of_nzbget` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_an_entry_never_sent_has_no_client` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_old_error_codes_are_renamed` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_forced_category_is_kept_as_client_category` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_feed_category_is_kept_as_client_category` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_a_stored_snapshot_is_still_readable` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_other_columns_are_copied` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_logs_of_an_entry_survive_the_rebuild` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_old_status_is_no_longer_accepted` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_the_category_of_a_rule_is_renamed` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_a_rule_without_category_keeps_its_fields_and_order` |
| R23.13 | `api/tests/test_db_migration_v7.py::test_no_rule_saved_stays_empty` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > selects NZBGet, the default client, and shows its settings` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > shows the SABnzbd settings of a SABnzbd active client` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > saves the SABnzbd settings without an API key left empty` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > sends a typed API key, then empties the input` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > refuses an invalid URL base before any request` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > offers to clear a stored API key with API key wording` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > tests the saved SABnzbd settings and shows the diagnostic` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > is translated in French` |
| R23.14 | `web/tests/lib/download-client-settings.test.ts::active client > accepts %s` |
| R23.14 | `web/tests/lib/download-client-settings.test.ts::active client > refuses another client` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > makes the client chosen in the list the active one at once` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > has no separate button to apply the client` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > keeps the active client and shows why when the switch fails` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > warns when the active client is not configured yet` |
| R23.14 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > does not warn once the active client is configured` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > names the client of a sent entry` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > names NZBGet for an entry NZBGet received` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > says that SABnzbd no longer has a gone entry` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > names SABnzbd in the stop dialog` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > shows the SABnzbd stage, its messages and the info kind in the details` |
| R23.15 | `web/tests/components/queue-sabnzbd.test.tsx::queue entry sent to SABnzbd (ADR 0021) > names SABnzbd in French` |
| R23.16 | `api/tests/test_client_profiles.py::test_the_tested_versions_are_nzbget_26_3_and_sabnzbd_5_2_1` |
| R23.16 | `api/tests/test_client_profiles.py::test_every_profile_has_an_implementation` |
| R23.16 | `api/tests/test_client_profiles.py::test_each_client_is_built_from_its_profile` |
| R23.16 | `api/tests/test_client_profiles.py::test_routing_follows_the_profile_factory` |
| R23.16 | `api/tests/test_client_profiles.py::test_the_profiles_are_sorted_oldest_first` |
| R23.16 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > mirrors the server profiles and their tested versions` |
| R23.16 | `api/tests/test_client_profiles.py::test_a_single_major_profile_is_labelled_with_its_major` |
| R23.16 | `api/tests/test_client_profiles.py::test_a_range_profile_is_labelled_with_both_ends` |
| R23.16 | `api/tests/test_client_profiles.py::test_a_range_must_go_up` |
| R23.16 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > labels a single major profile with its major` |
| R23.16 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > labels a range profile with both ends` |
| R23.17 | `api/tests/test_api_client_profiles.py::test_both_clients_follow_the_version_by_default` |
| R23.17 | `api/tests/test_api_client_profiles.py::test_a_profile_can_be_forced_and_back_to_auto` |
| R23.17 | `api/tests/test_api_client_profiles.py::test_an_unknown_profile_is_refused_without_echo` |
| R23.17 | `api/tests/test_api_client_profiles.py::test_another_update_keeps_the_forced_profile` |
| R23.18 | `api/tests/test_client_profiles.py::test_the_major_version_is_read_from_the_reported_one` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_tested_version_is_tested` |
| R23.18 | `api/tests/test_client_profiles.py::test_another_version_of_the_same_major_is_untested` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_major_without_profile_uses_the_nearest_one` |
| R23.18 | `api/tests/test_client_profiles.py::test_an_unread_version_uses_the_newest_profile` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_forced_profile_is_used_whatever_the_version` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_forced_profile_of_another_major_is_flagged` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_profile_of_the_other_client_is_ignored` |
| R23.18 | `api/tests/test_api_settings.py::test_nzbget_test_route_against_a_fake_http_server` |
| R23.18 | `api/tests/test_client_profiles.py::test_every_major_of_a_range_uses_it` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_tested_version_of_a_range_is_tested` |
| R23.18 | `api/tests/test_client_profiles.py::test_outside_every_range_the_nearest_end_wins` |
| R23.18 | `api/tests/test_client_profiles.py::test_a_forced_range_covers_its_majors` |
| R23.19 | `api/tests/test_client_profiles.py::test_the_warning_lines_name_the_version_and_the_profile` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_reported_version_is_kept` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_value_that_is_not_a_version_is_dropped` |
| R23.19 | `api/tests/test_client_profiles.py::test_the_version_is_read_once_then_cached` |
| R23.19 | `api/tests/test_client_profiles.py::test_sabnzbd_reports_its_version_too` |
| R23.19 | `api/tests/test_client_profiles.py::test_the_version_is_read_again_after_an_hour` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_failed_read_is_retried_after_five_minutes` |
| R23.19 | `api/tests/test_client_profiles.py::test_changing_the_client_address_forgets_the_version` |
| R23.19 | `api/tests/test_client_profiles.py::test_an_unconfigured_client_is_not_asked` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_broken_answer_is_undetected` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_hanging_client_is_given_up_quickly` |
| R23.19 | `api/tests/test_client_profiles.py::test_a_second_caller_does_not_wait_for_a_read_in_progress` |
| R23.19 | `api/tests/test_api_client_profiles.py::test_the_sabnzbd_test_gives_the_profile_and_the_status` |
| R23.19 | `api/tests/test_api_client_profiles.py::test_a_failed_test_is_undetected` |
| R23.19 | `api/tests/test_api_client_profiles.py::test_a_send_to_an_untested_version_is_logged` |
| R23.19 | `api/tests/test_api_client_profiles.py::test_a_send_to_a_tested_version_logs_no_warning` |
| R23.19 | `api/tests/test_download_tracking.py::test_a_hanging_monitor_never_delays_a_queued_search` |
| R23.19 | `api/tests/test_nzbget_check.py::test_result_has_only_the_documented_keys` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > offers automatic and the versions of the client, without the tested ones` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > saves a version chosen for NZBGet with its settings` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > shows the API profile of a tested version without a warning` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > warns about a %s version` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > shows no profile on a failed test, which already says why` |
| R23.20 | `web/tests/components/download-client-tab.test.tsx::Settings > Download client > translates the version warning in French` |
| R23.20 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > accepts %s %s` |
| R23.20 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > refuses %s %s` |
| R23.20 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > warns about the same statuses as the server` |
| R23.20 | `web/tests/lib/download-client-settings.test.ts::API profiles (ADR 0023) > sends the chosen profile with the SABnzbd settings` |
| R23.20 | `web/tests/lib/settings-form.test.ts::NZBGet API profile (ADR 0023) > shows the saved profile and sends it back` |
| R24.1 | `api/tests/usenet/test_wiring.py::test_the_queue_worker_searches_with_the_native_engine_by_default` |
| R24.1 | `api/tests/usenet/test_engine.py::test_a_second_run_while_one_is_in_progress_is_refused` |
| R24.1 | `api/tests/usenet/test_engine.py::test_cancelling_a_run_closes_every_connection_and_frees_the_runner` |
| R24.1 | `api/tests/usenet/test_engine.py::test_a_run_over_the_time_limit_ends_timeout` |
| R24.1 | `api/tests/usenet/test_engine.py::test_a_complete_post_is_found_among_interleaved_articles` |
| R24.1 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_locate_brackets_the_first_article_at_or_after_a_moment` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_locate_works_with_one_probe_at_a_time` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_moment_after_the_newest_article_is_bracketed_at_the_high_end` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_moment_before_the_oldest_article_is_bracketed_at_the_low_end` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_probes_that_cannot_be_dated_are_ignored` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_nothing_that_can_be_dated_leaves_the_whole_range` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_window_of_a_timestamp_is_centered_on_it_with_the_timestamp_margins` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_window_of_a_day_covers_the_24_hours_of_the_day_plus_margins` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_article_range_contains_the_window_and_the_reference_is_inside` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_window_entirely_older_than_the_group_collapses_to_its_low_end` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_number_of_probes_grows_slowly_with_the_group_size` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_round_probes_one_position_per_connection` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_round_never_probes_more_than_the_cap` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_more_connections_need_fewer_rounds_to_bound_a_window` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_two_bounds_of_a_window_are_searched_at_the_same_time` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_article_range_of_a_window_is_known_within_the_bound_resolution` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_tolerance_is_one_percent_of_the_window_up_to_a_quarter_of_the_first_stride` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_tolerance_never_exceeds_a_quarter_of_the_sampling_stride` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_the_tolerance_is_never_below_the_base_resolution` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_large_window_is_bounded_within_the_tolerance_and_rounded_outward` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_large_window_needs_fewer_rounds_than_the_fixed_resolution` |
| R24.2 | `api/tests/usenet/test_window_bounds.py::test_a_small_window_keeps_the_base_resolution` |
| R24.2 | `api/tests/usenet/test_engine.py::test_a_post_is_found_though_dates_of_other_articles_are_forged` |
| R24.2 | `api/tests/usenet/test_engine.py::test_a_post_outside_the_window_is_not_found` |
| R24.2 | `api/tests/usenet/test_headers.py::test_the_date_of_a_position_is_the_median_of_the_articles_around_it` |
| R24.2 | `api/tests/usenet/test_headers.py::test_a_position_without_a_dated_article_around_widens_its_window` |
| R24.2 | `api/tests/usenet/test_headers.py::test_a_position_outside_the_group_cannot_be_dated` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_coverage_merges_touching_and_overlapping_ranges` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_coverage_reports_the_gaps_of_a_range` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_coverage_region_of_an_unread_article_is_none` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_coverage_add_bridging_several_ranges_merges_them` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_first_stride_is_a_fraction_of_a_small_window_and_capped_for_a_large_one` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_each_level_lists_its_probes_nearest_to_the_reference_first` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_the_stride_halves_from_level_to_level_until_the_sweep` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_the_levels_together_read_the_whole_window` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_a_small_window_goes_straight_to_the_sweep` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_a_short_post_between_probes_is_still_read_by_the_sweep` |
| R24.3 | `api/tests/usenet/test_sampler.py::test_the_first_probe_is_the_nearest_to_the_reference` |
| R24.3 | `api/tests/usenet/test_engine.py::test_the_post_is_found_without_reading_the_whole_window` |
| R24.3 | `api/tests/usenet/test_engine.py::test_a_short_post_between_the_probes_is_found_by_refinement` |
| R24.3 | `api/tests/usenet/test_engine.py::test_a_name_that_matches_nothing_reads_the_whole_window_then_gives_up` |
| R24.4 | `api/tests/usenet/test_engine.py::test_the_search_reads_one_clean_chunk_on_each_side_of_the_post` |
| R24.4 | `api/tests/usenet/test_engine.py::test_the_search_stops_at_the_first_complete_post` |
| R24.4 | `api/tests/usenet/test_engine.py::test_a_complete_post_is_found_among_interleaved_articles` |
| R24.4 | `api/tests/usenet/test_engine.py::test_the_post_is_found_without_reading_the_whole_window` |
| R24.4 | `api/tests/usenet/test_engine.py::test_the_overviews_around_the_hit_come_with_the_search_so_no_final_pass_is_needed` |
| R24.4 | `api/tests/usenet/test_engine.py::test_what_is_read_past_the_post_is_the_clean_chunk_and_the_requests_in_flight` |
| R24.4 | `api/tests/usenet/test_engine.py::test_the_requests_around_the_hit_are_small_and_never_overlap` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_side_hands_out_the_next_articles_outward_and_stops_at_the_window_edge` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_the_sides_are_read_alternately_while_nothing_tells_them_apart` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_side_with_a_match_in_its_farthest_chunk_is_not_clean` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_side_is_not_clean_until_a_whole_chunk_has_been_read_beyond_its_origin` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_clean_side_is_read_four_times_slower_while_the_post_is_incomplete` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_complete_post_and_a_clean_chunk_end_the_side` |
| R24.4 | `api/tests/usenet/test_group_search.py::test_a_complete_post_still_reads_the_side_that_is_not_clean` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_default_request_size_starts_at_2500_and_is_capped_at_20000` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_size_starts_at_the_base` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_size_doubles_while_the_throughput_keeps_improving` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_size_never_exceeds_the_cap` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_doubling_that_does_not_pay_goes_back_and_stays` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_gain_under_the_threshold_does_not_pay` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_requests_of_another_size_say_nothing_about_the_current_one` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_short_request_at_the_edge_of_the_window_says_nothing` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_size_waits_for_enough_completed_requests_before_changing` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_cap_equal_to_the_base_never_grows` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_requests_grow_when_latency_dominates_and_the_post_is_large` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_requests_never_grow_past_the_cap_of_the_tuning` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_the_requests_around_a_hit_never_overlap_whatever_their_size` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_what_is_read_past_the_post_is_the_clean_chunk_and_the_requests_in_flight_at_most_the_cap` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_side_reads_at_the_grown_size_while_the_post_may_go_on` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_clean_side_goes_back_to_the_base_size` |
| R24.4 | `api/tests/usenet/test_request_sizer.py::test_a_complete_post_sends_every_side_back_to_the_base_size` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_zlib_commands_come_first` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_without_xzhdr_the_gzip_feature_and_xhdr_come_second` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_without_any_compression_plain_commands_are_used` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_a_command_the_server_refuses_is_skipped_even_when_advertised` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_rfc_commands_are_used_when_the_server_has_them` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_a_command_accepted_but_never_answered_is_skipped_after_its_timeout` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_xpat_is_never_used` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_dates_come_from_the_overview_when_the_header_command_has_none` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_overview_command_scans_the_subjects_when_no_header_command_works` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_a_server_without_any_overview_command_fails_the_search` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_an_unknown_group_is_a_refusal_and_no_connection_leaks` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_an_empty_group_is_reported_without_testing_any_command` |
| R24.5 | `api/tests/usenet/test_engine.py::test_the_same_post_is_found_whatever_commands_the_server_has` |
| R24.5 | `api/tests/usenet/test_engine.py::test_the_log_tells_the_commands_the_window_and_the_result` |
| R24.5 | `api/tests/usenet/test_nntp_client.py::test_a_compressed_block_is_read_with_the_terminator_inside_or_after` |
| R24.5 | `api/tests/usenet/test_nntp_client.py::test_after_xfeature_the_plain_commands_answer_compressed` |
| R24.5 | `api/tests/usenet/test_nntp_client.py::test_a_range_without_articles_is_an_empty_block_not_an_error` |
| R24.5 | `api/tests/usenet/test_nntp_client.py::test_capabilities_are_the_upper_cased_labels` |
| R24.5 | `api/tests/usenet/test_headers.py::test_range_commands_name_the_field_only_for_header_commands` |
| R24.5 | `api/tests/usenet/test_headers.py::test_dates_are_read_from_header_lines_and_overview_lines` |
| R24.5 | `api/tests/usenet/test_headers.py::test_an_unreadable_date_is_none` |
| R24.5 | `api/tests/usenet/test_headers.py::test_overview_hits_carry_the_message_id_poster_date_and_size` |
| R24.5 | `api/tests/usenet/test_headers.py::test_an_overview_line_with_a_broken_shape_is_refused` |
| R24.5 | `api/tests/usenet/test_headers.py::test_overview_ranges_read_through_small_gaps_and_split_big_ones` |
| R24.5 | `api/tests/usenet/test_headers.py::test_overview_ranges_are_capped_in_size` |
| R24.5 | `api/tests/usenet/test_headers.py::test_a_scan_with_overviews_reads_the_overview_command` |
| R24.5 | `api/tests/usenet/test_engine.py::test_a_server_whose_overviews_are_not_compressed_reads_subjects_around_the_hit` |
| R24.5 | `api/tests/usenet/test_headers.py::test_the_posters_of_many_overviews_share_one_string` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_faster_command_wins_the_race` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_tie_keeps_the_compressed_command` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_plain_command_only_a_little_faster_does_not_replace_the_compressed_one` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_plain_command_at_least_twenty_percent_faster_replaces_the_compressed_one` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_race_is_open_until_each_command_has_its_timed_requests` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_two_commands_alternate_while_the_race_is_open` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_request_beyond_the_race_uses_the_preferred_command_and_is_not_timed` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_command_without_alternative_has_no_race_and_says_nothing` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_decided_race_is_not_timed_again` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_profile_races_only_the_plain_commands_that_work` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_plain_overview_wins_when_the_compressed_one_is_slower` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_compressed_overview_wins_when_the_plain_one_is_slower` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_tie_between_the_overview_commands_keeps_the_compressed_one` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_rest_of_the_read_around_the_hit_uses_the_winner` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_requests_of_the_race_never_read_an_article_twice` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_final_overview_pass_stays_empty_with_the_plain_overview` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_plain_overview_gives_every_match_its_overview` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_server_with_one_overview_command_does_not_race` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_subjects_race_on_the_probes_of_the_sampling` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_window_bounds_are_not_raced` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_plain_read_never_gets_a_connection_where_the_feature_was_enabled` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_full_pool_swaps_an_idle_connection_of_the_other_framing` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_after_a_plain_win_the_overviews_are_no_longer_read_in_the_gzip_mode` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_the_gzip_overview_wins_on_a_server_with_only_the_feature_when_plain_is_slower` |
| R24.5 | `api/tests/usenet/test_command_races.py::test_a_plain_read_never_uses_a_connection_where_xfeature_was_enabled` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_plain_commands_that_work_are_kept_as_alternatives_of_the_compressed_ones` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_a_plain_command_the_server_refuses_is_no_alternative` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_the_plain_commands_are_tested_before_the_gzip_feature_is_enabled` |
| R24.5 | `api/tests/usenet/test_capabilities.py::test_a_server_with_plain_commands_only_has_no_alternative` |
| R24.6 | `api/tests/usenet/test_headers.py::test_a_block_without_the_name_is_never_split_into_lines` |
| R24.6 | `api/tests/usenet/test_headers.py::test_matching_is_case_insensitive` |
| R24.6 | `api/tests/usenet/test_headers.py::test_the_name_is_searched_in_the_subject_only_not_in_the_other_fields` |
| R24.6 | `api/tests/usenet/test_headers.py::test_the_article_number_is_not_part_of_the_subject` |
| R24.6 | `api/tests/usenet/test_headers.py::test_a_name_with_accents_is_matched_case_insensitively` |
| R24.6 | `api/tests/usenet/test_headers.py::test_a_match_on_the_last_line_without_a_final_line_break_is_found` |
| R24.6 | `api/tests/usenet/test_headers.py::test_two_matches_on_one_line_give_one_candidate_line` |
| R24.6 | `api/tests/usenet/test_headers.py::test_the_candidate_lines_of_a_block_are_found_without_altering_it` |
| R24.6 | `api/tests/usenet/test_headers.py::test_a_reply_fed_in_tiny_parts_gives_the_same_matches_as_the_whole_block` |
| R24.6 | `api/tests/usenet/test_engine.py::test_the_matching_is_case_insensitive` |
| R24.6 | `api/tests/usenet/test_engine.py::test_only_the_subject_is_searched_not_the_poster` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_a_bracketed_file_counter_a_quoted_name_and_a_segment_counter` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_the_yenc_keyword_is_not_required` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_every_file_counter_spelling_is_read` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_the_segment_counter_is_the_last_parenthesis` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_the_file_name_is_the_last_quoted_text` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_a_subject_without_counters_is_a_single_file_single_segment` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_a_subject_without_a_quoted_name_uses_the_whole_subject_as_file_name` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_an_impossible_counter_is_ignored` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_the_header_is_case_folded_and_whitespace_collapsed` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_two_files_of_one_post_share_a_post_key` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_the_number_of_files_is_part_of_the_post_key` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_without_a_header_the_post_key_uses_the_base_file_name` |
| R24.7 | `api/tests/usenet/test_subjects.py::test_base_file_name_drops_part_and_archive_extensions` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_a_post_with_every_file_and_segment_is_complete` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_segments_out_of_order_and_interleaved_with_another_post_still_complete` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_a_missing_segment_makes_the_post_incomplete` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_a_missing_file_makes_the_post_incomplete` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_the_same_article_number_is_added_once` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_a_reposted_segment_counts_once_and_the_oldest_article_wins` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_two_posts_with_different_headers_are_kept_apart` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_two_posts_with_the_same_header_and_another_file_count_are_kept_apart` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_without_file_counters_the_post_is_complete_when_every_seen_file_is_full` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_count_in_counts_hits_inside_a_range_whatever_the_insertion_order` |
| R24.8 | `api/tests/usenet/test_post_assembly.py::test_a_name_matching_too_many_headers_fails_the_search` |
| R24.8 | `api/tests/usenet/test_subjects.py::test_two_files_of_one_post_share_a_post_key` |
| R24.8 | `api/tests/usenet/test_subjects.py::test_the_number_of_files_is_part_of_the_post_key` |
| R24.8 | `api/tests/usenet/test_subjects.py::test_without_a_header_the_post_key_uses_the_base_file_name` |
| R24.9 | `api/tests/usenet/test_post_assembly.py::test_one_missing_file_and_a_negligible_share_of_segments_is_acceptable` |
| R24.9 | `api/tests/usenet/test_post_assembly.py::test_two_missing_files_are_refused_even_with_every_segment_of_the_others` |
| R24.9 | `api/tests/usenet/test_post_assembly.py::test_one_percent_of_the_segments_missing_is_acceptable_more_is_not` |
| R24.9 | `api/tests/usenet/test_post_assembly.py::test_the_tolerance_counts_segments_over_the_files_present_only` |
| R24.9 | `api/tests/usenet/test_post_assembly.py::test_posts_are_ranked_fewer_files_missing_first_then_fewer_segments_missing` |
| R24.9 | `api/tests/usenet/test_engine.py::test_one_segment_missing_out_of_a_hundred_is_accepted` |
| R24.9 | `api/tests/usenet/test_engine.py::test_two_segments_missing_out_of_a_hundred_are_refused` |
| R24.9 | `api/tests/usenet/test_engine.py::test_one_missing_file_is_accepted_two_are_refused` |
| R24.9 | `api/tests/usenet/test_engine.py::test_the_poster_breaks_a_tie_between_two_complete_posts` |
| R24.9 | `api/tests/usenet/test_engine.py::test_without_a_poster_the_first_post_seen_wins` |
| R24.9 | `api/tests/usenet/test_engine.py::test_a_poster_nobody_matches_never_refuses_the_post` |
| R24.9 | `api/tests/usenet/test_engine.py::test_a_known_poster_and_a_single_post_read_no_extra_overview` |
| R24.9 | `api/tests/usenet/test_nzb_writer.py::test_a_segment_without_overview_is_left_out` |
| R24.10 | `api/tests/usenet/test_engine.py::test_groups_are_searched_in_order_until_one_has_the_post` |
| R24.10 | `api/tests/usenet/test_engine.py::test_the_first_group_with_an_acceptable_post_ends_the_search` |
| R24.10 | `api/tests/usenet/test_engine.py::test_a_group_the_server_does_not_have_is_skipped_with_a_warning` |
| R24.10 | `api/tests/usenet/test_engine.py::test_only_unknown_groups_end_with_no_result` |
| R24.10 | `api/tests/usenet/test_capabilities.py::test_an_unknown_group_is_a_refusal_and_no_connection_leaks` |
| R24.10 | `api/tests/usenet/test_capabilities.py::test_an_empty_group_is_reported_without_testing_any_command` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_connection_is_reused_between_commands` |
| R24.11 | `api/tests/usenet/test_pool.py::test_the_pool_never_opens_more_connections_than_its_size` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_command_that_broke_its_connection_is_retried_on_another_one` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_command_that_keeps_failing_fails_the_search_after_its_retries` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_refused_command_is_not_retried_and_keeps_its_connection` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_server_limit_lowers_the_pool_size_instead_of_failing` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_server_that_accepts_no_connection_fails_the_search` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_cancelled_command_does_not_leave_its_connection_in_the_pool` |
| R24.11 | `api/tests/usenet/test_pool.py::test_closing_the_pool_closes_every_connection` |
| R24.11 | `api/tests/usenet/test_pool.py::test_an_unreachable_server_is_retried_then_fails` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_open_reads_the_greeting_and_authenticates` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_wrong_password_is_an_auth_error` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_502_greeting_is_a_limit_error` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_an_unreachable_server_is_a_transport_error` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_group_returns_the_article_range_and_remembers_the_selection` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_an_unknown_group_is_a_refusal_and_the_connection_stays_usable` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_plain_block_is_returned_up_to_its_terminator` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_range_without_articles_is_an_empty_block_not_an_error` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_compressed_block_is_read_with_the_terminator_inside_or_after` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_after_xfeature_the_plain_commands_answer_compressed` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_refused_command_leaves_the_connection_usable` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_corrupt_compressed_stream_closes_the_connection` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_reply_cut_short_closes_the_connection` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_command_the_server_never_answers_times_out_and_closes_the_connection` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_cancelled_command_closes_the_connection` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_closed_connection_refuses_further_commands` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_command_with_a_line_break_is_never_sent` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_session_lost_in_the_middle_is_a_transport_error` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_capabilities_are_the_upper_cased_labels` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_split_block_removes_dot_stuffing` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_large_plain_block_is_read_in_linear_time` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_the_tls_certificate_is_verified` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_reply_line_over_the_limit_is_refused` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_compressed_block_is_handed_to_the_sink_in_parts_and_not_kept` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_plain_block_is_handed_to_the_sink_and_not_kept` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_range_without_articles_never_calls_the_sink` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_scanner_keeps_only_the_unfinished_line_between_two_parts` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_line_longer_than_any_header_is_not_kept` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_scan_after_a_broken_reply_returns_each_header_once` |
| R24.11 | `api/tests/usenet/test_pool.py::test_a_request_can_be_limited_to_fewer_attempts_than_the_retries` |
| R24.11 | `api/tests/usenet/test_pool.py::test_more_attempts_than_the_retries_are_never_made` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_range_that_stalls_is_read_as_two_halves` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_range_is_tried_once_before_it_is_split` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_small_range_is_never_split_and_gets_all_its_retries` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_range_that_stalls_in_every_piece_fails_after_the_retries_of_the_smallest` |
| R24.11 | `api/tests/usenet/test_headers.py::test_the_overviews_of_a_range_that_stalls_are_read_in_halves` |
| R24.11 | `api/tests/usenet/test_headers.py::test_a_refused_command_is_never_split` |
| R24.11 | `api/tests/usenet/test_engine.py::test_a_request_the_server_stalls_on_is_read_in_halves_and_the_search_goes_on` |
| R24.11 | `api/tests/usenet/test_nntp_client.py::test_a_block_that_inflates_over_the_limit_is_refused` |
| R24.11 | `api/tests/usenet/test_engine.py::test_the_number_of_connections_is_the_setting` |
| R24.11 | `api/tests/usenet/test_engine.py::test_a_server_limit_of_connections_is_accepted` |
| R24.11 | `api/tests/usenet/test_engine.py::test_a_chunk_that_breaks_is_retried_and_the_search_goes_on` |
| R24.11 | `api/tests/usenet/test_engine.py::test_a_chunk_that_keeps_failing_fails_the_search` |
| R24.11 | `api/tests/usenet/test_engine.py::test_wrong_credentials_fail_the_search_without_echoing_them` |
| R24.11 | `api/tests/usenet/test_engine.py::test_an_unreachable_server_fails_the_search` |
| R24.11 | `api/tests/usenet/test_engine.py::test_every_connection_is_closed_at_the_end_of_the_run` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_the_nzb_passes_the_summary_and_reports_its_counters` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_the_head_carries_the_release_as_title_and_the_password_only_when_given` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_segments_are_sorted_by_number_and_files_by_file_number` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_a_file_has_the_poster_the_newest_date_and_the_subject_of_its_first_segment` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_message_ids_are_written_without_angle_brackets` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_untrusted_text_is_escaped_and_forbidden_characters_are_dropped` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_a_segment_without_overview_is_left_out` |
| R24.12 | `api/tests/usenet/test_nzb_writer.py::test_the_file_name_keeps_only_safe_characters` |
| R24.12 | `api/tests/usenet/test_engine.py::test_the_nzb_carries_the_release_and_the_reference_password` |
| R24.13 | `api/tests/usenet/test_engine.py::test_the_log_tells_the_commands_the_window_and_the_result` |
| R24.13 | `api/tests/usenet/test_engine.py::test_no_secret_reaches_the_log` |
| R24.13 | `api/tests/usenet/test_engine.py::test_a_post_outside_the_window_is_not_found` |
| R24.13 | `api/tests/usenet/test_engine.py::test_a_chunk_that_keeps_failing_fails_the_search` |
| R24.13 | `api/tests/usenet/test_engine.py::test_a_run_over_the_time_limit_ends_timeout` |
| R24.13 | `api/tests/usenet/test_engine.py::test_a_name_that_matches_nothing_reads_the_whole_window_then_gives_up` |
| R24.13 | `api/tests/usenet/test_engine.py::test_the_progress_log_does_not_grow_with_the_size_of_the_post` |
| R24.13 | `api/tests/usenet/test_wiring.py::test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client` |
| R24.13 | `api/tests/usenet/test_wiring.py::test_an_entry_whose_post_is_not_there_fails_with_nzb_not_found` |
| R24.13 | `api/tests/usenet/test_wiring.py::test_an_entry_with_refused_credentials_fails_with_search_failed` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_starts_with_the_arguments_of_the_run` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_a_day_only_run_logs_the_day_without_time` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_a_run_without_password_or_poster_writes_none` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_reference_password_value_never_reaches_the_log` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_a_password_inside_the_release_name_is_masked_in_the_title_line` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_usenet_host_and_credentials_are_not_in_the_arguments` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_each_group_is_announced_before_it_is_searched` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_ends_with_the_elapsed_time_of_a_found_post` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_search_done_line_tells_the_reading_rate` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_each_group_search_ends_with_the_duration_of_its_phases_and_its_cpu_time` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_timing_line_comes_after_the_result_of_the_group` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_ends_with_the_elapsed_time_when_nothing_is_found` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_ends_with_the_elapsed_time_when_the_search_fails` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_ends_with_the_elapsed_time_on_a_timeout` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_log_ends_with_the_elapsed_time_of_a_cancelled_run` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_header_and_the_elapsed_line_keep_the_log_short` |
| R24.13 | `api/tests/usenet/test_run_log.py::test_the_elapsed_time_is_written_in_seconds_then_minutes_then_hours` |
| R24.13 | `api/tests/usenet/test_command_races.py::test_the_race_line_gives_both_rates_and_the_winner` |
| R24.13 | `api/tests/usenet/test_command_races.py::test_a_gzip_command_is_told_from_the_same_plain_one_in_the_race_line` |
| R24.13 | `api/tests/usenet/test_command_races.py::test_the_progress_lines_give_the_size_of_the_requests` |
