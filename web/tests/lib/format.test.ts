import { describe, expect, it } from "vitest";

import {
  formatBytes,
  formatDuration,
  formatLocalDateTime,
  formatPermille,
  formatRate,
} from "@/lib/format";

const GB = 1024 ** 3;

describe("formatBytes", () => {
  it("uses the English unit symbol and decimal point", () => {
    expect(formatBytes(4.37 * GB, "en")).toBe("4.37 GB");
  });
  it("uses the French unit symbol and decimal comma", () => {
    expect(formatBytes(4.37 * GB, "fr").replace(/\s/g, " ")).toBe("4,37 Go");
  });
  it("shows small sizes in bytes without decimals", () => {
    expect(formatBytes(512, "en")).toBe("512 byte");
  });
});

describe("formatLocalDateTime", () => {
  it("shows the instant in the given time zone with its name", () => {
    expect(formatLocalDateTime("2026-12-10T08:30:00Z", "en", "Europe/Zurich")).toMatch(/Dec 10, 2026.*09:30.*AM.*GMT\+1/);
  });

  it("follows the locale", () => {
    expect(formatLocalDateTime("2026-12-10T08:30:00Z", "fr", "Europe/Zurich")).toMatch(/10 déc\. 2026.*09:30.*UTC\+1/);
  });

  it("uses the time zone of the browser by default", () => {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(formatLocalDateTime("2026-12-10T08:30:00Z", "en")).toBe(formatLocalDateTime("2026-12-10T08:30:00Z", "en", zone));
  });

  it("returns null for a value that is not a date", () => {
    expect(formatLocalDateTime("not a date", "en")).toBeNull();
  });
});

describe("download progress formats", () => {
  it("formats a speed in bytes per second with the unit of the locale", () => {
    expect(formatRate(12.4 * 1024 * 1024, "en")).toBe("12.4 MB/s");
    expect(formatRate(12.4 * 1024 * 1024, "fr")).toMatch(/^12,4\sMo\/s$/);
  });

  it("formats a slow speed in bytes per second", () => {
    expect(formatRate(512, "en")).toBe("512 byte/s");
  });

  it("formats a duration with at most three units", () => {
    expect(formatDuration(3723, "en")).toBe("1h 2m 3s");
    expect(formatDuration(45, "en")).toBe("45s");
    expect(formatDuration(0, "en")).toBe("0s");
    expect(formatDuration(90061, "en")).toBe("1d 1h 1m");
  });

  it("formats a duration in French", () => {
    expect(formatDuration(3723, "fr")).toMatch(/^1\s?h 2\s?min 3\s?s$/);
  });

  it("formats a per-mille value as a percentage, clamped to 0..100", () => {
    expect(formatPermille(995, "en")).toBe("99.5%");
    expect(formatPermille(1000, "en")).toBe("100%");
    expect(formatPermille(2000, "en")).toBe("100%");
    expect(formatPermille(995, "fr")).toMatch(/^99,5\s%$/);
  });
});
