import { describe, expect, it } from "vitest";

import { buildByparrUpdate, byparrFormFrom, parseByparrTimeout, validateByparrSettings } from "@/lib/settings/byparr";

describe("Byparr settings form (R14.8)", () => {
  it("shows an unset URL as an empty field", () => {
    expect(byparrFormFrom({ url: null, timeout_seconds: 60 })).toEqual({ url: "", timeoutSeconds: "60" });
  });

  it("accepts an empty field (Byparr not set) and an http(s) URL", () => {
    expect(validateByparrSettings({ url: "", timeoutSeconds: "60" })).toEqual({});
    expect(validateByparrSettings({ url: "http://byparr:8191", timeoutSeconds: "60" })).toEqual({});
    expect(validateByparrSettings({ url: "https://byparr.example.invalid", timeoutSeconds: "60" })).toEqual({});
  });

  it("refuses what is not an http(s) URL, or one with credentials", () => {
    for (const url of ["byparr:8191", "ftp://byparr.example.invalid", "http://u:p@byparr.example.invalid"]) {
      expect(validateByparrSettings({ url, timeoutSeconds: "60" }).url).toBe("invalid_url");
    }
  });

  it("refuses control characters", () => {
    expect(validateByparrSettings({ url: "http://byparr\u0007:8191", timeoutSeconds: "60" }).url).toBe("control_chars");
  });

  it("sends only a changed URL, trimmed", () => {
    expect(buildByparrUpdate({ url: " http://byparr:8191 ", timeoutSeconds: "60" }, { url: null, timeout_seconds: 60 })).toEqual({ url: "http://byparr:8191" });
    expect(buildByparrUpdate({ url: "http://byparr:8191", timeoutSeconds: "60" }, { url: "http://byparr:8191", timeout_seconds: 60 })).toEqual({});
  });

  it("clears the URL when the field is emptied", () => {
    expect(buildByparrUpdate({ url: "  ", timeoutSeconds: "60" }, { url: "http://byparr:8191", timeout_seconds: 60 })).toEqual({ url: null });
  });
});

describe("Byparr timeout (R14.8)", () => {
  const values = (timeoutSeconds: string) => ({ url: "", timeoutSeconds });

  it.each(["10", "60", "300", " 90 "])("accepts %j seconds", (text) => {
    expect(validateByparrSettings(values(text))).toEqual({});
  });

  it.each(["9", "301", "", "1.5", "-10", "abc"])("refuses %j", (text) => {
    expect(validateByparrSettings(values(text)).timeoutSeconds).toBe("invalid_byparr_timeout");
  });

  it("reads a whole number of seconds", () => {
    expect(parseByparrTimeout("120")).toBe(120);
  });

  it("sends only a changed timeout", () => {
    expect(buildByparrUpdate(values("120"), { url: null, timeout_seconds: 60 })).toEqual({ timeout_seconds: 120 });
    expect(buildByparrUpdate(values("60"), { url: null, timeout_seconds: 60 })).toEqual({});
  });
});
