/**
 * User-facing messages for API errors and diagnostics, in the active language.
 *
 * Server messages are English and fixed (they never echo user input); the UI maps the stable
 * `code` to a dictionary text (`error.code.*`) and never displays the raw server message.
 * Every function takes the translator of the active language (`useI18n()`), English by default.
 */
import { ENGLISH, type Translator } from "@/lib/i18n/translate";
import type { ConnectionDiagnostic, ValidationDetail } from "./types";
import { ApiError } from "./client";

/** Human duration for a Retry-After value, e.g. 125 → "3 minutes" / "3 minutes" (fr). */
export function formatWait(seconds: number, i18n: Translator = ENGLISH): string {
  const [unit, count] =
    seconds < 60
      ? (["second", Math.max(1, Math.ceil(seconds))] as const)
      : (["minute", Math.ceil(seconds / 60)] as const);
  return new Intl.NumberFormat(i18n.locale, {
    style: "unit",
    unit,
    unitDisplay: "long",
  }).format(count);
}

/** Label of the field a validation detail points to (last known name in `loc`). */
export function fieldLabel(loc: (string | number)[], i18n: Translator = ENGLISH): string | null {
  for (let i = loc.length - 1; i >= 0; i -= 1) {
    const part = loc[i];
    if (typeof part !== "string") continue;
    const label = i18n.lookup(`error.field.${part}`);
    if (label !== undefined) return label;
  }
  return null;
}

/**
 * One understandable line per server validation detail. `value_error` details carry the
 * server's English rule text (never the submitted value), shown as a hint.
 */
export function describeValidationDetail(detail: ValidationDetail, i18n: Translator = ENGLISH): string {
  const label = fieldLabel(detail.loc, i18n) ?? i18n.t("error.field.unknown");
  const known = i18n.lookup(`error.type.${detail.type}`);
  if (known !== undefined) return i18n.t("error.detail", { label, message: known });
  const hint = detail.msg.replace(/^Value error, /, "");
  return i18n.t("error.detailRejected", { label, hint });
}

export function describeApiError(error: unknown, i18n: Translator = ENGLISH): string {
  if (!(error instanceof ApiError)) return i18n.t("error.unexpected");
  if (error.code === "too_many_attempts") {
    const wait = error.retryAfterSeconds;
    return wait === undefined
      ? i18n.t("error.tooManyAttempts")
      : i18n.t("error.tooManyAttemptsWait", { wait: formatWait(wait, i18n) });
  }
  const known = i18n.lookup(`error.code.${error.code}`);
  if (known !== undefined) return known;
  const byStatus = i18n.lookup(`error.http.${error.status}`);
  if (byStatus !== undefined) return byStatus;
  return i18n.t("error.generic", { code: error.code });
}

/** Validation details (422) as lines in the active language; empty when there are none. */
export function describeValidationDetails(error: unknown, i18n: Translator = ENGLISH): string[] {
  if (!(error instanceof ApiError) || !error.details) return [];
  return error.details.map((detail) => describeValidationDetail(detail, i18n));
}

export function describeDiagnostic(code: ConnectionDiagnostic, i18n: Translator = ENGLISH): string {
  return i18n.lookup(`diagnostic.${code}`) ?? i18n.t("diagnostic.unknown");
}

/**
 * Reason of a 502 `nzbget_failed` in the active language (the diagnostic of the connection tests,
 * or the NZB refusal), or null when the error carries none.
 */
export function describeNzbgetReason(error: unknown, i18n: Translator = ENGLISH): string | null {
  if (!(error instanceof ApiError) || error.code !== "nzbget_failed" || !error.diagnostic) return null;
  if (error.diagnostic === "rejected") return i18n.lookup("diagnostic.rejected") ?? i18n.t("diagnostic.unknown");
  return describeDiagnostic(error.diagnostic as ConnectionDiagnostic, i18n);
}

/** Headline + detail lines of a failed request, in the active language. */
export function describeProblem(
  error: unknown,
  i18n: Translator = ENGLISH,
): { message: string; details: string[] } {
  return { message: describeApiError(error, i18n), details: describeValidationDetails(error, i18n) };
}
