/**
 * Post time helpers. The user types the post day and time in the BROWSER's local time zone; the
 * API receives a Unix timestamp (seconds, UTC). Pure functions: the zone is the one of the
 * running JS engine (`TZ` in Node tests).
 */
import type { PostDay } from "@/lib/dates";

/** `H:MM`, `HH:MM`, `HHhMM` or `HHh` (24 h clock); the range is checked separately. */
const TIME_RE = /^(\d{1,2})(?:[:hH](\d{2})|[hH])$/;

export interface PostTime {
  hour: number;
  minute: number;
}

const two = (n: number) => String(n).padStart(2, "0");

/**
 * Parse a 24 h time typed by the user: `H:MM`, `HH:MM`, `HHhMM` or `HHh` (minutes 0).
 * Valid range 00:00 to 23:59; anything else (AM/PM, `24:00`, `12:60`) returns null.
 */
export function parsePostTime(text: string): PostTime | null {
  const match = TIME_RE.exec(text.trim());
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = match[2] === undefined ? 0 : Number(match[2]);
  if (hour > 23 || minute > 59) return null;
  return { hour, minute };
}

/** Canonical `HH:MM` of a typed time, or the text unchanged when it is not a valid time. */
export function normalizePostTime(text: string): string {
  const time = parsePostTime(text);
  return time ? formatPostTime(time) : text;
}

export function formatPostTime(time: PostTime): string {
  return `${two(time.hour)}:${two(time.minute)}`;
}

/**
 * Unix timestamp (integer seconds) of a local day and time.
 *
 * Daylight saving time is left to the JS `Date` normalization: a wall-clock time that does not
 * exist (spring forward gap) is moved forward by the gap (02:30 becomes 03:30), and an ambiguous
 * one (fall back overlap) resolves to its first occurrence (the earlier instant, in summer
 * time). The search covers +-1 h around the result, so the one-hour shift stays inside it.
 */
export function localTimestamp(day: PostDay, time: PostTime): number {
  const date = new Date(day.year, day.month - 1, day.day, time.hour, time.minute, 0, 0);
  return Math.floor(date.getTime() / 1000);
}

/** Local day and time of a Unix timestamp (seconds), in the browser's zone. */
export function localDayAndTime(timestamp: number): { day: PostDay; time: PostTime } {
  const date = new Date(timestamp * 1000);
  return {
    day: { year: date.getFullYear(), month: date.getMonth() + 1, day: date.getDate() },
    time: { hour: date.getHours(), minute: date.getMinutes() },
  };
}

/** Unix timestamp (integer seconds) of a day and time read as UTC. */
export function utcTimestamp(day: PostDay, time: PostTime): number {
  return Math.floor(Date.UTC(day.year, day.month - 1, day.day, time.hour, time.minute) / 1000);
}

/** Timestamp of a typed day and time: read as UTC when `utc`, else in the browser's zone (R4.6). */
export function postTimestamp(day: PostDay, time: PostTime, utc: boolean): number {
  return utc ? utcTimestamp(day, time) : localTimestamp(day, time);
}

/** UTC day and time of a Unix timestamp (seconds). */
export function utcDayAndTime(timestamp: number): { day: PostDay; time: PostTime } {
  const date = new Date(timestamp * 1000);
  return {
    day: { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate() },
    time: { hour: date.getUTCHours(), minute: date.getUTCMinutes() },
  };
}

/** Day and time of a timestamp as typed in the fields: UTC when `utc`, else browser zone. */
export function dayAndTimeAt(
  timestamp: number,
  utc: boolean,
): { day: PostDay; time: PostTime } {
  return utc ? utcDayAndTime(timestamp) : localDayAndTime(timestamp);
}

/** Browser time zone name (IANA, e.g. `Europe/Zurich`), `UTC` when the engine does not tell. */
export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

/** `+01:00` style UTC offset of the browser zone at `date`. */
export function utcOffsetLabel(date: Date): string {
  const minutes = -date.getTimezoneOffset();
  const sign = minutes < 0 ? "-" : "+";
  const abs = Math.abs(minutes);
  return `${sign}${two(Math.floor(abs / 60))}:${two(abs % 60)}`;
}

export interface SearchWindowHint {
  from: string;
  to: string;
  zone: string;
  /** `UTC+01:00` */
  offset: string;
}

/** Margins in hours around the post time (R4.6); the defaults are 1 h on each side. */
export interface HourMargins {
  back: number;
  forward: number;
}

/**
 * Wall-clock bounds (time - back .. time + forward, wrapping over midnight) and zone shown to
 * the user. `from` / `to` are only meaningful when the range is shorter than a day; the caller
 * checks `back + forward < 24` before showing them.
 */
export function searchWindowHint(
  day: PostDay | null,
  time: PostTime,
  now: Date,
  margins: HourMargins = { back: 1, forward: 1 },
): SearchWindowHint {
  const at = day ? new Date(day.year, day.month - 1, day.day, time.hour, time.minute) : now;
  const total = time.hour * 60 + time.minute;
  const wrap = (m: number) => ((m % 1440) + 1440) % 1440;
  const label = (m: number) => formatPostTime({ hour: Math.floor(m / 60), minute: m % 60 });
  return {
    from: label(wrap(total - margins.back * 60)),
    to: label(wrap(total + margins.forward * 60)),
    zone: browserTimeZone(),
    offset: `UTC${utcOffsetLabel(at)}`,
  };
}

export interface WindowLines {
  /** Bounds in the browser zone; null when that zone is UTC at that moment (one line only). */
  browser: { from: string; to: string; offset: string } | null;
  utc: { from: string; to: string };
}

/**
 * Bounds of the window (time - back .. time + forward) in the browser zone and in UTC, for the
 * hint under the post time. The typed day and time are read in UTC when `utc`, else in the
 * browser zone; without a valid day, today (in that zone) stands in. Computed on the absolute
 * instant, so daylight saving shifts and midnight wraps come out right.
 */
export function searchWindowLines(
  day: PostDay | null,
  time: PostTime,
  utc: boolean,
  now: Date,
  margins: HourMargins,
): WindowLines {
  const today: PostDay = utc
    ? { year: now.getUTCFullYear(), month: now.getUTCMonth() + 1, day: now.getUTCDate() }
    : { year: now.getFullYear(), month: now.getMonth() + 1, day: now.getDate() };
  const instant = postTimestamp(day ?? today, time, utc);
  const at = (hours: number) => new Date((instant + hours * 3600) * 1000);
  const from = at(-margins.back);
  const to = at(margins.forward);
  const local = (d: Date) => formatPostTime({ hour: d.getHours(), minute: d.getMinutes() });
  const inUtc = (d: Date) => formatPostTime({ hour: d.getUTCHours(), minute: d.getUTCMinutes() });
  const offset = utcOffsetLabel(new Date(instant * 1000));
  return {
    browser: offset === "+00:00" ? null : { from: local(from), to: local(to), offset: `UTC${offset}` },
    utc: { from: inUtc(from), to: inUtc(to) },
  };
}
