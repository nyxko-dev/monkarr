import { describe, expect, it } from "vitest";

import { formatPostDay, isFutureDay, parsePostDay } from "@/lib/dates";

// Mirrors R1.5 (strict DD.MM.YYYY) and R4.4 (future tolerance).

describe("parsePostDay (R1.5)", () => {
  it("reads a valid DD.MM.YYYY date", () => {
    expect(parsePostDay("05.12.2025")).toEqual({ year: 2025, month: 12, day: 5 });
  });

  it("refuses a one-digit day or month", () => {
    expect(parsePostDay("5.12.2025")).toBeNull();
    expect(parsePostDay("05.2.2025")).toBeNull();
  });

  it("refuses other separators and orders", () => {
    expect(parsePostDay("05/12/2025")).toBeNull();
    expect(parsePostDay("2025-12-05")).toBeNull();
  });

  it("refuses an impossible calendar date", () => {
    expect(parsePostDay("31.02.2025")).toBeNull();
    expect(parsePostDay("00.01.2025")).toBeNull();
    expect(parsePostDay("10.13.2025")).toBeNull();
  });

  it("accepts 29 February only in a leap year", () => {
    expect(parsePostDay("29.02.2024")).not.toBeNull();
    expect(parsePostDay("29.02.2025")).toBeNull();
  });

  it("refuses years outside 19xx/20xx", () => {
    expect(parsePostDay("01.01.1899")).toBeNull();
    expect(parsePostDay("01.01.2100")).toBeNull();
  });

  it("tolerates surrounding spaces", () => {
    expect(parsePostDay("  05.12.2025 ")).not.toBeNull();
  });

  it("round-trips through formatPostDay", () => {
    expect(formatPostDay({ year: 2025, month: 3, day: 7 })).toBe("07.03.2025");
  });
});

describe("isFutureDay (R4.4)", () => {
  const now = new Date("2026-01-15T12:00:00Z");

  it("accepts today", () => {
    expect(isFutureDay({ year: 2026, month: 1, day: 15 }, now)).toBe(false);
  });

  it("accepts tomorrow (time zone tolerance)", () => {
    expect(isFutureDay({ year: 2026, month: 1, day: 16 }, now)).toBe(false);
  });

  it("refuses the day after tomorrow", () => {
    expect(isFutureDay({ year: 2026, month: 1, day: 17 }, now)).toBe(true);
  });

  it("uses the UTC day, not the local one", () => {
    const lateUtc = new Date("2026-01-15T23:30:00Z");
    expect(isFutureDay({ year: 2026, month: 1, day: 16 }, lateUtc)).toBe(false);
    expect(isFutureDay({ year: 2026, month: 1, day: 17 }, lateUtc)).toBe(true);
  });

  it("accepts a past day", () => {
    expect(isFutureDay({ year: 2025, month: 12, day: 5 }, now)).toBe(false);
  });
});
