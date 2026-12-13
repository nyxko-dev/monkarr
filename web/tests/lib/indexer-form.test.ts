import { describe, expect, it } from "vitest";

import { buildIndexerUpdate, indexerFormFrom, newznabUrl, validateIndexer } from "@/lib/settings/indexer";

const SAVED = { api_key_configured: true, public_url: null, rss_cache_seconds: 300 };

describe("indexer form", () => {
  it.each(["29", "86401", "abc", "", "1.5"])("rejects the cache duration %j", (cacheSeconds) => {
    expect(validateIndexer({ publicUrl: "", cacheSeconds }).cacheSeconds).toBe("invalid_cache_seconds");
  });

  it.each(["30", "86400", "300"])("accepts the cache duration %s", (cacheSeconds) => {
    expect(validateIndexer({ publicUrl: "", cacheSeconds }).cacheSeconds).toBeUndefined();
  });

  it("accepts an empty public URL and rejects a non-http one", () => {
    expect(validateIndexer({ publicUrl: "", cacheSeconds: "300" }).publicUrl).toBeUndefined();
    expect(validateIndexer({ publicUrl: "ftp://x.invalid", cacheSeconds: "300" }).publicUrl).toBe("invalid_url");
  });

  it("sends only the changed fields", () => {
    const form = { ...indexerFormFrom(SAVED), cacheSeconds: "600" };
    expect(buildIndexerUpdate(form, SAVED)).toEqual({ rss_cache_seconds: 600 });
  });

  it("clears the public URL with null and drops the trailing slash", () => {
    expect(buildIndexerUpdate({ publicUrl: "https://m.example.invalid/", cacheSeconds: "300" }, SAVED)).toEqual({
      public_url: "https://m.example.invalid",
    });
    expect(buildIndexerUpdate({ publicUrl: " ", cacheSeconds: "300" }, { ...SAVED, public_url: "https://x.invalid" })).toEqual({
      public_url: null,
    });
  });

  it("builds the Newznab URL from the public URL, else from the page origin", () => {
    expect(newznabUrl("https://m.example.invalid/", "http://localhost:8484")).toBe("https://m.example.invalid/newznab");
    expect(newznabUrl(null, "http://localhost:8484")).toBe("http://localhost:8484/newznab");
  });
});
