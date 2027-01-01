/**
 * RSS feed form: state, defaults per media type, validation and request building, with the
 * write-only semantics of stored header values (ADR 0012). The server stays the authority.
 */
import type { CategoryTarget, Feed, FeedTestBody, FeedWrite, MediaType } from "@/lib/api/types";
import {
  defaultMappingText,
  mappingToText,
  textToMapping,
  validateMapping,
  type MappingErrors,
  type MappingIssue,
  type MappingText,
} from "@/lib/rss/mapping";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { charLength, hasControlChars, MAX_FIELD_LENGTH } from "@/lib/validation";

/** Movies and TV series first (the Radarr / Sonarr feeds), then the other Newznab standard types. */
export const MEDIA_TYPES: readonly MediaType[] = ["movie", "tv", "console", "audio", "pc", "xxx", "books", "other"];
/** Label of each media type, in the form and the feeds table. */
export const MEDIA_LABELS: Record<MediaType, PlainMessageKey> = {
  movie: "feeds.media.movie",
  tv: "feeds.media.tv",
  console: "feeds.media.console",
  audio: "feeds.media.audio",
  pc: "feeds.media.pc",
  xxx: "feeds.media.xxx",
  books: "feeds.media.books",
  other: "feeds.media.other",
};
export const MAX_HEADERS = 20;
export const MAX_CATEGORY = 99_999;

/** Newznab category and download target applied when the media type changes (still editable). */
export const MEDIA_DEFAULTS: Record<MediaType, { category: number; target: CategoryTarget }> = {
  movie: { category: 2000, target: "radarr" },
  tv: { category: 5000, target: "sonarr" },
  console: { category: 1000, target: "none" },
  audio: { category: 3000, target: "none" },
  pc: { category: 4000, target: "none" },
  xxx: { category: 6000, target: "none" },
  books: { category: 7000, target: "none" },
  other: { category: 8000, target: "none" },

};

export type FeedIssue =
  | "required"
  | "too_long"
  | "control_chars"
  | "invalid_url"
  | "invalid_category"
  | "invalid_header_name"
  | "duplicate_header"
  | "header_value_required"
  | "too_many_headers"
  | "invalid_retention_days"
  | MappingIssue;

export const DEFAULT_RETENTION_DAYS = 30;
export const MAX_RETENTION_DAYS = 365;

/** One row of the custom headers editor. */
export interface HeaderRow {
  /** Stable React key (never the name, which can be edited on a new row). */
  key: string;
  name: string;
  /** The server holds a value for this name: it is write-only and never shown. */
  stored: boolean;
  /** Typed value: empty keeps the stored one, otherwise replaces it (always required on a new row). */
  value: string;
  /** Explicit "remove this header" action (stored rows only; new rows are simply deleted). */
  removed: boolean;
}

export interface FeedFormValues {
  name: string;
  url: string;
  mediaType: MediaType;
  category: string;
  target: CategoryTarget;
  nzbgetCategory: string;
  userAgent: string;
  headers: HeaderRow[];
  useByparr: boolean;
  enabled: boolean;
  /** Days the feed keeps its entries, as typed; "0" = for ever (R18.4). */
  retentionDays: string;
  /** Typed comma-separated sources per mapping field (ADR 0015). */
  mapping: MappingText;
}

let rowCounter = 0;
export function newHeaderKey(): string {
  rowCounter += 1;
  return `h${rowCounter}`;
}

export function newHeaderRow(): HeaderRow {
  return { key: newHeaderKey(), name: "", stored: false, value: "", removed: false };
}

export function emptyFeedForm(): FeedFormValues {
  const defaults = MEDIA_DEFAULTS.tv;
  return {
    name: "",
    url: "",
    mediaType: "tv",
    category: String(defaults.category),
    target: defaults.target,
    nzbgetCategory: "",
    userAgent: "",
    headers: [],
    useByparr: false,
    enabled: true,
    retentionDays: String(DEFAULT_RETENTION_DAYS),
    mapping: defaultMappingText(),
  };
}

export function feedFormFrom(feed: Feed): FeedFormValues {
  return {
    name: feed.name,
    url: feed.url,
    mediaType: feed.media_type,
    category: String(feed.newznab_category),
    target: feed.category_target,
    nzbgetCategory: feed.client_category ?? "",
    userAgent: feed.user_agent ?? "",
    headers: feed.headers.map((header) => ({
      key: newHeaderKey(),
      name: header.name,
      stored: true,
      value: "",
      removed: false,
    })),
    useByparr: feed.use_byparr,
    enabled: feed.enabled,
    retentionDays: String(feed.retention_days),
    mapping: mappingToText(feed.mapping),
  };
}

/** Changing the media type resets the category and the target to its defaults; both stay editable. */
export function withMediaType(values: FeedFormValues, mediaType: MediaType): FeedFormValues {
  const defaults = MEDIA_DEFAULTS[mediaType];
  return { ...values, mediaType, category: String(defaults.category), target: defaults.target };
}

export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname !== "";
  } catch {
    return false;
  }
}

// RFC 9110 token: what an HTTP header name may contain.
const HEADER_NAME_RE = /^[A-Za-z0-9!#$%&'*+.^_`|~-]+$/;

export type FeedField =
  | "name"
  | "url"
  | "category"
  | "nzbgetCategory"
  | "userAgent"
  | "retentionDays";

export interface FeedErrors {
  fields: Partial<Record<FeedField, FeedIssue>>;
  /** Issue per header row key: on the name or on the value. */
  headers: Record<string, { name?: FeedIssue; value?: FeedIssue }>;
  /** Too many headers (not attached to one row). */
  headerCount?: FeedIssue;
  /** Mapping issues by field (key absent when the mapping is valid). */
  mapping?: MappingErrors;
}

function textIssue(value: string, required: boolean): FeedIssue | null {
  const trimmed = value.trim();
  if (required && trimmed === "") return "required";
  if (charLength(trimmed) > MAX_FIELD_LENGTH) return "too_long";
  if (hasControlChars(trimmed)) return "control_chars";
  return null;
}

export function parseCategory(text: string): number | null {
  if (!/^\d{1,5}$/.test(text.trim())) return null;
  const value = Number.parseInt(text, 10);
  return value >= 1 && value <= MAX_CATEGORY ? value : null;
}

/** A whole number of days from 0 (for ever) to 365, or null. */
export function parseRetentionDays(text: string): number | null {
  if (!/^\d{1,3}$/.test(text.trim())) return null;
  const value = Number.parseInt(text, 10);
  return value <= MAX_RETENTION_DAYS ? value : null;
}

/** Rows that will be sent (a removed stored row is simply absent from the request). */
export function keptHeaders(values: FeedFormValues): HeaderRow[] {
  return values.headers.filter((row) => !row.removed);
}

export function validateFeed(values: FeedFormValues): FeedErrors {
  const fields: FeedErrors["fields"] = {};
  const set = (field: FeedField, issue: FeedIssue | null) => {
    if (issue) fields[field] = issue;
  };
  set("name", textIssue(values.name, true));
  const url = values.url.trim();
  set("url", textIssue(values.url, true) ?? (isHttpUrl(url) ? null : "invalid_url"));
  if (parseCategory(values.category) === null) fields.category = "invalid_category";
  set("nzbgetCategory", textIssue(values.nzbgetCategory, false));
  set("userAgent", textIssue(values.userAgent, false));
  if (parseRetentionDays(values.retentionDays) === null) fields.retentionDays = "invalid_retention_days";

  const headers: FeedErrors["headers"] = {};
  const kept = keptHeaders(values);
  const seen = new Set<string>();
  for (const row of kept) {
    const name = row.name.trim();
    const issues: { name?: FeedIssue; value?: FeedIssue } = {};
    if (name === "") issues.name = "required";
    else if (!HEADER_NAME_RE.test(name)) issues.name = "invalid_header_name";
    else if (seen.has(name.toLowerCase())) issues.name = "duplicate_header";
    seen.add(name.toLowerCase());
    if (!row.stored && row.value === "") issues.value = "header_value_required";
    else if (hasControlChars(row.value)) issues.value = "control_chars";
    if (issues.name || issues.value) headers[row.key] = issues;
  }
  const mapping = validateMapping(values.mapping);
  return {
    fields,
    headers,
    ...(kept.length > MAX_HEADERS ? { headerCount: "too_many_headers" as const } : {}),
    ...(Object.keys(mapping).length > 0 ? { mapping } : {}),
  };
}

export function hasFeedErrors(errors: FeedErrors): boolean {
  return (
    Object.keys(errors.fields).length > 0 ||
    Object.keys(errors.headers).length > 0 ||
    errors.headerCount !== undefined ||
    errors.mapping !== undefined
  );
}

/** `FeedWrite` body: stored headers left empty are `null` (keep), typed ones carry the new value. */
export function buildFeedWrite(values: FeedFormValues): FeedWrite {
  const headers: Record<string, string | null> = {};
  for (const row of keptHeaders(values)) {
    headers[row.name.trim()] = row.value === "" ? null : row.value;
  }
  return {
    name: values.name.trim(),
    url: values.url.trim(),
    media_type: values.mediaType,
    newznab_category: parseCategory(values.category) ?? 0,
    category_target: values.target,
    client_category: values.nzbgetCategory.trim() === "" ? null : values.nzbgetCategory.trim(),
    user_agent: values.userAgent.trim() === "" ? null : values.userAgent.trim(),
    headers,
    use_byparr: values.useByparr,
    enabled: values.enabled,
    mapping: textToMapping(values.mapping),
    retention_days: parseRetentionDays(values.retentionDays) ?? DEFAULT_RETENTION_DAYS,
  };
}

/** Body of the test route: the form as typed, plus the edited feed id to reuse stored secrets. */
export function buildFeedTest(values: FeedFormValues, feedId: number | null): FeedTestBody {
  const body: FeedTestBody = buildFeedWrite(values);
  if (feedId !== null) body.feed_id = feedId;
  return body;
}
