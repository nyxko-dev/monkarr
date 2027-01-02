/**
 * Settings > Download client (ADR 0021): the active client and the SABnzbd form (validation
 * mirror of api/app/settings_models.py, write-only API key like the passwords, R7.4).
 */
import type { ClientKind, PublicSabnzbdSettings, PublicSettings, SabnzbdApiProfile, SabnzbdUpdate } from "@/lib/api/types";
import { charLength, hasControlChars, MAX_FIELD_LENGTH } from "@/lib/validation";
import { isValidHost, type SettingsIssue } from "@/lib/settings/form";

export const CLIENT_KINDS: readonly ClientKind[] = ["nzbget", "sabnzbd"];
export const MAX_URL_BASE_LENGTH = 100;

export type ClientSettingsIssue = SettingsIssue | "invalid_url_base" | "api_key_conflict";

export interface SabnzbdFormValues {
  host: string;
  port: string;
  ssl: boolean;
  urlBase: string;
  /** Write-only secret input: empty means "keep the stored key". */
  apiKey: string;
  /** Explicit "erase the stored key" action. */
  clearApiKey: boolean;
  /** The API profile (ADR 0023). */
  apiProfile: SabnzbdApiProfile;
}

export type SabnzbdField = "host" | "port" | "urlBase" | "apiKey";
export type SabnzbdErrors = Partial<Record<SabnzbdField, ClientSettingsIssue>>;

/** A client counts as configured once what authenticates Monkarr is saved (same rule as the
 * server: NZBGet's user name, SABnzbd's API key). */
export function clientConfigured(settings: PublicSettings, kind: ClientKind): boolean {
  return kind === "nzbget" ? Boolean(settings.nzbget.username) : settings.sabnzbd.api_key.configured;
}

export function isClientKind(value: string): value is ClientKind {
  return (CLIENT_KINDS as readonly string[]).includes(value);
}

export function sabnzbdFormFrom(settings: PublicSabnzbdSettings): SabnzbdFormValues {
  return {
    host: settings.host,
    port: String(settings.port),
    ssl: settings.ssl,
    urlBase: settings.url_base,
    apiKey: "",
    clearApiKey: false,
    apiProfile: settings.api_profile,
  };
}

const URL_BASE = /^(\/[A-Za-z0-9._~-]+)*\/?$/;

/** Empty, or a path such as `/sabnzbd` (no `..`): mirrors `_url_base` of the server. */
export function isValidUrlBase(value: string): boolean {
  return (
    value.length <= MAX_URL_BASE_LENGTH && URL_BASE.test(value) && !value.split("/").includes("..")
  );
}

export function validateSabnzbd(values: SabnzbdFormValues): SabnzbdErrors {
  const errors: SabnzbdErrors = {};
  const host = values.host.trim();
  if (host === "") errors.host = "required";
  else if (!isValidHost(host)) errors.host = "invalid_host";
  const port = /^\d{1,6}$/.test(values.port.trim()) ? Number.parseInt(values.port, 10) : null;
  if (port === null || port < 1 || port > 65535) errors.port = "invalid_port";
  if (!isValidUrlBase(values.urlBase.trim())) errors.urlBase = "invalid_url_base";
  if (values.apiKey !== "") {
    if (values.clearApiKey) errors.apiKey = "api_key_conflict";
    else if (charLength(values.apiKey) > MAX_FIELD_LENGTH) errors.apiKey = "too_long";
    else if (hasControlChars(values.apiKey)) errors.apiKey = "control_chars";
  }
  return errors;
}

/** An empty key input keeps the stored key (omitted), a typed one replaces it, clear removes it. */
export function buildSabnzbdUpdate(values: SabnzbdFormValues): SabnzbdUpdate {
  const urlBase = values.urlBase.trim();
  return {
    host: values.host.trim(),
    port: Number(values.port),
    ssl: values.ssl,
    url_base: urlBase.endsWith("/") ? urlBase.slice(0, -1) : urlBase,
    api_profile: values.apiProfile,
    ...(values.clearApiKey
      ? { clear_api_key: true }
      : values.apiKey !== ""
        ? { api_key: values.apiKey }
        : {}),
  };
}

/** A queue entry can be forced only in NZBGet: SABnzbd has no way to bypass its duplicate check. */
export function canForceDuplicates(client: ClientKind | null): boolean {
  return client === "nzbget";
}
