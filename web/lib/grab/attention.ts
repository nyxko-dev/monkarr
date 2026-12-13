/**
 * Dynamic step 2 of the new download page (ADR 0018): which blocks of the search form need the
 * user's attention after a source was read, and which ones the source filled.
 *
 * A block needs attention when one of its fields is invalid or missing, or when a parse warning
 * concerns it; those blocks come first. The others are shown after them, marked "detected" when
 * the source filled them. A manual entry has no source: every block is shown in the usual order.
 */
import type { CategoryTarget, EmptiedField, ParseResponse, ParseWarning } from "@/lib/api/types";
import type { FormErrors, FormField } from "@/lib/grab/form";

export const FORM_BLOCKS = ["subject", "groups", "title", "when", "category", "password"] as const;
export type FormBlock = (typeof FORM_BLOCKS)[number];

/** Form fields of each block (the date and the time share one block). */
const BLOCK_FIELDS: Record<FormBlock, FormField[]> = {
  subject: ["subject"],
  groups: ["groups"],
  title: ["title"],
  when: ["postDate", "postTime"],
  category: ["categoryLabel"],
  password: ["referencePassword"],
};

/** Block a parse warning is about (null: the warning concerns no single field). */
const WARNING_BLOCK: Record<ParseWarning, FormBlock | null> = {
  nzblnk_invalid: null,
  field_invalid: null,
  field_emptied_by_exclusions: null, // located through `emptied_fields`
  groups_partially_invalid: "groups",
  post_age_invalid: "when",
  post_date_invalid: "when",
  post_date_in_future: "when",
  post_time_from_age: "when",
  category_unresolved: "category",
  subject_ambiguous_characters: "subject",
  password_from_nzblnk: "password",
  nzblnk_password_invalid: "password",
  password_from_label: "password",
  password_label_invalid: "password",
};

const EMPTIED_BLOCK: Record<EmptiedField, FormBlock | null> = {
  subject: "subject",
  title: "title",
  groups: "groups",
  category_label: "category",
  display_title: null,
};

/** Why a block is listed first: a value to fill or fix, or a value to double-check. */
export type Attention = "fix" | "check";

/**
 * True when the source gave no download category and the user has not chosen one yet: the
 * category block is then to check, with a notice under it.
 */
export function categoryUndetermined(detected: readonly FormBlock[], categoryTarget: CategoryTarget): boolean {
  return !detected.includes("category") && categoryTarget === "none";
}

/** Attention of every block that needs some, from the current errors and the parse warnings. */
export function blockAttention(
  errors: FormErrors,
  warnings: readonly ParseWarning[],
  emptied: readonly EmptiedField[] = [],
  categoryUnknown = false,
): Partial<Record<FormBlock, Attention>> {
  const attention: Partial<Record<FormBlock, Attention>> = {};
  if (categoryUnknown) attention.category = "check";
  for (const warning of warnings) {
    const block = WARNING_BLOCK[warning];
    if (block) attention[block] = "check";
  }
  for (const field of emptied) {
    const block = EMPTIED_BLOCK[field];
    if (block) attention[block] = "check";
  }
  for (const block of FORM_BLOCKS) {
    if (BLOCK_FIELDS[block].some((field) => errors[field] !== undefined)) attention[block] = "fix";
  }
  return attention;
}

/** Blocks the source filled (shown as "detected"). */
export function detectedBlocks(result: ParseResponse): FormBlock[] {
  const fields = result.fields;
  const found: Record<FormBlock, boolean> = {
    subject: Boolean(fields.subject),
    groups: fields.groups.length > 0,
    title: Boolean(fields.title),
    when: Boolean(fields.post_date) || fields.post_timestamp !== null,
    category: fields.category_target !== null,
    password: Boolean(result.reference_password),
  };
  return FORM_BLOCKS.filter((block) => found[block]);
}

/** The blocks in display order: those that need attention first, each group in the usual order. */
export function orderBlocks(attention: Partial<Record<FormBlock, Attention>>): {
  first: FormBlock[];
  rest: FormBlock[];
} {
  return {
    first: FORM_BLOCKS.filter((block) => attention[block] !== undefined),
    rest: FORM_BLOCKS.filter((block) => attention[block] === undefined),
  };
}
