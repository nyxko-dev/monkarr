/** Messages (active language) for the client-side validation issue codes. */
import type { FormIssue } from "@/lib/grab/form";
import type { FeedIssue } from "@/lib/rss/form";
import type { ByparrSettingsIssue } from "@/lib/settings/byparr";
import type { IndexerIssue } from "@/lib/settings/indexer";
import { ENGLISH, type MessageKey, type Translator } from "@/lib/i18n/translate";
import type { ClientSettingsIssue } from "@/lib/settings/download-client";
import type { SettingsIssue } from "@/lib/settings/form";
import type { ParsingIssue } from "@/lib/settings/parsing";
import type { QueueSettingsIssue } from "@/lib/settings/queue";
import type { PasswordIssue } from "@/lib/validation";

export type AnyIssue = FormIssue | FeedIssue | ByparrSettingsIssue | IndexerIssue | QueueSettingsIssue | SettingsIssue | ClientSettingsIssue | PasswordIssue | ParsingIssue;

// Exhaustive on purpose: adding an issue code without a dictionary key fails `tsc`.
const KEYS: Record<AnyIssue, MessageKey> = {
  required: "issue.required",
  too_long: "issue.too_long",
  control_chars: "issue.control_chars",
  invalid_group: "issue.invalid_group",
  too_many_groups: "issue.too_many_groups",
  invalid_date: "issue.invalid_date",
  invalid_time: "issue.invalid_time",
  future_date: "issue.future_date",
  invalid_host: "issue.invalid_host",
  invalid_port: "issue.invalid_port",
  invalid_connections: "issue.invalid_connections",
  invalid_hours_back: "issue.invalid_hours_back",
  invalid_hours_forward: "issue.invalid_hours_forward",
  invalid_overview_timeout: "issue.invalid_overview_timeout",
  invalid_overview_retries: "issue.invalid_overview_retries",
  edge_spaces: "issue.edge_spaces",
  pattern_empty: "issue.pattern_empty",
  too_many_rules: "issue.too_many_rules",
  password_conflict: "issue.password_conflict",
  invalid_url_base: "issue.invalid_url_base",
  api_key_conflict: "issue.api_key_conflict",
  too_short: "issue.too_short",
  mismatch: "issue.mismatch",
  unchanged: "issue.unchanged",
  invalid_url: "issue.invalid_url",
  invalid_category: "issue.invalid_category",
  invalid_header_name: "issue.invalid_header_name",
  duplicate_header: "issue.duplicate_header",
  header_value_required: "issue.header_value_required",
  too_many_headers: "issue.too_many_headers",
  invalid_cache_seconds: "issue.invalid_cache_seconds",
  invalid_history_days: "issue.invalid_history_days",
  invalid_byparr_timeout: "issue.invalid_byparr_timeout",
  invalid_retention_days: "issue.invalid_retention_days",
  mapping_required: "issue.mapping_required",
  mapping_invalid_source: "issue.mapping_invalid_source",
  mapping_too_many_sources: "issue.mapping_too_many_sources",
  alias_too_long: "issue.alias_too_long",
  alias_separator: "issue.alias_separator",
  alias_duplicate: "issue.alias_duplicate",
  aliases_required: "issue.aliases_required",
  too_many_aliases: "issue.too_many_aliases",
  too_many_ignored: "issue.too_many_ignored",
  pattern_too_long: "issue.pattern_too_long",
  too_many_exclusions: "issue.too_many_exclusions",
};

export function issueMessage(issue: AnyIssue, i18n: Translator = ENGLISH): string {
  return i18n.lookup(KEYS[issue]) as string;
}
