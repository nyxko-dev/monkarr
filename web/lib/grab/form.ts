/** State, validation and request building of the "Start a search" form. */
import type {
  CategoryTarget,
  ParsedFields,
  ParseWarning,
  RunRequestBody,
} from "@/lib/api/types";
import { formatPostDay, isFutureDay, parsePostDay } from "@/lib/dates";
import { localDayAndTime, localTimestamp, formatPostTime, parsePostTime } from "@/lib/grab/time";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import {
  checkTextField,
  hasControlChars,
  charLength,
  MAX_FIELD_LENGTH,
  parseGroupsInput,
  type TextIssue,
} from "@/lib/validation";

export interface GrabFormValues {
  subject: string;
  /** Free text: one group per line (or separated by spaces/commas). */
  groups: string;
  /** Release title; empty means "same as the subject" (R1.2). */
  title: string;
  /** Read from the source, shown but not editable; sent as a tie-breaker of the search (R1.7). */
  poster: string;
  postDate: string;
  /** Optional `HH:MM` in the browser time zone; empty means "no time". */
  postTime: string;
  /** Raw post age shown next to the date (display only). */
  postAge: string;
  categoryTarget: CategoryTarget;
  /** Forum category label (displayed, sent so that a rule's client category applies). */
  categoryLabel: string;
  /** Optional; never prefilled, never stored; only ever lives in this form state. */
  referencePassword: string;
}

export const EMPTY_FORM: GrabFormValues = {
  subject: "",
  groups: "",
  title: "",
  poster: "",
  postDate: "",
  postTime: "",
  postAge: "",
  categoryTarget: "none",
  categoryLabel: "",
  referencePassword: "",
};

/** Prefill from the parser output. The reference password is never touched. */
export function applyParsedFields(
  current: GrabFormValues,
  fields: ParsedFields,
): GrabFormValues {
  // An absolute timestamp wins: its local day can differ from the (UTC) `post_date`.
  let postDate = fields.post_date ?? "";
  let postTime = "";
  if (fields.post_timestamp !== null && fields.post_timestamp !== undefined) {
    const local = localDayAndTime(fields.post_timestamp);
    postDate = formatPostDay(local.day);
    postTime = formatPostTime(local.time);
  } else if (fields.post_time && parsePostTime(fields.post_time)) {
    postTime = fields.post_time;
  }
  return {
    ...current,
    subject: fields.subject ?? "",
    groups: fields.groups.join("\n"),
    title: fields.title ?? "",
    poster: fields.poster ?? "",
    postDate,
    postTime,
    postAge: fields.post_age ?? "",
    categoryTarget: fields.category_target ?? "none",
    categoryLabel: fields.category_label ?? "",
  };
}

export type FormField =
  | "subject"
  | "groups"
  | "title"
  | "postDate"
  | "postTime"
  | "categoryLabel"
  | "referencePassword";

export type FormIssue =
  | TextIssue
  | "invalid_group"
  | "too_many_groups"
  | "invalid_date"
  | "invalid_time"
  | "future_date";

export type FormErrors = Partial<Record<FormField, FormIssue>>;

/** Validation that mirrors R1.1, R1.3, R1.5, R2.x and R4.4. */
export function validateForm(values: GrabFormValues, now: Date): FormErrors {
  const errors: FormErrors = {};

  const subject = checkTextField(values.subject, true);
  if (subject) errors.subject = subject;

  const parsedGroups = parseGroupsInput(values.groups);
  if (parsedGroups.invalid.length > 0) errors.groups = "invalid_group";
  else if (parsedGroups.groups.length === 0) errors.groups = "required";
  else if (parsedGroups.tooMany) errors.groups = "too_many_groups";

  const title = checkTextField(values.title, false);
  if (title) errors.title = title;

  const label = checkTextField(values.categoryLabel, false);
  if (label) errors.categoryLabel = label;

  if (values.postDate.trim() === "") {
    errors.postDate = "required";
  } else {
    const day = parsePostDay(values.postDate);
    if (day === null) errors.postDate = "invalid_date";
    else if (isFutureDay(day, now)) errors.postDate = "future_date";
  }

  if (values.postTime.trim() !== "" && parsePostTime(values.postTime) === null) {
    errors.postTime = "invalid_time";
  }

  // The password is optional. When filled it is checked as typed (no trimming); a blank value
  // counts as "no password" and is not sent.
  const password = values.referencePassword;
  if (password.trim() !== "") {
    if (charLength(password) > MAX_FIELD_LENGTH) errors.referencePassword = "too_long";
    else if (hasControlChars(password)) errors.referencePassword = "control_chars";
  }

  return errors;
}

export function isFormValid(values: GrabFormValues, now: Date): boolean {
  return Object.keys(validateForm(values, now)).length === 0;
}

/** Build the POST /api/queue body. Call only on a valid form. */
export function buildRunRequest(values: GrabFormValues): RunRequestBody {
  const subject = values.subject.trim();
  const label = values.categoryLabel.trim();
  const body: RunRequestBody = {
    subject,
    groups: parseGroupsInput(values.groups).groups,
    title: values.title.trim() === "" ? subject : values.title.trim(),
    post_date: values.postDate.trim(),
    category_target: values.categoryTarget,
    category_label: label === "" ? null : label,
  };
  // The timestamp is sent only with a valid time and day; otherwise the whole day is searched.
  const day = parsePostDay(values.postDate);
  const time = parsePostTime(values.postTime);
  if (day && time) body.post_timestamp = localTimestamp(day, time);
  // Optional: the field is omitted (never an empty string) when no password was entered.
  if (values.referencePassword.trim() !== "") body.reference_password = values.referencePassword;
  // The poster only breaks ties (R1.7): it is sent when usable and left out when it is not.
  const poster = values.poster.trim();
  if (poster !== "" && checkTextField(poster, false) === null) body.poster = poster;
  return body;
}

/** Dictionary key of the hint shown for each parser warning. */
export const WARNING_HINT_KEYS: Record<ParseWarning, PlainMessageKey> = {
  nzblnk_invalid: "warning.nzblnk_invalid",
  groups_partially_invalid: "warning.groups_partially_invalid",
  post_age_invalid: "warning.post_age_invalid",
  post_date_invalid: "warning.post_date_invalid",
  post_date_in_future: "warning.post_date_in_future",
  post_time_from_age: "warning.post_time_from_age",
  category_unresolved: "warning.category_unresolved",
  field_invalid: "warning.field_invalid",
  subject_ambiguous_characters: "warning.subject_ambiguous_characters",
  field_emptied_by_exclusions: "warning.field_emptied_by_exclusions",
  password_from_nzblnk: "warning.password_from_nzblnk",
  nzblnk_password_invalid: "warning.nzblnk_password_invalid",
  password_from_label: "warning.password_from_label",
  password_label_invalid: "warning.password_label_invalid",
};
