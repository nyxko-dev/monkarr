/**
 * NZB files provided on the new download page (ADR 0018): recognition, reading in memory,
 * the form of step 2 for an NZB and the body of `POST /api/queue/nzb`.
 */
import type { CategoryTarget, NzbInspection, NzbQueueRequestBody } from "@/lib/api/types";
import { checkTextField, charLength, hasControlChars, MAX_FIELD_LENGTH, type TextIssue } from "@/lib/validation";

/** Largest NZB accepted (16 MiB), mirrored from the server (R22.2). */
export const MAX_NZB_BYTES = 16 * 1024 * 1024;

const NZB_TYPES = ["application/x-nzb", "application/nzb"];

/** A file is an NZB by its `.nzb` name or its NZB media type. */
export function isNzbFile(file: Pick<File, "name" | "type">): boolean {
  return file.name.toLowerCase().endsWith(".nzb") || NZB_TYPES.includes(file.type);
}

export type NzbReadIssue = "too_large" | "empty";

/** Base64 of bytes, by chunks (a large NZB would overflow `String.fromCharCode(...all)`). */
export function toBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

/** Read an NZB file in memory as base64 (never stored in the browser). */
export async function readNzbFile(file: File): Promise<{ base64: string } | { issue: NzbReadIssue }> {
  if (file.size > MAX_NZB_BYTES) return { issue: "too_large" };
  if (file.size === 0) return { issue: "empty" };
  const bytes = new Uint8Array(await file.arrayBuffer());
  return { base64: toBase64(bytes) };
}

/** Fields of step 2 for an NZB file. */
export interface NzbFormValues {
  /** Release name, sent as the NZB title to the download client. Mandatory. */
  title: string;
  /** Optional; prefilled from the NZB or its file name, never stored in the browser. */
  referencePassword: string;
  categoryTarget: CategoryTarget;
  /** Category label of the NZB (display, and sent so that a rule's client category applies). */
  categoryLabel: string;
}

export type NzbFormField = "title" | "referencePassword";
export type NzbFormErrors = Partial<Record<NzbFormField, TextIssue>>;

/** Prefill from the inspection answer. */
export function nzbFormFrom(inspection: NzbInspection): NzbFormValues {
  return {
    title: inspection.release,
    referencePassword: inspection.reference_password ?? "",
    categoryTarget: inspection.category_target,
    categoryLabel: inspection.category_label ?? "",
  };
}

/** Same rules as the server: a release is mandatory, the password optional (R22.8). */
export function validateNzbForm(values: NzbFormValues): NzbFormErrors {
  const errors: NzbFormErrors = {};
  const title = checkTextField(values.title, true);
  if (title) errors.title = title;
  const password = values.referencePassword;
  if (password.trim() !== "") {
    if (charLength(password) > MAX_FIELD_LENGTH) errors.referencePassword = "too_long";
    else if (hasControlChars(password)) errors.referencePassword = "control_chars";
  }
  return errors;
}

/** Body of `POST /api/queue/nzb`. Call only on a valid form. */
export function buildNzbRequest(
  values: NzbFormValues,
  nzb: { base64: string; filename: string | null },
  priority: boolean,
): NzbQueueRequestBody {
  const label = values.categoryLabel.trim();
  const body: NzbQueueRequestBody = {
    nzb: nzb.base64,
    filename: nzb.filename,
    title: values.title.trim(),
    category_target: values.categoryTarget,
    category_label: label === "" ? null : label,
    priority,
  };
  if (values.referencePassword.trim() !== "") body.reference_password = values.referencePassword;
  return body;
}
