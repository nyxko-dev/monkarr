import { afterEach, describe, expect, it } from "vitest";

import {
  browserTimeZone,
  localDayAndTime,
  localTimestamp,
  normalizePostTime,
  parsePostTime,
  dayAndTimeAt,
  postTimestamp,
  searchWindowHint,
  searchWindowLines,
  utcDayAndTime,
  utcTimestamp,
} from "@/lib/grab/time";

const ORIGINAL_TZ = process.env.TZ;
const useZone = (zone: string) => {
  process.env.TZ = zone;
};
afterEach(() => {
  process.env.TZ = ORIGINAL_TZ;
});

describe("parsePostTime", () => {
  it("accepts a 24 h HH:MM time", () => {
    expect(parsePostTime("07:05")).toEqual({ hour: 7, minute: 5 });
    expect(parsePostTime("23:59")).toEqual({ hour: 23, minute: 59 });
  });

  it("accepts a single-digit hour", () => {
    expect(parsePostTime("9:05")).toEqual({ hour: 9, minute: 5 });
  });

  it("accepts the HHhMM and HHh forms", () => {
    expect(parsePostTime("12h30")).toEqual({ hour: 12, minute: 30 });
    expect(parsePostTime("7h")).toEqual({ hour: 7, minute: 0 });
  });

  it("accepts 00:00 and 23:45", () => {
    expect(parsePostTime("00:00")).toEqual({ hour: 0, minute: 0 });
    expect(parsePostTime("23:45")).toEqual({ hour: 23, minute: 45 });
  });

  it("rejects out-of-range times", () => {
    for (const bad of ["24:00", "12:60", "24h"]) expect(parsePostTime(bad), bad).toBeNull();
  });

  it("rejects 12-hour and malformed times", () => {
    for (const bad of ["7pm", "7:05 PM", "", "12:30:15", "12:3", "abc", "12:"]) {
      expect(parsePostTime(bad), bad).toBeNull();
    }
  });
});

describe("normalizePostTime", () => {
  it("pads a single-digit hour", () => {
    expect(normalizePostTime("9:05")).toBe("09:05");
  });

  it("rewrites HHhMM as HH:MM", () => {
    expect(normalizePostTime("12h30")).toBe("12:30");
  });

  it("leaves an invalid text unchanged so that the field error stays", () => {
    expect(normalizePostTime("24:00")).toBe("24:00");
  });
});

describe("localTimestamp", () => {
  const DAY = { year: 2025, month: 12, day: 5 };

  it("reads the time in the browser zone (winter, UTC+1)", () => {
    useZone("Europe/Zurich");
    expect(localTimestamp(DAY, { hour: 8, minute: 30 })).toBe(Date.UTC(2025, 11, 5, 7, 30) / 1000);
  });

  it("follows another browser zone (UTC-5)", () => {
    useZone("America/New_York");
    expect(localTimestamp(DAY, { hour: 8, minute: 30 })).toBe(Date.UTC(2025, 11, 5, 13, 30) / 1000);
  });

  it("uses the summer offset in summer (UTC+2)", () => {
    useZone("Europe/Zurich");
    expect(localTimestamp({ year: 2025, month: 7, day: 1 }, { hour: 8, minute: 30 })).toBe(
      Date.UTC(2025, 6, 1, 6, 30) / 1000,
    );
  });

  it("returns an integer number of seconds", () => {
    expect(Number.isInteger(localTimestamp(DAY, { hour: 1, minute: 1 }))).toBe(true);
  });

  it("moves a non-existent spring-forward time ahead by the gap (02:30 becomes 03:30)", () => {
    useZone("Europe/Zurich");
    const ts = localTimestamp({ year: 2025, month: 3, day: 30 }, { hour: 2, minute: 30 });
    expect(ts).toBe(Date.UTC(2025, 2, 30, 1, 30) / 1000); // 03:30 CEST
  });

  it("resolves an ambiguous fall-back time to its first occurrence (summer time)", () => {
    useZone("Europe/Zurich");
    const ts = localTimestamp({ year: 2025, month: 10, day: 26 }, { hour: 2, minute: 30 });
    expect(ts).toBe(Date.UTC(2025, 9, 26, 0, 30) / 1000); // 02:30 CEST
  });
});

describe("localDayAndTime", () => {
  it("converts a timestamp to the local day and time", () => {
    useZone("Europe/Zurich");
    expect(localDayAndTime(Date.UTC(2025, 11, 5, 7, 30) / 1000)).toEqual({
      day: { year: 2025, month: 12, day: 5 },
      time: { hour: 8, minute: 30 },
    });
  });

  it("can land on another day than the UTC one", () => {
    useZone("Europe/Zurich");
    expect(localDayAndTime(Date.UTC(2025, 11, 5, 23, 30) / 1000).day.day).toBe(6);
  });
});

describe("searchWindowHint", () => {
  it("gives the bounds one hour either side and the zone offset", () => {
    useZone("Europe/Zurich");
    const hint = searchWindowHint({ year: 2025, month: 12, day: 5 }, { hour: 8, minute: 30 }, new Date());
    expect(hint).toEqual({ from: "07:30", to: "09:30", zone: "Europe/Zurich", offset: "UTC+01:00" });
  });

  it("wraps over midnight", () => {
    const hint = searchWindowHint(null, { hour: 0, minute: 15 }, new Date());
    expect([hint.from, hint.to]).toEqual(["23:15", "01:15"]);
  });

  it("uses the offset of the post date (summer)", () => {
    useZone("Europe/Zurich");
    const hint = searchWindowHint({ year: 2025, month: 7, day: 1 }, { hour: 8, minute: 0 }, new Date());
    expect(hint.offset).toBe("UTC+02:00");
  });

  it("names the browser time zone", () => {
    useZone("America/New_York");
    expect(browserTimeZone()).toBe("America/New_York");
  });
});

describe("UTC reading of the typed day and time (R4.13)", () => {
  const DAY = { year: 2025, month: 12, day: 5 };

  it("reads the day and time as UTC whatever the browser zone", () => {
    useZone("America/New_York");
    expect(utcTimestamp(DAY, { hour: 8, minute: 30 })).toBe(Date.UTC(2025, 11, 5, 8, 30) / 1000);
  });

  it("postTimestamp reads UTC when asked", () => {
    useZone("Europe/Zurich");
    expect(postTimestamp(DAY, { hour: 8, minute: 30 }, true)).toBe(Date.UTC(2025, 11, 5, 8, 30) / 1000);
  });

  it("postTimestamp reads the browser zone otherwise", () => {
    useZone("Europe/Zurich");
    expect(postTimestamp(DAY, { hour: 8, minute: 30 }, false)).toBe(Date.UTC(2025, 11, 5, 7, 30) / 1000);
  });

  it("a UTC time has no daylight saving gap (02:30 on the spring-forward day stays 02:30)", () => {
    useZone("Europe/Zurich");
    const ts = utcTimestamp({ year: 2025, month: 3, day: 30 }, { hour: 2, minute: 30 });
    expect(utcDayAndTime(ts).time).toEqual({ hour: 2, minute: 30 });
  });

  it("utcDayAndTime gives the UTC day, which can differ from the local one", () => {
    useZone("Europe/Zurich");
    const ts = Date.UTC(2025, 11, 5, 23, 30) / 1000;
    expect(utcDayAndTime(ts).day.day).toBe(5);
    expect(dayAndTimeAt(ts, false).day.day).toBe(6);
  });

  it("dayAndTimeAt goes back to the same instant in both zones (across the fall-back day)", () => {
    useZone("Europe/Zurich");
    const ts = Date.UTC(2025, 9, 26, 5, 15) / 1000; // after the change: UTC+1
    const local = dayAndTimeAt(ts, false);
    expect(local.time).toEqual({ hour: 6, minute: 15 });
    expect(postTimestamp(local.day, local.time, false)).toBe(ts);
    const utc = dayAndTimeAt(ts, true);
    expect(postTimestamp(utc.day, utc.time, true)).toBe(ts);
  });
});

describe("searchWindowLines (R4.16)", () => {
  const DAY = { year: 2025, month: 12, day: 5 };
  const MARGINS = { back: 1, forward: 1 };

  it("gives the browser zone line and the UTC line for a local time", () => {
    useZone("Europe/Zurich");
    expect(searchWindowLines(DAY, { hour: 6, minute: 17 }, false, new Date(), MARGINS)).toEqual({
      browser: { from: "05:17", to: "07:17", offset: "UTC+01:00" },
      utc: { from: "04:17", to: "06:17" },
    });
  });

  it("gives the same two lines for a UTC time (the instant differs)", () => {
    useZone("Europe/Zurich");
    expect(searchWindowLines(DAY, { hour: 6, minute: 17 }, true, new Date(), MARGINS)).toEqual({
      browser: { from: "06:17", to: "08:17", offset: "UTC+01:00" },
      utc: { from: "05:17", to: "07:17" },
    });
  });

  it("drops the browser line when the browser is UTC", () => {
    useZone("UTC");
    expect(searchWindowLines(DAY, { hour: 6, minute: 17 }, false, new Date(), MARGINS).browser).toBeNull();
  });

  it("uses the offset of the post day (summer, UTC+02:00)", () => {
    useZone("Europe/Zurich");
    const lines = searchWindowLines({ year: 2025, month: 7, day: 1 }, { hour: 8, minute: 0 }, false, new Date(), MARGINS);
    expect(lines.browser).toEqual({ from: "07:00", to: "09:00", offset: "UTC+02:00" });
    expect(lines.utc).toEqual({ from: "05:00", to: "07:00" });
  });

  it("wraps over midnight in each zone on its own", () => {
    useZone("Europe/Zurich");
    const lines = searchWindowLines(DAY, { hour: 0, minute: 30 }, false, new Date(), MARGINS);
    expect(lines.browser).toMatchObject({ from: "23:30", to: "01:30" });
    expect(lines.utc).toEqual({ from: "22:30", to: "00:30" });
  });

  it("applies the asymmetric margins", () => {
    useZone("Europe/Zurich");
    const lines = searchWindowLines(DAY, { hour: 10, minute: 0 }, false, new Date(), { back: 3, forward: 1 });
    expect(lines.browser).toMatchObject({ from: "07:00", to: "11:00" });
  });

  it("without a valid day, takes today in the chosen zone", () => {
    useZone("Europe/Zurich");
    const lines = searchWindowLines(null, { hour: 12, minute: 0 }, false, new Date("2025-07-01T10:00:00Z"), MARGINS);
    expect(lines.browser?.offset).toBe("UTC+02:00");
  });
});
