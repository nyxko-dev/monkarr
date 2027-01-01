/** Locale-aware display formats for the NZB review step. */

const BYTE_UNITS = ["byte", "kilobyte", "megabyte", "gigabyte", "terabyte"] as const;

/** Binary size (1024 steps) with the unit symbol of the locale: "4.37 GB" / "4,37 Go". */
export function formatBytes(bytes: number, locale: string): string {
  let value = Math.max(0, bytes);
  let index = 0;
  while (value >= 1024 && index < BYTE_UNITS.length - 1) {
    value /= 1024;
    index += 1;
  }
  return new Intl.NumberFormat(locale, {
    style: "unit",
    unit: BYTE_UNITS[index],
    unitDisplay: "short",
    maximumFractionDigits: index === 0 ? 0 : 2,
  }).format(value);
}

/**
 * An ISO UTC instant shown in the time zone of the browser (or `timeZone` when given), with the
 * zone name so the reader knows which clock it is: "Dec 10, 2026, 09:30 AM GMT+1".
 */
export function formatLocalDateTime(iso: string, locale: string, timeZone?: string): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
    ...(timeZone === undefined ? {} : { timeZone }),
  }).format(date);
}

const RATE_UNITS = BYTE_UNITS.map((unit) => `${unit}-per-second`);

/** Transfer speed in bytes per second, with the unit of the locale: "12.4 MB/s" / "12,4 Mo/s". */
export function formatRate(bytesPerSecond: number, locale: string): string {
  let value = Math.max(0, bytesPerSecond);
  let index = 0;
  while (value >= 1024 && index < RATE_UNITS.length - 1) {
    value /= 1024;
    index += 1;
  }
  return new Intl.NumberFormat(locale, {
    style: "unit",
    unit: RATE_UNITS[index],
    unitDisplay: "short",
    maximumFractionDigits: index === 0 ? 0 : 1,
  }).format(value);
}

/** Duration in whole seconds as at most three units: "1h 12m 5s" / "1 h 12 min 5 s"; "0s" for zero. */
export function formatDuration(totalSeconds: number, locale: string): string {
  const rest = Math.max(0, Math.round(totalSeconds));
  const parts: Array<[number, "day" | "hour" | "minute" | "second"]> = [
    [Math.floor(rest / 86400), "day"],
    [Math.floor((rest % 86400) / 3600), "hour"],
    [Math.floor((rest % 3600) / 60), "minute"],
    [rest % 60, "second"],
  ];
  const shown = parts.filter(([count]) => count > 0).slice(0, 3);
  if (shown.length === 0) shown.push([0, "second"]);
  return shown
    .map(([count, unit]) =>
      new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "narrow" }).format(count),
    )
    .join(" ");
}

/** A per-mille value (0 to 1000) as a percentage with at most one decimal: "99.5%" / "99,5 %". */
export function formatPermille(permille: number, locale: string): string {
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(
    Math.min(1000, Math.max(0, permille)) / 1000,
  );
}
