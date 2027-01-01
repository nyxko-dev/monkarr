"""Versioned schema of `monkarr.db` (`PRAGMA user_version`).

`MIGRATIONS[n]` upgrades a database from version `n` to `n + 1`. Never edit a script that
shipped: append a new one. Each script runs in one transaction together with the version bump.
"""

# v1: settings and admin account (one row per settings field, secrets encrypted one by one),
# RSS feeds, and the queue (`rss_items`: feed items and manual entries) with its logs.
# - `rss_feeds.mapping`: JSON `{field: [source, ...]}`, NULL = default mapping.
# - `rss_items.hidden_at`: a finished entry removed from the queue view, kept until the purge.
# - `rss_items.download_*`: the NZBGet download followed by the server; `download_snapshot` is
#   the JSON of the last known progress (capped at 64 KiB by the writer), `download_gone_at` is
#   set when NZBGet no longer knows the NZB.
# - `queue_logs`: the redacted log lines of each attempt, deleted with their entry.
_V1 = """
CREATE TABLE app_meta (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL
);

CREATE TABLE app_settings (
    section    TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    is_secret  INTEGER NOT NULL DEFAULT 0 CHECK (is_secret IN (0, 1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (section, key)
);

CREATE TABLE admin_account (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    username            TEXT,
    argon2id_hash       TEXT NOT NULL,
    password_changed_at TEXT NOT NULL,
    created_at          TEXT NOT NULL
);

CREATE TABLE rss_feeds (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,
    url              TEXT NOT NULL,
    media_type       TEXT NOT NULL CHECK (media_type IN (
        'movie', 'tv', 'console', 'audio', 'pc', 'xxx', 'books', 'other')),
    newznab_category INTEGER NOT NULL,
    category_target  TEXT NOT NULL CHECK (category_target IN ('sonarr', 'radarr', 'none')),
    nzbget_category  TEXT,
    user_agent       TEXT,
    headers_enc      TEXT,
    use_byparr       INTEGER NOT NULL DEFAULT 0 CHECK (use_byparr IN (0, 1)),
    byparr_url       TEXT,
    enabled          INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    last_checked_at  TEXT,
    last_status      TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    mapping          TEXT
);
CREATE INDEX idx_rss_feeds_enabled ON rss_feeds (enabled);
CREATE INDEX idx_rss_feeds_newznab_category ON rss_feeds (newznab_category);

CREATE TABLE rss_items (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    feed_id        INTEGER REFERENCES rss_feeds (id) ON DELETE CASCADE,
    source         TEXT NOT NULL DEFAULT 'rss' CHECK (source IN ('rss', 'manual')),
    priority       INTEGER NOT NULL DEFAULT 0 CHECK (priority IN (0, 1)),
    guid           TEXT,
    dedup_key      TEXT NOT NULL,
    title          TEXT NOT NULL,
    release_name   TEXT NOT NULL,
    filename       TEXT,
    groups         TEXT NOT NULL DEFAULT '[]',
    password_enc   TEXT,
    language       TEXT,
    subtitles      TEXT,
    category_label TEXT,
    pub_date       TEXT,
    link           TEXT,
    raw_xml        TEXT,
    post_date      TEXT,
    post_timestamp INTEGER,
    category_target TEXT CHECK (category_target IN ('sonarr', 'radarr', 'none')),
    nzbget_category TEXT,
    status         TEXT NOT NULL DEFAULT 'indexed' CHECK (status IN (
        'indexed', 'queued', 'searching', 'sending', 'sent_to_nzbget', 'error', 'cancelled')),
    attempts       INTEGER NOT NULL DEFAULT 0,
    triggered_at   TEXT,
    started_at     TEXT,
    finished_at    TEXT,
    error_code     TEXT,
    error_message  TEXT,
    nzbget_id      INTEGER,
    run_id         TEXT,
    hidden_at      TEXT,
    download_phase      TEXT,
    download_snapshot   TEXT,
    download_checked_at TEXT,
    download_gone_at    TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    last_seen_at   TEXT NOT NULL,
    UNIQUE (feed_id, dedup_key),
    CHECK ((source = 'rss' AND feed_id IS NOT NULL) OR (source = 'manual' AND feed_id IS NULL))
);
CREATE INDEX idx_rss_items_status ON rss_items (status, priority, triggered_at);
CREATE INDEX idx_rss_items_pub_date ON rss_items (pub_date);

CREATE TABLE queue_logs (
    item_id  INTEGER NOT NULL REFERENCES rss_items (id) ON DELETE CASCADE,
    seq      INTEGER NOT NULL,
    attempt  INTEGER NOT NULL,
    at       TEXT NOT NULL,
    level    TEXT NOT NULL CHECK (level IN ('info', 'warning', 'error')),
    message  TEXT NOT NULL,
    PRIMARY KEY (item_id, seq)
);
"""

# v2: NZB files provided by the user (ADR 0018). Such an entry is a manual entry (`source =
# 'manual'`, no feed) that carries its NZB: it is never searched, only sent to NZBGet.
# - `rss_items.nzb_enc`: the NZB, zlib-compressed then encrypted with the secret key.
# - `rss_items.nzb_sha256`: SHA-256 (hex) of the NZB as provided, to flag a duplicate.
_V2 = """
ALTER TABLE rss_items ADD COLUMN nzb_enc TEXT;
ALTER TABLE rss_items ADD COLUMN nzb_sha256 TEXT;
CREATE INDEX idx_rss_items_nzb_sha256 ON rss_items (nzb_sha256);
"""

# v3: forced re-download of an NZB that NZBGet's duplicate check deleted (ADR 0019).
# - `rss_items.download_final_status`: NZBGet's history status of the download (`DELETED/COPY`...),
#   filled for the entries already followed from their stored snapshot.
# - `rss_items.force_duplicate`: 1 = the next send disables NZBGet's duplicate check (`FORCE`).
_V3 = """
ALTER TABLE rss_items ADD COLUMN download_final_status TEXT;
ALTER TABLE rss_items ADD COLUMN force_duplicate INTEGER NOT NULL DEFAULT 0
    CHECK (force_duplicate IN (0, 1));
UPDATE rss_items SET download_final_status = json_extract(download_snapshot, '$.final_status')
    WHERE download_snapshot IS NOT NULL AND json_valid(download_snapshot);
"""

# v4: nzb-monkey-go v0.4.0 replaces `forward_hours = 0` by 12 (nzbdirectsearch.go:59), so the
# "hours after" margins start at 1 (R4.10): a 0 already saved becomes 1, the closest window.
_V4 = """
UPDATE app_settings SET value = '1'
    WHERE section = 'search_window'
    AND key IN ('timestamp_hours_forward', 'day_hours_forward')
    AND value = '0';
"""

# v5: `rss_items.sending_at`: when the NZB is ready and its send to NZBGet starts (after the
# search; right after the claim for an NZB file entry), shown as the second time of the queue.
_V5 = """
ALTER TABLE rss_items ADD COLUMN sending_at TEXT;
"""

# v6: one Byparr URL for every feed, in Settings > Byparr (`app_settings` byparr.url): it is taken
# from the first feed that used Byparr (else the first one that had a URL), unless one is already
# set, and `rss_feeds.byparr_url` is dropped (each feed keeps `use_byparr`). `rss_items.size`: the
# file size in bytes read through the `size` mapping field (NULL = unknown, not advertised). The
# check dates are forgotten so the next refresh reads every feed again and stores the sizes.
_V6 = """
INSERT INTO app_settings (section, key, value, is_secret, updated_at)
    SELECT 'byparr', 'url', json_quote(url), 0, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    FROM (SELECT byparr_url AS url FROM rss_feeds WHERE byparr_url IS NOT NULL
          ORDER BY use_byparr DESC, id LIMIT 1)
    WHERE true
    ON CONFLICT (section, key) DO NOTHING;
ALTER TABLE rss_feeds DROP COLUMN byparr_url;
ALTER TABLE rss_items ADD COLUMN size INTEGER;
UPDATE rss_feeds SET last_checked_at = NULL;
"""

MIGRATIONS: tuple[str, ...] = (_V1, _V2, _V3, _V4, _V5, _V6)
SCHEMA_VERSION = len(MIGRATIONS)
