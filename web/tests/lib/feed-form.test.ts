import { describe, expect, it } from "vitest";

import type { Feed } from "@/lib/api/types";
import {
  buildFeedTest,
  buildFeedWrite,
  emptyFeedForm,
  feedFormFrom,
  hasFeedErrors,
  MEDIA_DEFAULTS,
  newHeaderRow,
  parseRetentionDays,
  validateFeed,
  withMediaType,
  type FeedFormValues,
} from "@/lib/rss/form";
import { describeFeedFailure } from "@/lib/rss/errors";
import { translatorFor } from "@/lib/i18n/translate";

const FEED: Feed = {
  id: 7, name: "Fictional forum", url: "https://forum.example.invalid/rss", media_type: "movie",
  newznab_category: 2000, category_target: "radarr", client_category: null, user_agent: null,
  headers: [{ name: "Cookie", configured: true }], use_byparr: false, enabled: true, retention_days: 30,
  mapping: { subject: ["filename"], release: ["release", "title"], groups: ["group"], password: ["password"], pub_date: ["pubDate"], title: ["title"], guid: ["guid"], link: ["link"], category: ["category"], language: ["language"], subtitles: ["subtitles"], size: ["size", "enclosure@length"], poster: ["author", "dc:creator"] },
  last_checked_at: null, last_status: null, item_stats: { total: 0, indexed: 0, active: 0, sent: 0, failed: 0 }, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z",
};

const valid = (patch: Partial<FeedFormValues> = {}): FeedFormValues => ({
  ...emptyFeedForm(), name: "Feed", url: "https://forum.example.invalid/rss", ...patch,
});

describe("media type defaults", () => {
  it.each([
    ["movie", 2000, "radarr"],
    ["tv", 5000, "sonarr"],
    ["other", 8000, "none"],
  ] as const)("%s applies category %i and target %s", (type, category, target) => {
    expect(MEDIA_DEFAULTS[type]).toEqual({ category, target });
    const values = withMediaType(valid(), type);
    expect(values.category).toBe(String(category));
    expect(values.target).toBe(target);
  });

  it("overwrites an edited category when the type changes", () => {
    const edited = valid({ category: "5030", target: "none" });
    expect(withMediaType(edited, "movie")).toMatchObject({ category: "2000", target: "radarr" });
  });

  it("keeps the other fields when the type changes", () => {
    expect(withMediaType(valid({ name: "Keep" }), "other").name).toBe("Keep");
  });
});

describe("feed validation", () => {
  it("accepts a valid feed", () => {
    expect(hasFeedErrors(validateFeed(valid()))).toBe(false);
  });

  it("requires a name", () => {
    expect(validateFeed(valid({ name: " " })).fields.name).toBe("required");
  });

  it.each(["ftp://x.invalid/rss", "not a url", "javascript:alert(1)"])("rejects the feed URL %s", (url) => {
    expect(validateFeed(valid({ url })).fields.url).toBe("invalid_url");
  });

  it("rejects a category that is not a positive integer", () => {
    expect(validateFeed(valid({ category: "20.5" })).fields.category).toBe("invalid_category");
    expect(validateFeed(valid({ category: "0" })).fields.category).toBe("invalid_category");
  });

  it("requires a value for a new header", () => {
    const row = { ...newHeaderRow(), name: "X-Token" };
    expect(validateFeed(valid({ headers: [row] })).headers[row.key]).toEqual({ value: "header_value_required" });
  });

  it("rejects an invalid and a duplicate header name", () => {
    const a = { ...newHeaderRow(), name: "bad name", value: "v" };
    const b = { ...newHeaderRow(), name: "X-Token", value: "v" };
    const c = { ...newHeaderRow(), name: "x-token", value: "v" };
    const errors = validateFeed(valid({ headers: [a, b, c] })).headers;
    expect(errors[a.key]?.name).toBe("invalid_header_name");
    expect(errors[b.key]).toBeUndefined();
    expect(errors[c.key]?.name).toBe("duplicate_header");
  });

  it("does not require a value for a stored header (empty keeps it)", () => {
    expect(hasFeedErrors(validateFeed(feedFormFrom(FEED)))).toBe(false);
  });

  it("ignores a removed header in the validation", () => {
    const form = feedFormFrom(FEED);
    const removed = { ...newHeaderRow(), name: "bad name", removed: true };
    expect(hasFeedErrors(validateFeed({ ...form, headers: [...form.headers, removed] }))).toBe(false);
  });
});

describe("feed request body", () => {
  it("sends null for a stored header left empty (keep the value)", () => {
    expect(buildFeedWrite(feedFormFrom(FEED)).headers).toEqual({ Cookie: null });
  });

  it("sends the typed value of a stored header (replace)", () => {
    const form = feedFormFrom(FEED);
    const headers = form.headers.map((row) => ({ ...row, value: "new-cookie" }));
    expect(buildFeedWrite({ ...form, headers }).headers).toEqual({ Cookie: "new-cookie" });
  });

  it("leaves a removed stored header out (remove)", () => {
    const form = feedFormFrom(FEED);
    const headers = form.headers.map((row) => ({ ...row, removed: true }));
    expect(buildFeedWrite({ ...form, headers }).headers).toEqual({});
  });

  it("sends a new header with its value", () => {
    const row = { ...newHeaderRow(), name: " X-Token ", value: "abc" };
    expect(buildFeedWrite(valid({ headers: [row] })).headers).toEqual({ "X-Token": "abc" });
  });

  it("sends null for blank optional fields", () => {
    const body = buildFeedWrite(valid({ nzbgetCategory: " ", userAgent: "" }));
    expect(body).toMatchObject({ client_category: null, user_agent: null, use_byparr: false });
  });

  it("sends only use_byparr for Byparr, never a URL (it is a setting)", () => {
    const body = buildFeedWrite(valid({ useByparr: true }));
    expect(body.use_byparr).toBe(true);
    expect(body).not.toHaveProperty("byparr_url");
  });

  it("adds feed_id to the test body only when editing", () => {
    expect(buildFeedTest(valid(), null)).not.toHaveProperty("feed_id");
    expect(buildFeedTest(valid(), 7).feed_id).toBe(7);
  });
});

describe("feed failure text", () => {
  it("translates a known code", () => {
    expect(describeFeedFailure("timeout", "raw", translatorFor("fr"))).toBe("Le flux n’a pas répondu à temps.");
  });
  it("falls back to the server message for an unknown code", () => {
    expect(describeFeedFailure("weird", "Server said so", translatorFor("en"))).toBe("Server said so");
  });
  it("falls back to the code when there is no message", () => {
    expect(describeFeedFailure("weird", null, translatorFor("en"))).toContain("weird");
  });
});

describe("feed retention (R18.4)", () => {
  it("keeps the entries of a new feed 30 days", () => {
    expect(emptyFeedForm().retentionDays).toBe("30");
    expect(buildFeedWrite({ ...emptyFeedForm(), name: "F", url: "https://x.example.invalid/rss" }).retention_days).toBe(30);
  });

  it("shows the saved retention of a feed", () => {
    expect(feedFormFrom({ ...FEED, retention_days: 0 }).retentionDays).toBe("0");
  });

  it.each([["0", 0], ["1", 1], ["365", 365], [" 90 ", 90]])("accepts %j days", (text, days) => {
    expect(parseRetentionDays(text)).toBe(days);
    expect(validateFeed({ ...feedFormFrom(FEED), retentionDays: text }).fields.retentionDays).toBeUndefined();
  });

  it.each(["366", "-1", "", "1.5", "abc"])("refuses %j", (text) => {
    expect(validateFeed({ ...feedFormFrom(FEED), retentionDays: text }).fields.retentionDays).toBe("invalid_retention_days");
  });

  it("sends 0 to keep the entries for ever", () => {
    expect(buildFeedWrite({ ...feedFormFrom(FEED), retentionDays: "0" }).retention_days).toBe(0);
  });
});
