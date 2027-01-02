import { describe, expect, it } from "vitest";

import type { ParsedFields } from "@/lib/api/types";
import {
  applyParsedFields,
  buildRunRequest,
  EMPTY_FORM,
  isFormValid,
  isPostTimeUtc,
  setPostTimeUtc,
  validateForm,
  WARNING_HINT_KEYS,
  type GrabFormValues,
} from "@/lib/grab/form";

const NOW = new Date("2026-01-15T12:00:00Z");

const VALID: GrabFormValues = {
  ...EMPTY_FORM,
  subject: "SUJET-FICTIF-EXEMPLE-000",
  groups: "a.b.example",
  postDate: "05.12.2025",
  referencePassword: "fictional-pass",
};

const PARSED: ParsedFields = {
  subject: "SUJET-FICTIF-EXEMPLE-000",
  title: "Release.Fictive-EXEMPLE",
  groups: ["alt.binaries.example", "alt.binaries.example.series"],
  poster: "poster@example.invalid",
  post_age: "41 jours, 07h00m",
  post_date: "05.12.2025",
  post_timestamp: null,
  post_time: null,
  category_label: "Séries fictives",
  category_target: "sonarr",
  display_title: "La Fable Lunaire",
  languages: "FR fictif",
  source: "labels",
  warnings: [],
};

describe("form validation (R1.1, R1.3, R1.5, R2, R4.4)", () => {
  it("accepts a complete form", () => {
    expect(isFormValid(VALID, NOW)).toBe(true);
  });

  it("requires the subject (R1.1)", () => {
    expect(validateForm({ ...VALID, subject: " " }, NOW).subject).toBe("required");
  });

  it("requires at least one group (R1.1)", () => {
    expect(validateForm({ ...VALID, groups: "" }, NOW).groups).toBe("required");
  });

  it("does not require the reference password (optional)", () => {
    expect(validateForm({ ...VALID, referencePassword: "" }, NOW).referencePassword).toBeUndefined();
    expect(validateForm({ ...VALID, referencePassword: "   " }, NOW).referencePassword).toBeUndefined();
    expect(isFormValid({ ...VALID, referencePassword: "" }, NOW)).toBe(true);
  });

  it("omits reference_password from the request when it is empty or blank", () => {
    expect(buildRunRequest({ ...VALID, referencePassword: "" })).not.toHaveProperty("reference_password");
    expect(buildRunRequest({ ...VALID, referencePassword: "  " })).not.toHaveProperty("reference_password");
  });

  it("sends the reference password as typed when there is one", () => {
    expect(buildRunRequest({ ...VALID, referencePassword: " pw " }).reference_password).toBe(" pw ");
  });

  it("requires the post date (R1.1)", () => {
    expect(validateForm({ ...VALID, postDate: "" }, NOW).postDate).toBe("required");
  });

  it("refuses a malformed post date (R1.5)", () => {
    expect(validateForm({ ...VALID, postDate: "2025-12-05" }, NOW).postDate).toBe("invalid_date");
    expect(validateForm({ ...VALID, postDate: "31.02.2025" }, NOW).postDate).toBe("invalid_date");
  });

  it("refuses a post date beyond the tolerance (R4.4)", () => {
    expect(validateForm({ ...VALID, postDate: "17.01.2026" }, NOW).postDate).toBe("future_date");
    expect(validateForm({ ...VALID, postDate: "16.01.2026" }, NOW).postDate).toBeUndefined();
  });

  it("refuses an invalid group (R2.5)", () => {
    expect(validateForm({ ...VALID, groups: "a.b.example\nnope" }, NOW).groups).toBe("invalid_group");
  });

  it("refuses more than 10 groups (R2.4)", () => {
    const groups = Array.from({ length: 11 }, (_, i) => `a.b.g${i}`).join("\n");
    expect(validateForm({ ...VALID, groups }, NOW).groups).toBe("too_many_groups");
  });

  it("refuses a subject over 300 characters (R1.3)", () => {
    expect(validateForm({ ...VALID, subject: "x".repeat(301) }, NOW).subject).toBe("too_long");
  });

  it("refuses control characters in the password (R1.3)", () => {
    expect(validateForm({ ...VALID, referencePassword: "ab\u0000cd" }, NOW).referencePassword).toBe(
      "control_chars",
    );
  });
});

describe("prefill from the parser", () => {
  it("fills the fields from the parsed result", () => {
    const values = applyParsedFields(EMPTY_FORM, PARSED);
    expect(values.subject).toBe(PARSED.subject);
    expect(values.groups).toBe("alt.binaries.example\nalt.binaries.example.series");
    expect(values.postDate).toBe("05.12.2025");
    expect(values.postAge).toBe("41 jours, 07h00m");
    expect(values.categoryTarget).toBe("sonarr");
    expect(values.categoryLabel).toBe("Séries fictives");
  });

  it("never touches the reference password (R3.6)", () => {
    expect(applyParsedFields(EMPTY_FORM, PARSED).referencePassword).toBe("");
  });

  it("leaves the target on none when the category is unresolved (R5.3)", () => {
    const values = applyParsedFields(EMPTY_FORM, { ...PARSED, category_target: null });
    expect(values.categoryTarget).toBe("none");
  });
});

describe("run request", () => {
  it("sends the poster as a tie-breaker (R1.7)", () => {
    const body = buildRunRequest({ ...VALID, poster: "  poster@example.invalid " });
    expect(body.poster).toBe("poster@example.invalid");
  });

  it("leaves the poster out when there is none (R1.7)", () => {
    expect(Object.keys(buildRunRequest({ ...VALID, poster: "" }))).not.toContain("poster");
  });

  it("leaves an unusable poster out instead of failing the request (R1.7)", () => {
    const body = buildRunRequest({ ...VALID, poster: "poster\u0007@example.invalid" });
    expect(Object.keys(body)).not.toContain("poster");
  });

  it("defaults the release to the subject (R1.2)", () => {
    expect(buildRunRequest({ ...VALID, title: "" }).title).toBe(VALID.subject);
  });

  it("keeps an explicit release", () => {
    expect(buildRunRequest({ ...VALID, title: "Other.Release" }).title).toBe("Other.Release");
  });

  it("sends normalized, deduplicated groups (R2.1, R2.3)", () => {
    const body = buildRunRequest({ ...VALID, groups: "a.b.example\nalt.binaries.example" });
    expect(body.groups).toEqual(["alt.binaries.example"]);
  });

  it("sends the forum category label so a rule's NZBGet category applies (R5.4)", () => {
    const body = buildRunRequest({ ...VALID, categoryLabel: "Séries fictives", categoryTarget: "sonarr" });
    expect(body.category_label).toBe("Séries fictives");
    expect(body.category_target).toBe("sonarr");
  });

  it("sends a null label when there is none", () => {
    expect(buildRunRequest(VALID).category_label).toBeNull();
  });

  it("sends the post date as typed in DD.MM.YYYY (R1.5)", () => {
    expect(buildRunRequest(VALID).post_date).toBe("05.12.2025");
  });
});

describe("post time (optional)", () => {
  const TS = Date.UTC(2025, 11, 5, 7, 30) / 1000; // 08:30 on 05.12.2025 in Europe/Zurich

  it("accepts an empty time", () => {
    expect(validateForm({ ...VALID, postTime: "" }, NOW).postTime).toBeUndefined();
  });

  it("rejects a malformed time", () => {
    expect(validateForm({ ...VALID, postTime: "25:00" }, NOW).postTime).toBe("invalid_time");
  });

  it("includes post_timestamp in the request when a time is set", () => {
    expect(buildRunRequest({ ...VALID, postTime: "08:30" }).post_timestamp).toBe(TS);
  });

  it("keeps post_date in the request next to the timestamp", () => {
    expect(buildRunRequest({ ...VALID, postTime: "08:30" }).post_date).toBe("05.12.2025");
  });

  it("omits post_timestamp when no time is set", () => {
    expect(buildRunRequest(VALID)).not.toHaveProperty("post_timestamp");
  });

  it("prefills the local day and time from post_timestamp", () => {
    const values = applyParsedFields(EMPTY_FORM, { ...PARSED, post_timestamp: TS });
    expect([values.postDate, values.postTime]).toEqual(["05.12.2025", "08:30"]);
  });

  it("lets the timestamp's local day override post_date", () => {
    const late = Date.UTC(2025, 11, 5, 23, 30) / 1000; // 00:30 on 06.12 in Zurich
    const values = applyParsedFields(EMPTY_FORM, { ...PARSED, post_timestamp: late });
    expect([values.postDate, values.postTime]).toEqual(["06.12.2025", "00:30"]);
  });

  it("prefills the time from post_time and keeps post_date", () => {
    const values = applyParsedFields(EMPTY_FORM, { ...PARSED, post_time: "14:05" });
    expect([values.postDate, values.postTime]).toEqual(["05.12.2025", "14:05"]);
  });

  it("ignores a malformed post_time", () => {
    expect(applyParsedFields(EMPTY_FORM, { ...PARSED, post_time: "soon" }).postTime).toBe("");
  });

  it("clears a previous time when the new source has none", () => {
    const current = { ...VALID, postTime: "10:00" };
    expect(applyParsedFields(current, PARSED).postTime).toBe("");
  });

  it("has a hint key for the post_time_from_age warning", () => {
    expect(WARNING_HINT_KEYS.post_time_from_age).toBe("warning.post_time_from_age");
  });
});

describe("post time in UTC (R4.13, R4.14)", () => {
  const WITH_TIME: GrabFormValues = { ...VALID, postTime: "08:30" };
  const UTC_TS = Date.UTC(2025, 11, 5, 8, 30) / 1000;
  const LOCAL_TS = Date.UTC(2025, 11, 5, 7, 30) / 1000; // Europe/Zurich, UTC+1

  it("sends the UTC timestamp when the box is checked", () => {
    expect(buildRunRequest({ ...WITH_TIME, postTimeUtc: true }).post_timestamp).toBe(UTC_TS);
  });

  it("sends the browser-zone timestamp when the box is unchecked", () => {
    expect(buildRunRequest({ ...WITH_TIME, postTimeUtc: false }).post_timestamp).toBe(LOCAL_TS);
  });

  it("keeps the typed day as post_date in both cases", () => {
    expect(buildRunRequest({ ...WITH_TIME, postTimeUtc: true }).post_date).toBe("05.12.2025");
  });

  it("follows the saved default while the box was not chosen", () => {
    expect(buildRunRequest(WITH_TIME, true).post_timestamp).toBe(UTC_TS);
    expect(buildRunRequest(WITH_TIME, false).post_timestamp).toBe(LOCAL_TS);
  });

  it("a chosen box wins over the saved default", () => {
    expect(isPostTimeUtc({ ...WITH_TIME, postTimeUtc: false }, true)).toBe(false);
    expect(isPostTimeUtc({ ...WITH_TIME, postTimeUtc: true }, false)).toBe(true);
  });

  it("starts unchosen", () => {
    expect(EMPTY_FORM.postTimeUtc).toBeNull();
  });
});

describe("UTC box and prefilled time (R4.15)", () => {
  // 2025-12-05 23:30 UTC = 2025-12-06 00:30 in Europe/Zurich: the day changes with the zone.
  const INSTANT = Date.UTC(2025, 11, 5, 23, 30) / 1000;
  const STAMPED: ParsedFields = { ...PARSED, post_timestamp: INSTANT };

  it("writes an exact timestamp in the browser zone when the box is unchecked", () => {
    const values = applyParsedFields(EMPTY_FORM, STAMPED, false);
    expect([values.postDate, values.postTime]).toEqual(["06.12.2025", "00:30"]);
  });

  it("writes an exact timestamp in UTC when the box is checked", () => {
    const values = applyParsedFields(EMPTY_FORM, STAMPED, true);
    expect([values.postDate, values.postTime]).toEqual(["05.12.2025", "23:30"]);
  });

  it("converts the untouched prefill when the box is checked, keeping the instant", () => {
    const local = applyParsedFields(EMPTY_FORM, STAMPED, false);
    const utc = setPostTimeUtc(local, true, false);
    expect([utc.postDate, utc.postTime, utc.postTimeUtc]).toEqual(["05.12.2025", "23:30", true]);
    expect(buildRunRequest(utc).post_timestamp).toBe(INSTANT);
  });

  it("converts back when the box is unchecked again", () => {
    const utc = applyParsedFields(EMPTY_FORM, STAMPED, true);
    const local = setPostTimeUtc(utc, false, true);
    expect([local.postDate, local.postTime]).toEqual(["06.12.2025", "00:30"]);
    expect(buildRunRequest(local).post_timestamp).toBe(INSTANT);
  });

  it("reinterprets the text, without converting it, once the time was edited", () => {
    const edited = { ...applyParsedFields(EMPTY_FORM, STAMPED, false), postTime: "01:00" };
    const toggled = setPostTimeUtc(edited, true, false);
    expect([toggled.postDate, toggled.postTime]).toEqual(["06.12.2025", "01:00"]);
    expect(buildRunRequest(toggled).post_timestamp).toBe(Date.UTC(2025, 11, 6, 1, 0) / 1000);
  });

  it("reinterprets the text once the day was edited", () => {
    const edited = { ...applyParsedFields(EMPTY_FORM, STAMPED, false), postDate: "05.12.2025" };
    expect(setPostTimeUtc(edited, true, false).postDate).toBe("05.12.2025");
  });

  it("reinterprets a wall-clock time without zone (forum label)", () => {
    const label = applyParsedFields(EMPTY_FORM, { ...PARSED, post_time: "14:05" }, false);
    expect(label.postInstant).toBeNull();
    const toggled = setPostTimeUtc(label, true, false);
    expect([toggled.postDate, toggled.postTime]).toEqual(["05.12.2025", "14:05"]);
  });

  it("keeps an exact prefill's instant to convert only when it came from a timestamp", () => {
    expect(applyParsedFields(EMPTY_FORM, STAMPED, false).postInstant).toBe(INSTANT);
    expect(applyParsedFields(EMPTY_FORM, PARSED, false).postInstant).toBeNull();
  });
});
