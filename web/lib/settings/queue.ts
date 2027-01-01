/** Settings > Queue form (ADR 0013): how many days finished entries are kept with their logs. */
import type { QueueSettings } from "@/lib/api/types";

export const MIN_HISTORY_DAYS = 1;
export const MAX_HISTORY_DAYS = 365;

export type QueueSettingsIssue = "invalid_history_days";

export interface QueueFormValues {
  historyDays: string;
}

export function queueFormFrom(settings: QueueSettings): QueueFormValues {
  return { historyDays: String(settings.history_days) };
}

/** A whole number of days from 1 to 365, or null. */
export function parseHistoryDays(text: string): number | null {
  if (!/^\d{1,4}$/.test(text.trim())) return null;
  const value = Number.parseInt(text, 10);
  return value >= MIN_HISTORY_DAYS && value <= MAX_HISTORY_DAYS ? value : null;
}

export function validateQueueSettings(values: QueueFormValues): Partial<Record<keyof QueueFormValues, QueueSettingsIssue>> {
  return parseHistoryDays(values.historyDays) === null ? { historyDays: "invalid_history_days" } : {};
}

/** Only a changed value is sent (partial update). */
export function buildQueueUpdate(values: QueueFormValues, saved: QueueSettings): Partial<QueueSettings> {
  const days = parseHistoryDays(values.historyDays);
  return days !== null && days !== saved.history_days ? { history_days: days } : {};
}
