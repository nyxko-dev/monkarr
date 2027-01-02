/**
 * Settings forms: state, validation (mirror of api/app/settings_models.py, R8.1) and
 * update building with write-only secret semantics (R7.4).
 */
import type {
  CategoryRule,
  CategorySettings,
  CategoryTarget,
  NzbgetApiProfile,
  NzbgetUpdate,
  PublicNzbgetSettings,
  PublicUsenetSettings,
  SearchWindowSettings,
  UsenetUpdate,
} from "@/lib/api/types";
import { charLength, checkTextField, hasControlChars, MAX_FIELD_LENGTH } from "@/lib/validation";

export const MAX_RULES = 50; // R8
export const MAX_CONNECTIONS = 100; // R8.1
export const DEFAULT_USENET_PORT = 563; // R8.2

/** Hostname (RFC 1123 labels) or IP address, nothing else (R8.1). Mirrors `check_host`. */
export function isValidHost(value: string): boolean {
  if (value === "" || value.length > 253 || value.includes("%")) return false;
  if (value.includes(":")) {
    // IPv6 literal.
    try {
      new URL(`http://[${value}]`);
      return /^[0-9a-fA-F:.]+$/.test(value);
    } catch {
      return false;
    }
  }
  const labels = value.split(".");
  const last = labels[labels.length - 1] ?? "";
  if (/^\d+$/.test(last)) {
    // A purely numeric last label must be a well-formed IPv4 address.
    return (
      labels.length === 4 &&
      labels.every((l) => /^(0|[1-9]\d{0,2})$/.test(l) && Number(l) <= 255)
    );
  }
  return labels.every((l) => /^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$/.test(l));
}

function parseIntStrict(text: string): number | null {
  return /^\d{1,6}$/.test(text.trim()) ? Number.parseInt(text, 10) : null;
}

export type SettingsIssue =
  | "required"
  | "too_long"
  | "control_chars"
  | "invalid_host"
  | "invalid_port"
  | "invalid_connections"
  | "invalid_hours_back"
  | "invalid_hours_forward"
  | "invalid_overview_timeout"
  | "invalid_overview_retries"
  | "edge_spaces"
  | "pattern_empty"
  | "too_many_rules"
  | "password_conflict";

// --- Provider forms (Usenet and NZBGet share the same shape) ---------------------------------

export interface ProviderFormValues {
  host: string;
  port: string;
  ssl: boolean;
  username: string;
  /** Write-only secret input: empty means "keep the stored one". */
  password: string;
  /** Explicit "erase the stored secret" action. */
  clearPassword: boolean;
  /** Usenet only. */
  connections: string;
  /** NZBGet only: the API profile (ADR 0023). */
  apiProfile: NzbgetApiProfile;
}

export type ProviderField = "host" | "port" | "username" | "password" | "connections";
export type ProviderErrors = Partial<Record<ProviderField, SettingsIssue>>;

export function usenetFormFrom(settings: PublicUsenetSettings): ProviderFormValues {
  return {
    host: settings.host ?? "",
    port: String(settings.port),
    ssl: settings.ssl,
    username: settings.username ?? "",
    password: "",
    clearPassword: false,
    connections: String(settings.connections),
    apiProfile: "auto",
  };
}

export function nzbgetFormFrom(settings: PublicNzbgetSettings): ProviderFormValues {
  return {
    host: settings.host,
    port: String(settings.port),
    ssl: settings.ssl,
    username: settings.username ?? "",
    password: "",
    clearPassword: false,
    connections: "1",
    apiProfile: settings.api_profile,
  };
}

export function validateProvider(
  values: ProviderFormValues,
  options: { hostRequired: boolean; withConnections: boolean },
): ProviderErrors {
  const errors: ProviderErrors = {};
  const host = values.host.trim();
  if (host === "") {
    if (options.hostRequired) errors.host = "required";
  } else if (!isValidHost(host)) {
    errors.host = "invalid_host";
  }
  const port = parseIntStrict(values.port);
  if (port === null || port < 1 || port > 65535) errors.port = "invalid_port";
  const username = values.username.trim();
  if (username !== "") {
    const issue = checkTextField(username, false);
    if (issue) errors.username = issue;
  }
  if (values.password !== "") {
    if (values.clearPassword) errors.password = "password_conflict";
    else if (charLength(values.password) > MAX_FIELD_LENGTH) errors.password = "too_long";
    else if (hasControlChars(values.password)) errors.password = "control_chars";
  }
  if (options.withConnections) {
    const connections = parseIntStrict(values.connections);
    if (connections === null || connections < 1 || connections > MAX_CONNECTIONS) {
      errors.connections = "invalid_connections";
    }
  }
  return errors;
}

/**
 * Secret semantics (R7.4): an empty input keeps the stored secret (key omitted), a typed value
 * replaces it, the explicit clear action removes it. A secret is never read back from the API.
 */
function secretPart(values: ProviderFormValues): { password?: string; clear_password?: boolean } {
  if (values.clearPassword) return { clear_password: true };
  if (values.password !== "") return { password: values.password };
  return {};
}

export function buildUsenetUpdate(values: ProviderFormValues): UsenetUpdate {
  const host = values.host.trim();
  const username = values.username.trim();
  return {
    host: host === "" ? null : host,
    port: Number(values.port),
    ssl: values.ssl,
    username: username === "" ? null : username,
    connections: Number(values.connections),
    ...secretPart(values),
  };
}

export function buildNzbgetUpdate(values: ProviderFormValues): NzbgetUpdate {
  const username = values.username.trim();
  return {
    host: values.host.trim(),
    port: Number(values.port),
    ssl: values.ssl,
    username: username === "" ? null : username,
    api_profile: values.apiProfile,
    ...secretPart(values),
  };
}

/** What the secret input should show: the placeholder when a secret is stored and untouched. */
export function secretDisplay(
  configured: boolean,
  values: Pick<ProviderFormValues, "password" | "clearPassword">,
): "configured" | "will_clear" | "will_replace" | "empty" {
  if (values.clearPassword) return "will_clear";
  if (values.password !== "") return "will_replace";
  return configured ? "configured" : "empty";
}

// --- Categories -----------------------------------------------------------------------------

export interface RuleFormValues {
  /** Local key for React lists only. */
  key: string;
  pattern: string;
  target: CategoryTarget;
  nzbgetCategory: string;
}

export interface CategoriesFormValues {
  sonarr: string;
  radarr: string;
  rules: RuleFormValues[];
}

let ruleCounter = 0;
export function newRuleKey(): string {
  ruleCounter += 1;
  return `rule-${ruleCounter}`;
}

export function categoriesFormFrom(settings: CategorySettings): CategoriesFormValues {
  return {
    sonarr: settings.sonarr_category,
    radarr: settings.radarr_category,
    rules: settings.rules.map((rule) => ({
      key: newRuleKey(),
      pattern: rule.pattern,
      target: rule.target,
      nzbgetCategory: rule.client_category ?? "",
    })),
  };
}

export interface CategoriesErrors {
  sonarr?: SettingsIssue;
  radarr?: SettingsIssue;
  rules?: SettingsIssue;
  /** Per rule key. */
  rule: Record<string, { pattern?: SettingsIssue; nzbgetCategory?: SettingsIssue }>;
}

function checkCategoryName(value: string): SettingsIssue | null {
  if (charLength(value) > MAX_FIELD_LENGTH) return "too_long";
  if (hasControlChars(value)) return "control_chars";
  if (value !== value.trim()) return "edge_spaces";
  return null;
}

export function validateCategories(values: CategoriesFormValues): CategoriesErrors {
  const errors: CategoriesErrors = { rule: {} };
  const sonarr = checkCategoryName(values.sonarr);
  if (sonarr) errors.sonarr = sonarr;
  const radarr = checkCategoryName(values.radarr);
  if (radarr) errors.radarr = radarr;
  if (values.rules.length > MAX_RULES) errors.rules = "too_many_rules";
  for (const rule of values.rules) {
    const found: { pattern?: SettingsIssue; nzbgetCategory?: SettingsIssue } = {};
    if (rule.pattern.replaceAll("*", "").trim() === "") found.pattern = "pattern_empty";
    else {
      const issue = checkTextField(rule.pattern, true);
      if (issue) found.pattern = issue;
    }
    if (rule.nzbgetCategory !== "") {
      const issue = checkTextField(rule.nzbgetCategory, false);
      if (issue) found.nzbgetCategory = issue;
    }
    if (found.pattern || found.nzbgetCategory) errors.rule[rule.key] = found;
  }
  return errors;
}

export function hasCategoryErrors(errors: CategoriesErrors): boolean {
  return (
    Boolean(errors.sonarr) ||
    Boolean(errors.radarr) ||
    Boolean(errors.rules) ||
    Object.keys(errors.rule).length > 0
  );
}

export function buildCategoriesUpdate(values: CategoriesFormValues): CategorySettings {
  const rules: CategoryRule[] = values.rules.map((rule) => {
    const nzbget = rule.nzbgetCategory.trim();
    return {
      pattern: rule.pattern.trim(),
      target: rule.target,
      client_category: nzbget === "" ? null : nzbget,
    };
  });
  return { sonarr_category: values.sonarr, radarr_category: values.radarr, rules };
}

// --- search settings: search window (R4.9, R4.10), overview requests (R4.11, R4.12) -----

export const MIN_HOURS_BACK = 1;
export const MIN_HOURS_FORWARD = 1;
export const MAX_WINDOW_HOURS = 168;
export const MIN_OVERVIEW_TIMEOUT = 1;
export const MAX_OVERVIEW_TIMEOUT = 300;
export const MIN_OVERVIEW_RETRIES = 1;
export const MAX_OVERVIEW_RETRIES = 10;

/** Defaults (R4.9, R4.11): same values as the API's `SearchWindowSettings`. */
export const DEFAULT_SEARCH_WINDOW: SearchWindowSettings = {
  timestamp_hours_back: 1,
  timestamp_hours_forward: 1,
  day_hours_back: 6,
  day_hours_forward: 6,
  overview_timeout: 15,
  overview_retries: 3,
  post_time_utc: false,
};

/** The numeric fields (typed as text in the form); `post_time_utc` is the boolean one. */
export type SearchWindowField = Exclude<keyof SearchWindowSettings, "post_time_utc">;
export type SearchWindowFormValues = Record<SearchWindowField, string> & { post_time_utc: boolean };
export type SearchWindowErrors = Partial<Record<SearchWindowField, SettingsIssue>>;

/** Bounds and error code of each field (mirror of `SearchWindowSettings`). */
export const SEARCH_WINDOW_LIMITS: Record<
  SearchWindowField,
  { min: number; max: number; issue: SettingsIssue }
> = {
  timestamp_hours_back: { min: MIN_HOURS_BACK, max: MAX_WINDOW_HOURS, issue: "invalid_hours_back" },
  timestamp_hours_forward: {
    min: MIN_HOURS_FORWARD,
    max: MAX_WINDOW_HOURS,
    issue: "invalid_hours_forward",
  },
  day_hours_back: { min: MIN_HOURS_BACK, max: MAX_WINDOW_HOURS, issue: "invalid_hours_back" },
  day_hours_forward: {
    min: MIN_HOURS_FORWARD,
    max: MAX_WINDOW_HOURS,
    issue: "invalid_hours_forward",
  },
  overview_timeout: {
    min: MIN_OVERVIEW_TIMEOUT,
    max: MAX_OVERVIEW_TIMEOUT,
    issue: "invalid_overview_timeout",
  },
  overview_retries: {
    min: MIN_OVERVIEW_RETRIES,
    max: MAX_OVERVIEW_RETRIES,
    issue: "invalid_overview_retries",
  },
};

export const SEARCH_WINDOW_FIELDS = Object.keys(SEARCH_WINDOW_LIMITS) as SearchWindowField[];

export function searchWindowFormFrom(settings: SearchWindowSettings): SearchWindowFormValues {
  return {
    timestamp_hours_back: String(settings.timestamp_hours_back),
    timestamp_hours_forward: String(settings.timestamp_hours_forward),
    day_hours_back: String(settings.day_hours_back),
    day_hours_forward: String(settings.day_hours_forward),
    overview_timeout: String(settings.overview_timeout),
    overview_retries: String(settings.overview_retries),
    post_time_utc: settings.post_time_utc === true,
  };
}

/** Whole number of a form value, or null (empty, decimal, negative, not a number). */
export function parseHours(text: string): number | null {
  return /^\d{1,4}$/.test(text.trim()) ? Number.parseInt(text, 10) : null;
}

export function validateSearchWindow(values: SearchWindowFormValues): SearchWindowErrors {
  const errors: SearchWindowErrors = {};
  for (const field of SEARCH_WINDOW_FIELDS) {
    const { min, max, issue } = SEARCH_WINDOW_LIMITS[field];
    const value = parseHours(values[field]);
    if (value === null || value < min || value > max) errors[field] = issue;
  }
  return errors;
}

export function hasSearchWindowErrors(errors: SearchWindowErrors): boolean {
  return Object.keys(errors).length > 0;
}

/** Partial update: only the values that differ from the saved ones (valid values only). */
export function buildSearchWindowUpdate(
  values: SearchWindowFormValues,
  saved: SearchWindowSettings,
): Partial<SearchWindowSettings> {
  const update: Partial<SearchWindowSettings> = {};
  for (const field of SEARCH_WINDOW_FIELDS) {
    const value = parseHours(values[field]);
    if (value !== null && value !== saved[field]) update[field] = value;
  }
  if (values.post_time_utc !== (saved.post_time_utc === true)) update.post_time_utc = values.post_time_utc;
  return update;
}
