import { describe, expect, it } from "vitest";

import { buildByparrUpdate, byparrFormFrom, validateByparrSettings } from "@/lib/settings/byparr";

describe("Byparr settings form (R14.8)", () => {
  it("shows an unset URL as an empty field", () => {
    expect(byparrFormFrom({ url: null })).toEqual({ url: "" });
  });

  it("accepts an empty field (Byparr not set) and an http(s) URL", () => {
    expect(validateByparrSettings({ url: "" })).toEqual({});
    expect(validateByparrSettings({ url: "http://byparr:8191" })).toEqual({});
    expect(validateByparrSettings({ url: "https://byparr.example.invalid" })).toEqual({});
  });

  it("refuses what is not an http(s) URL, or one with credentials", () => {
    for (const url of ["byparr:8191", "ftp://byparr.example.invalid", "http://u:p@byparr.example.invalid"]) {
      expect(validateByparrSettings({ url }).url).toBe("invalid_url");
    }
  });

  it("refuses control characters", () => {
    expect(validateByparrSettings({ url: "http://byparr\u0007:8191" }).url).toBe("control_chars");
  });

  it("sends only a changed URL, trimmed", () => {
    expect(buildByparrUpdate({ url: " http://byparr:8191 " }, { url: null })).toEqual({ url: "http://byparr:8191" });
    expect(buildByparrUpdate({ url: "http://byparr:8191" }, { url: "http://byparr:8191" })).toEqual({});
  });

  it("clears the URL when the field is emptied", () => {
    expect(buildByparrUpdate({ url: "  " }, { url: "http://byparr:8191" })).toEqual({ url: null });
  });
});
