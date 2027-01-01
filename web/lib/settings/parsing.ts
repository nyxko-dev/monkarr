/**
 * Settings > Parsing form (ADR 0016 exclusions, ADR 0017 forum labels): form state, defaults,
 * client-side checks and the update body. The server validates again and is authoritative.
 */
import type {
  ExclusionEntry,
  ExclusionSettings,
  LabelFieldName,
  LabelSettings,
} from "@/lib/api/types";

export const MAX_ALIAS_LENGTH = 80;
export const MAX_ALIASES_PER_FIELD = 20;
export const MAX_IGNORED_LABELS = 100;
export const MAX_EXCLUSIONS = 100;
export const MAX_PATTERN_LENGTH = 200;

/** Fields with label aliases, in the order of the default labels (and of the server). */
export const LABEL_FIELDS: readonly LabelFieldName[] = [
  "titre",
  "release",
  "subject",
  "category",
  "languages",
  "poster",
  "post_age",
  "post_date",
  "groups",
  "password",
];
/** Fields that cannot have an empty alias list (R3). */
export const REQUIRED_LABEL_FIELDS: ReadonlySet<LabelFieldName> = new Set(["subject", "groups"]);

/**
 * Today's built-in forum labels (mirror of `api/app/label_defaults.py`): French forum text, i.e.
 * data kept as it appears on the forum. "Reset to defaults" restores them.
 */
export const DEFAULT_LABELS: LabelSettings = {
  fields: {
    titre: ["Titre"],
    release: ["Release", "Nom de la release"],
    subject: [
      "Nom à chercher dans les groupes",
      "Nom à chercher dans le groupe",
      "Nom à rechercher dans les groupes",
      "Nom a chercher dans les groupes",
      "Nom à chercher",
      "Sujet",
      "Subject",
      "Header",
    ],
    category: ["Catégorie", "Categorie", "Category"],
    languages: ["Langues", "Langue", "Languages", "Language"],
    poster: ["Posteur", "Poster", "Posté par", "Uploader"],
    post_age: ["Âge du post", "Age du post", "Âge du poste", "Âge", "Post age"],
    post_date: ["Date du post", "Date de post", "Posté le", "Date"],
    groups: ["Groupe(s)", "Groupes", "Groupe", "Group(s)", "Groups", "Group"],
    password: ["Mot de passe", "Mot-de-passe", "MDP", "Password", "Pass"],
  },
  ignored: [
    "Taille",
    "Size",
    "Lien",
    "Link",
    "Qualité",
    "Quality",
    "Format",
    "Codec",
    "Résolution",
    "Source",
    "Commentaire",
  ],
};

export type ParsingIssue =
  | "required"
  | "control_chars"
  | "alias_too_long"
  | "alias_separator"
  | "alias_duplicate"
  | "aliases_required"
  | "too_many_aliases"
  | "too_many_ignored"
  | "pattern_too_long"
  | "too_many_exclusions";

/** Regex problems seen by the browser: hints only, the server's Python compile decides. */
export type RegexHint = "invalid_regex" | "regex_matches_empty";

export interface AliasItem {
  /** Local key for React lists only. */
  key: string;
  text: string;
}

export interface ExclusionItem {
  key: string;
  pattern: string;
  regex: boolean;
}

export interface ParsingFormValues {
  fields: Record<LabelFieldName, AliasItem[]>;
  ignored: AliasItem[];
  exclusions: ExclusionItem[];
}

let counter = 0;
export function newParsingKey(): string {
  counter += 1;
  return `parsing-${counter}`;
}

export const aliasItemsFrom = (texts: readonly string[]): AliasItem[] =>
  texts.map((text) => ({ key: newParsingKey(), text }));

export function fieldsFormFrom(labels: LabelSettings): ParsingFormValues["fields"] {
  return Object.fromEntries(LABEL_FIELDS.map((name) => [name, aliasItemsFrom(labels.fields[name])])) as ParsingFormValues["fields"];
}

export function exclusionsFormFrom(settings: ExclusionSettings): ExclusionItem[] {
  return settings.entries.map((entry) => ({ key: newParsingKey(), ...entry }));
}

export function parsingFormFrom(labels: LabelSettings, exclusions: ExclusionSettings): ParsingFormValues {
  return {
    fields: fieldsFormFrom(labels),
    ignored: aliasItemsFrom(labels.ignored),
    exclusions: exclusionsFormFrom(exclusions),
  };
}

export function emptyExclusionItem(): ExclusionItem {
  return { key: newParsingKey(), pattern: "", regex: false };
}

/** Same comparison as the parser: case, accents and spaces ignored. */
export function foldAlias(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/gu, "");
}

const CONTROL = /\p{Cc}/u;
const SEPARATORS = /[:：;]/u;

export interface ParsingErrors {
  /** Problem of a whole list: `fields.<name>`, `ignored` or `exclusions`. */
  lists: Record<string, ParsingIssue>;
  /** Problem of one row, by its key. */
  items: Record<string, ParsingIssue>;
  /** Non-blocking regex hints, by row key. */
  hints: Record<string, RegexHint>;
}

export const fieldListId = (name: LabelFieldName): string => `fields.${name}`;

function aliasIssue(text: string): ParsingIssue | null {
  if (text === "") return "required";
  if (text.length > MAX_ALIAS_LENGTH) return "alias_too_long";
  if (CONTROL.test(text)) return "control_chars";
  if (SEPARATORS.test(text)) return "alias_separator";
  return null;
}

/** Hint about a regular expression, from the browser's own engine. */
export function regexHint(pattern: string): RegexHint | null {
  let compiled: RegExp;
  try {
    compiled = new RegExp(pattern, "i");
  } catch {
    return "invalid_regex";
  }
  return compiled.test("") ? "regex_matches_empty" : null;
}

export function validateParsing(values: ParsingFormValues): ParsingErrors {
  const errors: ParsingErrors = { lists: {}, items: {}, hints: {} };
  const owner = new Map<string, string>();
  const lists: Array<[string, AliasItem[], number]> = [
    ...LABEL_FIELDS.map((name): [string, AliasItem[], number] => [fieldListId(name), values.fields[name], MAX_ALIASES_PER_FIELD]),
    ["ignored", values.ignored, MAX_IGNORED_LABELS],
  ];
  for (const [id, items, max] of lists) {
    const name = id.replace(/^fields\./, "") as LabelFieldName;
    if (items.length > max) errors.lists[id] = id === "ignored" ? "too_many_ignored" : "too_many_aliases";
    else if (REQUIRED_LABEL_FIELDS.has(name) && id !== "ignored" && items.length === 0) errors.lists[id] = "aliases_required";
    for (const item of items) {
      const text = item.text.trim();
      const issue = aliasIssue(text);
      if (issue) {
        errors.items[item.key] = issue;
        continue;
      }
      const folded = foldAlias(text);
      const first = owner.get(folded);
      if (first === undefined) owner.set(folded, id);
      else if (first !== id) errors.items[item.key] = "alias_duplicate";
    }
  }
  if (values.exclusions.length > MAX_EXCLUSIONS) errors.lists.exclusions = "too_many_exclusions";
  for (const item of values.exclusions) {
    if (item.pattern === "") errors.items[item.key] = "required";
    else if (item.pattern.length > MAX_PATTERN_LENGTH) errors.items[item.key] = "pattern_too_long";
    else if (CONTROL.test(item.pattern)) errors.items[item.key] = "control_chars";
    else if (item.regex) {
      const hint = regexHint(item.pattern);
      if (hint) errors.hints[item.key] = hint;
    }
  }
  return errors;
}

/** Blocking problems only (the regex hints never block). */
export function hasParsingErrors(errors: ParsingErrors): boolean {
  return Object.keys(errors.lists).length > 0 || Object.keys(errors.items).length > 0;
}

export function buildLabels(values: ParsingFormValues): LabelSettings {
  const trimmed = (items: AliasItem[]) => items.map((item) => item.text.trim());
  return {
    fields: Object.fromEntries(LABEL_FIELDS.map((name) => [name, trimmed(values.fields[name])])) as LabelSettings["fields"],
    ignored: trimmed(values.ignored),
  };
}

export function buildExclusions(values: ParsingFormValues): ExclusionSettings {
  return { entries: values.exclusions.map(({ pattern, regex }): ExclusionEntry => ({ pattern, regex })) };
}

/** The saved content of the form, without the local keys (to tell whether it was edited). */
export function parsingSnapshot(values: ParsingFormValues): string {
  return JSON.stringify({ labels: buildLabels(values), exclusions: buildExclusions(values) });
}
