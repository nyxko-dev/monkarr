import { describe, expect, it } from "vitest";
import type { SearchWindowSettings } from "@/lib/api/types";

import {
  buildSearchWindowUpdate,
  DEFAULT_SEARCH_WINDOW,
  hasSearchWindowErrors,
  searchWindowFormFrom,
  validateSearchWindow,
} from "@/lib/settings/form";

const defaults = () => searchWindowFormFrom(DEFAULT_SEARCH_WINDOW);

describe("search window form", () => {
  it("has the documented defaults", () => {
    expect(DEFAULT_SEARCH_WINDOW).toEqual({
      timestamp_hours_back: 1,
      timestamp_hours_forward: 1,
      day_hours_back: 6,
      day_hours_forward: 6,
      overview_timeout: 15,
      overview_retries: 3, post_time_utc: false,
    });
  });

  it("accepts the default values", () => {
    expect(hasSearchWindowErrors(validateSearchWindow(defaults()))).toBe(false);
  });

  it("refuses 0 hours before", () => {
    expect(validateSearchWindow({ ...defaults(), day_hours_back: "0" }).day_hours_back).toBe(
      "invalid_hours_back",
    );
  });

  it("refuses 0 hours after", () => {
    expect(validateSearchWindow({ ...defaults(), day_hours_forward: "0" }).day_hours_forward).toBe(
      "invalid_hours_forward",
    );
  });

  it("accepts 1 hour after", () => {
    expect(validateSearchWindow({ ...defaults(), day_hours_forward: "1" })).toEqual({});
  });

  it("accepts the upper bound 168", () => {
    expect(validateSearchWindow({ ...defaults(), timestamp_hours_back: "168" })).toEqual({});
  });

  it("refuses 169 hours", () => {
    const errors = validateSearchWindow({ ...defaults(), timestamp_hours_forward: "169" });
    expect(errors.timestamp_hours_forward).toBe("invalid_hours_forward");
  });

  it.each(["", "1.5", "-1", "abc"])("refuses the value %j", (bad) => {
    expect(validateSearchWindow({ ...defaults(), day_hours_back: bad }).day_hours_back).toBe(
      "invalid_hours_back",
    );
  });

  it("builds a partial update with the changed margins only", () => {
    const values = { ...defaults(), day_hours_back: "12", day_hours_forward: "2" };
    expect(buildSearchWindowUpdate(values, DEFAULT_SEARCH_WINDOW)).toEqual({
      day_hours_back: 12,
      day_hours_forward: 2,
    });
  });

  it("builds an empty update when nothing changed", () => {
    expect(buildSearchWindowUpdate(defaults(), DEFAULT_SEARCH_WINDOW)).toEqual({});
  });
});

describe("overview request settings", () => {
  it("refuses a timeout of 0 seconds", () => {
    expect(validateSearchWindow({ ...defaults(), overview_timeout: "0" }).overview_timeout).toBe(
      "invalid_overview_timeout",
    );
  });

  it("refuses a timeout above 300 seconds and accepts 300", () => {
    expect(validateSearchWindow({ ...defaults(), overview_timeout: "301" }).overview_timeout).toBe(
      "invalid_overview_timeout",
    );
    expect(validateSearchWindow({ ...defaults(), overview_timeout: "300" })).toEqual({});
  });

  it("refuses 0 retries and 11 retries, accepts 1 and 10", () => {
    for (const bad of ["0", "11"]) {
      expect(validateSearchWindow({ ...defaults(), overview_retries: bad }).overview_retries).toBe(
        "invalid_overview_retries",
      );
    }
    for (const good of ["1", "10"]) {
      expect(validateSearchWindow({ ...defaults(), overview_retries: good })).toEqual({});
    }
  });

  it("refuses an empty or decimal timeout", () => {
    for (const bad of ["", "1.5"]) {
      expect(validateSearchWindow({ ...defaults(), overview_timeout: bad }).overview_timeout).toBe(
        "invalid_overview_timeout",
      );
    }
  });

  it("includes only the changed overview values in the partial update", () => {
    const values = { ...defaults(), overview_timeout: "60" };
    expect(buildSearchWindowUpdate(values, DEFAULT_SEARCH_WINDOW)).toEqual({ overview_timeout: 60 });
  });
});

describe("post_time_utc form value (R4.9)", () => {
  it("is false by default", () => {
    expect(DEFAULT_SEARCH_WINDOW.post_time_utc).toBe(false);
    expect(searchWindowFormFrom(DEFAULT_SEARCH_WINDOW).post_time_utc).toBe(false);
  });

  it("reads a missing value as false", () => {
    const { post_time_utc: _omitted, ...legacy } = DEFAULT_SEARCH_WINDOW;
    expect(searchWindowFormFrom(legacy as SearchWindowSettings).post_time_utc).toBe(false);
  });

  it("is sent only when it changed", () => {
    const values = searchWindowFormFrom(DEFAULT_SEARCH_WINDOW);
    expect(buildSearchWindowUpdate(values, DEFAULT_SEARCH_WINDOW)).toEqual({});
    expect(buildSearchWindowUpdate({ ...values, post_time_utc: true }, DEFAULT_SEARCH_WINDOW)).toEqual({
      post_time_utc: true,
    });
  });
});
