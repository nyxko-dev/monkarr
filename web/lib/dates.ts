/**
 * Post day helpers. They mirror the server (api/app/search_window.py):
 * R1.5 strict `DD.MM.YYYY` and R4.4 "not later than the UTC day of now plus one day".
 */

export interface PostDay {
  year: number;
  month: number;
  day: number;
}

// Same shape as the binary's own check and the server's `_POST_DAY_RE`.
const POST_DAY_RE = /^[0-3]\d\.[0-1]\d\.(?:19|20)\d\d$/;

/** Strictly parse `DD.MM.YYYY` (two-digit day and month, real calendar date) or return null. */
export function parsePostDay(text: string): PostDay | null {
  const value = text.trim();
  if (!POST_DAY_RE.test(value)) return null;
  const day = Number(value.slice(0, 2));
  const month = Number(value.slice(3, 5));
  const year = Number(value.slice(6, 10));
  const check = new Date(Date.UTC(year, month - 1, day));
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day };
}

export function formatPostDay(day: PostDay): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(day.day)}.${two(day.month)}.${day.year}`;
}

function dayNumber(day: PostDay): number {
  return Date.UTC(day.year, day.month - 1, day.day);
}

const DAY_MS = 86_400_000;

/**
 * True if `day` is after the UTC day of `now` plus one day of tolerance
 * (the user's local day can be ahead of UTC; R4.4).
 */
export function isFutureDay(day: PostDay, now: Date): boolean {
  const utcToday = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return dayNumber(day) > utcToday + DAY_MS;
}
