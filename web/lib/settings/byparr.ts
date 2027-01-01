/** Settings > Byparr form: the one Byparr URL used by every feed that turns Byparr on, and how
 * long Byparr may take to open a page (R14.8). */
import type { ByparrSettings } from "@/lib/api/types";
import { hasControlChars } from "@/lib/validation";
import { isHttpUrl } from "@/lib/rss/form";

/** The official Byparr project, linked from the Byparr tab. */
export const BYPARR_REPO_URL = "https://github.com/ThePhaseless/Byparr";

export const MIN_BYPARR_TIMEOUT_SECONDS = 10;
export const MAX_BYPARR_TIMEOUT_SECONDS = 300;

export type ByparrSettingsIssue = "invalid_url" | "control_chars" | "invalid_byparr_timeout";

export interface ByparrFormValues {
  url: string;
  timeoutSeconds: string;
}

export function byparrFormFrom(settings: ByparrSettings): ByparrFormValues {
  return { url: settings.url ?? "", timeoutSeconds: String(settings.timeout_seconds) };
}

/** A whole number of seconds from 10 to 300, or null. */
export function parseByparrTimeout(text: string): number | null {
  if (!/^\d{1,4}$/.test(text.trim())) return null;
  const value = Number.parseInt(text, 10);
  return value >= MIN_BYPARR_TIMEOUT_SECONDS && value <= MAX_BYPARR_TIMEOUT_SECONDS ? value : null;
}

/** An http(s) URL without credentials, or empty (Byparr not set). */
function urlIssue(text: string): ByparrSettingsIssue | null {
  const url = text.trim();
  if (url === "") return null;
  if (hasControlChars(url)) return "control_chars";
  if (!isHttpUrl(url)) return "invalid_url";
  const parsed = new URL(url);
  if (parsed.username !== "" || parsed.password !== "") return "invalid_url";
  return null;
}

export function validateByparrSettings(
  values: ByparrFormValues,
): Partial<Record<keyof ByparrFormValues, ByparrSettingsIssue>> {
  const errors: Partial<Record<keyof ByparrFormValues, ByparrSettingsIssue>> = {};
  const url = urlIssue(values.url);
  if (url !== null) errors.url = url;
  if (parseByparrTimeout(values.timeoutSeconds) === null) errors.timeoutSeconds = "invalid_byparr_timeout";
  return errors;
}

/** Only a changed value is sent; an emptied field clears the URL (`null`). */
export function buildByparrUpdate(values: ByparrFormValues, saved: ByparrSettings): Partial<ByparrSettings> {
  const update: Partial<ByparrSettings> = {};
  const url = values.url.trim() === "" ? null : values.url.trim();
  if (url !== saved.url) update.url = url;
  const timeout = parseByparrTimeout(values.timeoutSeconds);
  if (timeout !== null && timeout !== saved.timeout_seconds) update.timeout_seconds = timeout;
  return update;
}
