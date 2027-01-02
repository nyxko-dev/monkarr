/**
 * Field mapping of an RSS feed (ADR 0015): defaults, source grammar, parsing of the typed
 * comma-separated lists, client validation and placement of the server's validation details.
 * The server stays the authority; this is a mirror for immediate feedback.
 */
import { ApiError } from "@/lib/api/client";
import { MAPPING_FIELDS, type FeedMapping, type MappingField } from "@/lib/api/types";
import type { PlainMessageKey } from "@/lib/i18n/translate";

export { MAPPING_FIELDS };
export type { FeedMapping, MappingField };

export const MAX_SOURCES = 5;
export const MAX_SOURCE_LENGTH = 200;

/** Fields that need at least one source. */
/** The password and the poster are optional: a release may have no password. */
export const REQUIRED_MAPPING_FIELDS: readonly MappingField[] = ["subject", "release", "groups", "pub_date"];

export function isRequiredField(field: MappingField): boolean {
  return REQUIRED_MAPPING_FIELDS.includes(field);
}

/** Behaviour of ADR 0012: the mapping of a new feed and the target of "Reset to defaults". */
export const DEFAULT_MAPPING: Readonly<FeedMapping> = {
  subject: ["filename"],
  release: ["release", "title"],
  groups: ["group"],
  password: ["password"],
  pub_date: ["pubDate"],
  title: ["title"],
  guid: ["guid"],
  link: ["link"],
  category: ["category"],
  language: ["language"],
  subtitles: ["subtitles"],
  size: ["size", "enclosure@length"],
  poster: ["author", "dc:creator"],
};

export const MAPPING_LABEL_KEYS: Record<MappingField, PlainMessageKey> = {
  subject: "feeds.mapping.field.subject",
  release: "feeds.mapping.field.release",
  groups: "feeds.mapping.field.groups",
  password: "feeds.mapping.field.password",
  pub_date: "feeds.mapping.field.pub_date",
  title: "feeds.mapping.field.title",
  guid: "feeds.mapping.field.guid",
  link: "feeds.mapping.field.link",
  category: "feeds.mapping.field.category",
  language: "feeds.mapping.field.language",
  subtitles: "feeds.mapping.field.subtitles",
  size: "feeds.mapping.field.size",
  poster: "feeds.mapping.field.poster",
};

export const MAPPING_HINT_KEYS: Record<MappingField, PlainMessageKey> = {
  subject: "feeds.mapping.hint.subject",
  release: "feeds.mapping.hint.release",
  groups: "feeds.mapping.hint.groups",
  password: "feeds.mapping.hint.password",
  pub_date: "feeds.mapping.hint.pub_date",
  title: "feeds.mapping.hint.title",
  guid: "feeds.mapping.hint.guid",
  link: "feeds.mapping.hint.link",
  category: "feeds.mapping.hint.category",
  language: "feeds.mapping.hint.language",
  subtitles: "feeds.mapping.hint.subtitles",
  size: "feeds.mapping.hint.size",
  poster: "feeds.mapping.hint.poster",
};

/** `[prefix:]name[attr=value]@attr`, as defined by ADR 0015. */
export const SOURCE_RE =
  /^(?:([A-Za-z_][\w.-]*):)?([A-Za-z_][\w.-]*)(?:\[([A-Za-z_][\w.-]*)=([^\]]{1,100})\])?(?:@([A-Za-z_][\w.-]*))?$/;

export function isValidSource(source: string): boolean {
  return source.length <= MAX_SOURCE_LENGTH && SOURCE_RE.test(source);
}

export type MappingIssue = "mapping_required" | "mapping_invalid_source" | "mapping_too_many_sources";

/** Issue of one field; `index` is the position (0-based) of the offending source when relevant. */
export interface MappingFieldIssue {
  issue: MappingIssue;
  index?: number;
}

export type MappingErrors = Partial<Record<MappingField, MappingFieldIssue>>;
export type MappingText = Record<MappingField, string>;

/** Typed comma-separated list to ordered sources: trimmed, empty entries removed. */
export function parseSources(text: string): string[] {
  return text
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part !== "");
}

export function serializeSources(sources: readonly string[]): string {
  return sources.join(", ");
}

export function mappingToText(mapping: FeedMapping): MappingText {
  const text = {} as MappingText;
  for (const field of MAPPING_FIELDS) text[field] = serializeSources(mapping[field] ?? []);
  return text;
}

export function textToMapping(text: MappingText): FeedMapping {
  const mapping = {} as FeedMapping;
  for (const field of MAPPING_FIELDS) mapping[field] = parseSources(text[field]);
  return mapping;
}

export function defaultMappingText(): MappingText {
  return mappingToText(DEFAULT_MAPPING as FeedMapping);
}

/** Appends a source to a typed list unless it is already there. */
export function appendSource(text: string, source: string): string {
  const sources = parseSources(text);
  return sources.includes(source) ? serializeSources(sources) : serializeSources([...sources, source]);
}

export function validateMapping(text: MappingText): MappingErrors {
  const errors: MappingErrors = {};
  for (const field of MAPPING_FIELDS) {
    const sources = parseSources(text[field]);
    if (sources.length === 0) {
      if (isRequiredField(field)) errors[field] = { issue: "mapping_required" };
      continue;
    }
    if (sources.length > MAX_SOURCES) {
      errors[field] = { issue: "mapping_too_many_sources" };
      continue;
    }
    const index = sources.findIndex((source) => !isValidSource(source));
    if (index !== -1) errors[field] = { issue: "mapping_invalid_source", index };
  }
  return errors;
}

const MAPPING_ISSUES: readonly string[] = ["mapping_required", "mapping_invalid_source", "mapping_too_many_sources"];

function isMappingField(value: unknown): value is MappingField {
  return typeof value === "string" && (MAPPING_FIELDS as readonly string[]).includes(value);
}

/** Server validation details located on `["body","mapping",field(,index)]`, by field. */
export function mappingErrorsFromServer(error: unknown): MappingErrors {
  const errors: MappingErrors = {};
  if (!(error instanceof ApiError) || !error.details) return errors;
  for (const detail of error.details) {
    const [root, section, field, index] = detail.loc;
    if (root !== "body" || section !== "mapping" || !isMappingField(field) || !MAPPING_ISSUES.includes(detail.type)) continue;
    if (errors[field]) continue;
    errors[field] = {
      issue: detail.type as MappingIssue,
      ...(typeof index === "number" ? { index } : {}),
    };
  }
  return errors;
}

/** The same error without the details already shown on the mapping rows. */
export function withoutMappingDetails(error: unknown): unknown {
  if (!(error instanceof ApiError) || !error.details) return error;
  const rest = error.details.filter((detail) => {
    const [root, section, field] = detail.loc;
    return !(root === "body" && section === "mapping" && isMappingField(field) && MAPPING_ISSUES.includes(detail.type));
  });
  if (rest.length === error.details.length) return error;
  return new ApiError(error.status, error.code, error.message, {
    ...(rest.length > 0 ? { details: rest } : {}),
    ...(error.retryAfterSeconds !== undefined ? { retryAfterSeconds: error.retryAfterSeconds } : {}),
    ...(error.diagnostic !== undefined ? { diagnostic: error.diagnostic } : {}),
  });
}

/** Example sources shown next to the syntax explanation (data, not translated). */
export const SOURCE_EXAMPLES: readonly string[] = [
  "release, title",
  "nzb:subject",
  "enclosure@url",
  "newznab:attr[name=password]@value",
];

/** Anchor id of the mapping section (target of the test panel's "Use these suggestions"). */
export const MAPPING_SECTION_ID = "feed-mapping";
