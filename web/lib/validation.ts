/**
 * Client-side mirror of the server's field rules (R1.3, R2.x). The server stays the
 * authority: these checks only avoid a round trip and enable/disable the launch button.
 */

export const MAX_FIELD_LENGTH = 300; // R1.3
export const MAX_GROUPS = 10; // R2.4
export const MAX_SOURCE_TEXT_LENGTH = 20_000; // R1.3 (pasted text)
export const MIN_PASSWORD_LENGTH = 5; // R10.6 (ADR 0005)
export const MAX_PASSWORD_LENGTH = 300; // R10.6

const SHORT_PREFIX = "a.b.";
const LONG_PREFIX = "alt.binaries.";
// R2.2: dot-separated components, at least two.
const GROUP_RE = /^[a-z0-9][a-z0-9+_-]*(?:\.[a-z0-9+_-]+)+$/;
// Unicode "Cc" (control) category, as checked by the server (`unicodedata.category == "Cc"`).
const CONTROL_RE = /\p{Cc}/u;
const GROUP_SEPARATORS_RE = /[\s,;]+/;

/** Length in code points (the server counts Python characters, not UTF-16 units). */
export function charLength(value: string): number {
  let count = 0;
  for (const _ of value) count += 1;
  return count;
}

export function hasControlChars(value: string): boolean {
  return CONTROL_RE.test(value);
}

export type TextIssue = "required" | "too_long" | "control_chars";

/** Single-line text field (R1.3). The server strips surrounding whitespace first, so do we. */
export function checkTextField(value: string, required: boolean): TextIssue | null {
  const trimmed = value.trim();
  if (required && trimmed === "") return "required";
  if (charLength(trimmed) > MAX_FIELD_LENGTH) return "too_long";
  if (hasControlChars(trimmed)) return "control_chars";
  return null;
}

/** R2.1 + R2.2: lowercase, expand `a.b.`, validate the shape. Returns null if invalid. */
export function normalizeGroup(raw: string): string | null {
  let name = raw.trim().toLowerCase();
  if (name.startsWith(SHORT_PREFIX)) name = LONG_PREFIX + name.slice(SHORT_PREFIX.length);
  if (charLength(name) > MAX_FIELD_LENGTH || !GROUP_RE.test(name)) return null;
  return name;
}

export interface GroupsParse {
  /** Valid groups, normalized and deduplicated in order of first appearance (R2.3). */
  groups: string[];
  /** Tokens that are not valid group names (R2.5: an error on manual entry). */
  invalid: string[];
  tooMany: boolean;
}

/** Split free text (one per line, or separated by spaces/commas/semicolons) into groups. */
export function parseGroupsInput(text: string): GroupsParse {
  const groups: string[] = [];
  const invalid: string[] = [];
  for (const token of text.split(GROUP_SEPARATORS_RE)) {
    if (token === "") continue;
    const normalized = normalizeGroup(token);
    if (normalized === null) {
      if (!invalid.includes(token)) invalid.push(token);
    } else if (!groups.includes(normalized)) {
      groups.push(normalized);
    }
  }
  return { groups, invalid, tooMany: groups.length > MAX_GROUPS };
}

export type PasswordIssue =
  | "required"
  | "too_short"
  | "too_long"
  | "control_chars"
  | "mismatch"
  | "unchanged";

/** New admin password policy (R10.6), checked before sending. */
export function checkNewPassword(
  current: string,
  next: string,
  confirm: string,
): PasswordIssue | null {
  if (next === "") return "required";
  const length = charLength(next);
  if (length < MIN_PASSWORD_LENGTH) return "too_short";
  if (length > MAX_PASSWORD_LENGTH) return "too_long";
  if (hasControlChars(next)) return "control_chars";
  if (next !== confirm) return "mismatch";
  if (next === current) return "unchanged";
  return null;
}

export type SourceTextIssue = "too_long" | "control_chars";

/** Pasted forum text (R1.3): up to 20,000 chars, line breaks and tabs allowed. */
export function checkSourceText(text: string): SourceTextIssue | null {
  if (charLength(text) > MAX_SOURCE_TEXT_LENGTH) return "too_long";
  // Same allowance as the server: only \n, \r and \t among the control characters.
  for (const ch of text) {
    if (CONTROL_RE.test(ch) && ch !== "\n" && ch !== "\r" && ch !== "\t") return "control_chars";
  }
  return null;
}
