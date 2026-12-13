/** Settings > Indexer form (ADR 0012): public URL, RSS cache duration and the Newznab URL to give Prowlarr. */
import type { IndexerSettings } from "@/lib/api/types";
import { isHttpUrl } from "@/lib/rss/form";
import { charLength, hasControlChars, MAX_FIELD_LENGTH } from "@/lib/validation";

export const MIN_CACHE_SECONDS = 30;
export const MAX_CACHE_SECONDS = 86_400;
export const DEFAULT_CACHE_SECONDS = 300;

export type IndexerIssue =
  | "required"
  | "too_long"
  | "control_chars"
  | "invalid_url"
  | "invalid_cache_seconds";

export interface IndexerFormValues {
  publicUrl: string;
  cacheSeconds: string;
}

export function indexerFormFrom(settings: IndexerSettings): IndexerFormValues {
  return { publicUrl: settings.public_url ?? "", cacheSeconds: String(settings.rss_cache_seconds) };
}

export function parseCacheSeconds(text: string): number | null {
  if (!/^\d{1,6}$/.test(text.trim())) return null;
  const value = Number.parseInt(text, 10);
  return value >= MIN_CACHE_SECONDS && value <= MAX_CACHE_SECONDS ? value : null;
}

export function validateIndexer(values: IndexerFormValues): Partial<Record<keyof IndexerFormValues, IndexerIssue>> {
  const errors: Partial<Record<keyof IndexerFormValues, IndexerIssue>> = {};
  const url = values.publicUrl.trim();
  if (url !== "") {
    if (charLength(url) > MAX_FIELD_LENGTH) errors.publicUrl = "too_long";
    else if (hasControlChars(url)) errors.publicUrl = "control_chars";
    else if (!isHttpUrl(url)) errors.publicUrl = "invalid_url";
  }
  if (parseCacheSeconds(values.cacheSeconds) === null) errors.cacheSeconds = "invalid_cache_seconds";
  return errors;
}

/** Only the changed fields are sent (partial update); a blank public URL clears it. */
export function buildIndexerUpdate(values: IndexerFormValues, saved: IndexerSettings): Partial<IndexerSettings> {
  const update: Partial<IndexerSettings> = {};
  const url = values.publicUrl.trim() === "" ? null : values.publicUrl.trim().replace(/\/+$/, "");
  if (url !== saved.public_url) update.public_url = url;
  const seconds = parseCacheSeconds(values.cacheSeconds);
  if (seconds !== null && seconds !== saved.rss_cache_seconds) update.rss_cache_seconds = seconds;
  return update;
}

/** URL to paste in Prowlarr: the public URL when set, else the address the browser uses. */
export function newznabUrl(publicUrl: string | null, origin: string): string {
  return `${(publicUrl ?? origin).replace(/\/+$/, "")}/newznab`;
}
