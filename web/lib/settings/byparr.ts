/** Settings > Byparr form: the one Byparr URL used by every feed that turns Byparr on (R14.8). */
import type { ByparrSettings } from "@/lib/api/types";
import { hasControlChars } from "@/lib/validation";
import { isHttpUrl } from "@/lib/rss/form";

/** The official Byparr project, linked from the Byparr tab. */
export const BYPARR_REPO_URL = "https://github.com/ThePhaseless/Byparr";

export type ByparrSettingsIssue = "invalid_url" | "control_chars";

export interface ByparrFormValues {
  url: string;
}

export function byparrFormFrom(settings: ByparrSettings): ByparrFormValues {
  return { url: settings.url ?? "" };
}

/** An http(s) URL without credentials, or empty (Byparr not set). */
export function validateByparrSettings(
  values: ByparrFormValues,
): Partial<Record<keyof ByparrFormValues, ByparrSettingsIssue>> {
  const url = values.url.trim();
  if (url === "") return {};
  if (hasControlChars(url)) return { url: "control_chars" };
  if (!isHttpUrl(url)) return { url: "invalid_url" };
  const parsed = new URL(url);
  if (parsed.username !== "" || parsed.password !== "") return { url: "invalid_url" };
  return {};
}

/** Only a changed value is sent; an emptied field clears the URL (`null`). */
export function buildByparrUpdate(values: ByparrFormValues, saved: ByparrSettings): Partial<ByparrSettings> {
  const url = values.url.trim() === "" ? null : values.url.trim();
  return url !== saved.url ? { url } : {};
}
