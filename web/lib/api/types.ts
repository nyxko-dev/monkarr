/** Types of the Monkarr HTTP API (mirror of api/app/api_models.py, schemas.py, settings_models.py). */

export type CategoryTarget = "sonarr" | "radarr" | "none";

export type ParseWarning =
  | "nzblnk_invalid"
  | "groups_partially_invalid"
  | "post_age_invalid"
  | "post_date_invalid"
  | "post_date_in_future"
  | "post_time_from_age"
  | "category_unresolved"
  | "field_invalid"
  | "subject_ambiguous_characters"
  | "field_emptied_by_exclusions"
  | "password_from_nzblnk"
  | "nzblnk_password_invalid"
  | "password_from_label"
  | "password_label_invalid";

/** Fields of the parse the exclusions can leave empty (ADR 0016). */
export type EmptiedField = "subject" | "title" | "display_title" | "groups" | "category_label";

export interface ParsedFields {
  subject: string | null;
  title: string | null;
  groups: string[];
  poster: string | null;
  post_age: string | null;
  post_date: string | null;
  /** Absolute instant (Unix seconds, UTC) deduced from the post age or an NZBLNK timestamp. */
  post_timestamp: number | null;
  /** `HH:MM` wall-clock time from a forum date label, to be read in the browser zone. */
  post_time: string | null;
  category_label: string | null;
  category_target: CategoryTarget | null;
  display_title: string | null;
  languages: string | null;
  source: "nzblnk" | "labels" | "none";
  warnings: ParseWarning[];
  /** Fields left empty because the exclusions removed their whole value. */
  emptied_fields?: EmptiedField[];
}

export interface ParseResponse {
  fields: ParsedFields;
  ocr_text: string | null;
  /**
   * Reference password found by the server: the `p` of an NZBLNK in pasted text (ADR 0017), else
   * the value of the forum password label, for text and screenshots (ADR 0017); null or absent
   * otherwise. Never logged.
   */
  reference_password?: string | null;
}

/** GET /api/about: version and author, read from pyproject.toml ("dev" outside CI). */
export interface AboutInfo {
  version: string;
  /** Author(s) from pyproject.toml; null when none is declared (ADR 0009). */
  author: string | null;
}

export interface SessionInfo {
  authenticated: boolean;
  username: string | null;
  csrf_token: string | null;
}

/** Search fields of a launch. */
export interface RunRequestBody {
  subject: string;
  groups: string[];
  /** Optional: omitted when the post has no password. */
  reference_password?: string;
  title: string;
  /** Optional: author of the post, a tie-breaker of the search (R1.7). */
  poster?: string;
  post_date: string;
  /** Optional: Unix seconds (UTC) of the post; omitted when no time is known. */
  post_timestamp?: number;
  category_target: CategoryTarget;
  category_label: string | null;
}

/** Body of POST /api/queue (ADR 0013): the search fields plus the priority switch. */
export interface QueueRequestBody extends RunRequestBody {
  /** "Jump the queue": processed right after the entry in progress. */
  priority: boolean;
}

/** Warnings of an NZB file inspection (ADR 0018). */
export type NzbWarning =
  | "nzb_password_from_meta"
  | "nzb_password_from_filename"
  | "nzb_password_invalid"
  | "nzb_category_guessed"
  | "nzb_duplicate";

/** Where the prefilled category of an NZB comes from (ADR 0018). */
export type NzbTargetSource = "meta" | "guess" | "none";

export interface NzbSummary {
  file_count: number;
  total_bytes: number;
  segment_count: number;
  groups: string[];
  posters: string[];
  /** ISO instant of the oldest post, null when the NZB has no date. */
  posted_at: string | null;
  has_par2: boolean;
}

/** The same NZB is already in the queue or its history. */
export interface NzbDuplicate {
  item_id: number;
  status: QueueStatus;
  triggered_at: string | null;
  /** False when the entry was removed from the queue view (nothing to link to). */
  visible: boolean;
}

/** POST /api/nzb/inspect: the fields Monkarr prefills from an NZB file; nothing is stored. */
export interface NzbInspection {
  filename: string | null;
  release: string;
  /** From the NZB itself, else from a `{{password}}` file name; never logged. */
  reference_password: string | null;
  category_label: string | null;
  category_target: CategoryTarget;
  target_source: NzbTargetSource;
  client_category: string | null;
  summary: NzbSummary;
  warnings: NzbWarning[];
  duplicate: NzbDuplicate | null;
}

/** Body of POST /api/queue/nzb: the NZB (base64) and the checked fields. */
export interface NzbQueueRequestBody {
  nzb: string;
  filename: string | null;
  title: string;
  reference_password?: string;
  category_target: CategoryTarget;
  category_label: string | null;
  priority: boolean;
}

export type LogLevel = "info" | "warning" | "error";

export interface CategoryRule {
  pattern: string;
  target: CategoryTarget;
  client_category: string | null;
}

export interface PublicUsenetSettings {
  host: string | null;
  port: number;
  ssl: boolean;
  username: string | null;
  password: { configured: boolean };
  connections: number;
}

export interface PublicNzbgetSettings {
  host: string;
  port: number;
  ssl: boolean;
  username: string | null;
  password: { configured: boolean };
  api_profile: NzbgetApiProfile;
}

/** The download clients Monkarr can send NZBs to; one is active at a time (ADR 0021). */
export type ClientKind = "nzbget" | "sabnzbd";

/** API profiles, one per major version of a client (ADR 0023). */
export type NzbgetProfileId = "nzbget-26";
export type SabnzbdProfileId = "sabnzbd-5";
export type ProfileId = NzbgetProfileId | SabnzbdProfileId;
/** `auto`: the profile follows the version the client reports. */
export type NzbgetApiProfile = "auto" | NzbgetProfileId;
export type SabnzbdApiProfile = "auto" | SabnzbdProfileId;
export type ApiProfileChoice = NzbgetApiProfile | SabnzbdApiProfile;
/** How the profile of a test result was chosen (see api/app/client_profiles.py). */
export type VersionStatus = "tested" | "untested" | "unknown_major" | "undetected" | "forced" | "forced_mismatch";

/** Product names of the clients: never translated. */
export const CLIENT_LABELS: Record<ClientKind, string> = { nzbget: "NZBGet", sabnzbd: "SABnzbd" };

export interface DownloadClientSettings {
  active: ClientKind;
}

export interface PublicSabnzbdSettings {
  host: string;
  port: number;
  ssl: boolean;
  /** Empty, or a path such as `/sabnzbd`: the API answers at `{url_base}/api`. */
  url_base: string;
  api_key: { configured: boolean };
  api_profile: SabnzbdApiProfile;
}

export interface CategorySettings {
  sonarr_category: string;
  radarr_category: string;
  rules: CategoryRule[];
}

/** Margins (hours) of the direct search window, one pair per `--date` kind (R4.9). */
export interface SearchWindowSettings {
  timestamp_hours_back: number;
  timestamp_hours_forward: number;
  day_hours_back: number;
  day_hours_forward: number;
  /** Seconds the Usenet overview requests wait for the server (R4.11). */
  overview_timeout: number;
  overview_retries: number;
  /** The post time typed on the New download page is UTC by default (R4.9). */
  post_time_utc: boolean;
}

export interface PublicSettings {
  usenet: PublicUsenetSettings;
  download_client: DownloadClientSettings;
  nzbget: PublicNzbgetSettings;
  sabnzbd: PublicSabnzbdSettings;
  categories: CategorySettings;
  search_window: SearchWindowSettings;
  indexer: IndexerSettings;
  queue: QueueSettings;
  byparr: ByparrSettings;
  labels: LabelSettings;
  exclusions: ExclusionSettings;
}

/** Fields of the forum text that have label aliases (ADR 0017), in the server's order. */
export type LabelFieldName =
  | "titre"
  | "release"
  | "subject"
  | "category"
  | "languages"
  | "poster"
  | "post_age"
  | "post_date"
  | "groups"
  | "password";

/** Settings section `labels` (ADR 0017): forum labels recognised per field, and ignored labels. */
export interface LabelSettings {
  fields: Record<LabelFieldName, string[]>;
  ignored: string[];
}

export interface ExclusionEntry {
  pattern: string;
  /** True: a regular expression; false: an exact text. Case is ignored either way. */
  regex: boolean;
}

/** Settings section `exclusions` (ADR 0016): ordered list removed from the parsed values. */
export interface ExclusionSettings {
  entries: ExclusionEntry[];
}

/** POST /api/settings/parsing/preview: unsaved values to try on a pasted text (absent: saved). */
export interface ParsingPreviewBody {
  text: string;
  labels?: LabelSettings;
  exclusions?: ExclusionSettings;
}

/** Settings section `queue` (ADR 0013): how long finished entries are kept with their logs. */
export interface QueueSettings {
  /** 1 to 365 days (default 30). */
  history_days: number;
}

/** Settings section `byparr`: the one Byparr URL used by every feed that turns Byparr on. */
export interface ByparrSettings {
  url: string | null;
  /** How long Byparr may take to open a page (`maxTimeout`), 10 to 300 s, default 60. */
  timeout_seconds: number;
}

/** Settings section `indexer` (ADR 0012): the Newznab API key is never returned, only its state. */
export interface IndexerSettings {
  api_key_configured: boolean;
  public_url: string | null;
  /** Seconds a feed stays cached before a Newznab search refreshes it (30 to 86400). */
  rss_cache_seconds: number;
}

/** Update of a section holding a secret: `password` replaces, `clear_password` removes. */
export interface UsenetUpdate {
  host: string | null;
  port: number;
  ssl: boolean;
  username: string | null;
  connections: number;
  password?: string;
  clear_password?: boolean;
}

export interface NzbgetUpdate {
  host: string;
  port: number;
  ssl: boolean;
  username: string | null;
  password?: string;
  clear_password?: boolean;
  api_profile?: NzbgetApiProfile;
}

/** Write-only `api_key`: omitted keeps it, a value replaces it, `clear_api_key` removes it. */
export interface SabnzbdUpdate {
  host: string;
  port: number;
  ssl: boolean;
  url_base: string;
  api_key?: string;
  clear_api_key?: boolean;
  api_profile?: SabnzbdApiProfile;
}

export interface SettingsUpdate {
  usenet?: UsenetUpdate;
  download_client?: DownloadClientSettings;
  nzbget?: NzbgetUpdate;
  sabnzbd?: SabnzbdUpdate;
  categories?: CategorySettings;
  search_window?: Partial<SearchWindowSettings>;
  indexer?: Partial<IndexerSettings>;
  queue?: Partial<QueueSettings>;
  /** `url: null` clears it. */
  byparr?: Partial<ByparrSettings>;
  /** Both sections replace the saved one as a whole. */
  labels?: LabelSettings;
  exclusions?: ExclusionSettings;
}

/** POST /api/settings/indexer/api-key: the new key, shown once. */
export interface NewApiKey {
  api_key: string;
}

export type ConnectionDiagnostic =
  | "ok"
  | "not_configured"
  | "timeout"
  | "connection_refused"
  | "host_unreachable"
  | "tls_certificate"
  | "tls_error"
  | "connection_closed"
  | "unexpected_greeting"
  | "too_many_connections"
  | "auth_failed"
  | "protocol_error"
  | "http_error"
  | "invalid_response"
  | "challenge_failed";

export interface ConnectionTestResult {
  ok: boolean;
  diagnostic_code: ConnectionDiagnostic;
  message: string;
  version?: string | null;
  /** NZBGet and SABnzbd: the API profile the version resolves to, and how (ADR 0023). */
  api_profile?: ProfileId | null;
  version_status?: VersionStatus | null;
}

export interface PasswordChangeBody {
  current_password: string;
  new_password: string;
  confirm_password: string;
}

/** One item of the `details` array of a 422 (location, type and message only). */
export interface ValidationDetail {
  loc: (string | number)[];
  type: string;
  msg: string;
}

export type DownloadPhase =
  | "queued"
  | "downloading"
  | "paused"
  | "post_processing"
  | "completed"
  | "warning"
  | "failed"
  | "deleted"
  | "unknown";

/** Phases after which the download client will not change anything any more: polling stops. */
export const TERMINAL_DOWNLOAD_PHASES: readonly DownloadPhase[] = ["completed", "warning", "failed", "deleted"];

export interface DownloadMessage {
  /** `info`: a SABnzbd post-processing stage line (ADR 0021). */
  kind: "info" | "warning" | "error";
  /** ISO UTC. */
  time: string;
  text: string;
}

/** GET /api/queue/{id}/download: live state of the NZB sent for a queue entry, in its client. */
export interface DownloadProgress {
  /** The client that has the NZB (ADR 0021). */
  client: ClientKind;
  /** The client's id of the NZB: NZBGet's NZBID as text, SABnzbd's `nzo_id`. */
  download_id: string;
  phase: DownloadPhase;
  client_status: string | null;
  total_bytes: number | null;
  downloaded_bytes: number | null;
  remaining_bytes: number | null;
  percent: number | null;
  download_rate_bps: number | null;
  eta_seconds: number | null;
  health_permille: number | null;
  /** Post-processing stage: NZBGet "UNPACKING", "REPAIRING"...; SABnzbd "Extracting", "Repairing"... */
  post_stage: string | null;
  post_stage_progress_permille: number | null;
  post_info: string | null;
  /** Final status: NZBGet "SUCCESS/ALL", "WARNING/PASSWORD", "FAILURE/UNPACK"...; SABnzbd "Completed", "Failed". */
  final_status: string | null;
  messages: DownloadMessage[];
  /** ISO UTC. */
  checked_at: string;
  /** ADR 0014: true when the client no longer knows the NZB and this is the last stored snapshot. */
  saved?: boolean;
}

// --- RSS feeds and queue (ADR 0012) ----------------------------------------------------------

export type MediaType = "movie" | "tv" | "console" | "audio" | "pc" | "xxx" | "books" | "other";

/** Mapping fields of an RSS item, in display order (ADR 0015). */
export const MAPPING_FIELDS = [
  "subject",
  "release",
  "groups",
  "password",
  "pub_date",
  "title",
  "guid",
  "link",
  "category",
  "language",
  "subtitles",
  "size",
  "poster",
] as const;
export type MappingField = (typeof MAPPING_FIELDS)[number];

/** Ordered sources (element or attribute names) tried for each field. */
export type FeedMapping = Record<MappingField, string[]>;

export interface FeedHeader {
  name: string;
  /** The value itself is never returned. */
  configured: true;
}

export interface FeedStatus {
  ok: boolean;
  http_status: number | null;
  item_count: number | null;
  error_code: string | null;
  message: string | null;
}

/** Entries of a feed stored in the database, by stage of the queue. */
export interface FeedItemStats {
  total: number;
  /** Read from the feed, never grabbed. */
  indexed: number;
  /** Grabbed, waiting or in progress (queued, searching, sending). */
  active: number;
  /** Sent to the download client. */
  sent: number;
  /** In error or cancelled. */
  failed: number;
}

export interface Feed {
  id: number;
  name: string;
  url: string;
  media_type: MediaType;
  newznab_category: number;
  category_target: CategoryTarget;
  client_category: string | null;
  user_agent: string | null;
  headers: FeedHeader[];
  /** Fetch through Byparr; its URL is the one of Settings > Byparr. */
  use_byparr: boolean;
  enabled: boolean;
  /** Effective mapping: always the 11 keys (ADR 0015). */
  mapping: FeedMapping;
  /** Days its entries are kept (indexed items not seen, finished entries); 0 = for ever (R18.4). */
  retention_days: number;
  /** ISO UTC. */
  last_checked_at: string | null;
  last_status: FeedStatus | null;
  item_stats: FeedItemStats;
  created_at: string;
  updated_at: string;
}

/** Writable fields; `headers[name]` is the new value, or `null` to keep the stored one (absent = removed). */
export interface FeedWrite {
  name: string;
  url: string;
  media_type: MediaType;
  newznab_category: number;
  category_target: CategoryTarget;
  client_category: string | null;
  user_agent: string | null;
  headers: Record<string, string | null>;
  use_byparr: boolean;
  enabled: boolean;
  /** The UI always sends the full mapping. */
  mapping?: FeedMapping;
  retention_days?: number;
}

export interface FeedTestBody extends FeedWrite {
  /** Edited feed: lets the server reuse its stored header values. */
  feed_id?: number;
}

export interface FeedTestItem {
  release_name: string;
  filename: string;
  groups: string[];
  password_set: boolean;
  pub_date: string | null;
  category_label: string | null;
  /** Mapped value per field; the password is only `true` / `false`, groups are a list, the size is bytes. */
  fields: Partial<Record<MappingField, string | string[] | boolean | number | null>>;
  /** Source of the mapping that produced each value, `null` when none did. */
  matched: Partial<Record<MappingField, string | null>>;
  /** Required fields with no value for this item. */
  missing: MappingField[];
}

export interface FeedTestResult {
  ok: boolean;
  http_status: number | null;
  error_code: string | null;
  message: string | null;
  byparr_used: boolean;
  item_count: number;
  items: FeedTestItem[];
  /** Candidate sources seen in the first items of the feed. */
  available_sources: string[];
}

export type QueueStatus = "queued" | "searching" | "sending" | "sent_to_client" | "error" | "cancelled";

/** Where a queue entry comes from: a forum RSS feed, a manual search (ADR 0013) or an NZB file
 * provided by the user (ADR 0018). */
export type QueueSource = "rss" | "manual" | "nzb";

export interface QueueItem {
  id: number;
  source: QueueSource;
  /** "Jump the queue": processed before the other waiting entries. */
  priority: boolean;
  /** Null for a manual entry. */
  feed_id: number | null;
  feed_name: string | null;
  release_name: string;
  filename: string;
  groups: string[];
  pub_date: string | null;
  /** Post day `DD.MM.YYYY` of a manual entry (null for an RSS one). */
  post_date: string | null;
  category_label: string | null;
  category_target: CategoryTarget;
  client_category: string | null;
  status: QueueStatus;
  triggered_at: string | null;
  started_at: string | null;
  /** When the NZB was ready and its send to the download client started (after the search). */
  sending_at: string | null;
  finished_at: string | null;
  attempts: number;
  error_code: string | null;
  error_message: string | null;
  /** ADR 0021: the client that accepted the NZB, null until sent. */
  download_client: ClientKind | null;
  download_id: string | null;
  /** ADR 0014: last phase followed by the server in the entry's client (null while none is known). */
  download_phase: DownloadPhase | null;
  /** ADR 0014: the client no longer knows the NZB (the last phase and snapshot are kept). */
  download_gone: boolean;
  /** ADR 0019/0021: the client's final status (e.g. NZBGet "DELETED/COPY"), null before it is final. */
  download_final_status: string | null;
  run_id: string | null;
  /** Number of log lines kept for the entry (all attempts). */
  log_lines: number;
}

/** POST /api/queue/clear (ADR 0014): number of finished entries hidden. */
export interface QueueClearResult {
  removed: number;
}

export interface QueueList {
  items: QueueItem[];
}

/** One redacted line of the search log of an entry. */
export interface QueueLogLine {
  seq: number;
  /** ISO UTC. */
  at: string;
  level: LogLevel;
  message: string;
}

/** GET /api/queue/{id}/logs?after=<seq> */
export interface QueueLogs {
  lines: QueueLogLine[];
  /** Current attempt number. */
  attempt: number;
  /** The entry is not queued, searching or sending any more: nothing more will be added. */
  done: boolean;
}
