import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/client";
import type { Feed } from "@/lib/api/types";
import { buildFeedWrite, emptyFeedForm, feedFormFrom, hasFeedErrors, validateFeed } from "@/lib/rss/form";
import {
  appendSource,
  DEFAULT_MAPPING,
  defaultMappingText,
  isValidSource,
  mappingErrorsFromServer,
  MAPPING_FIELDS,
  parseSources,
  serializeSources,
  textToMapping,
  validateMapping,
  withoutMappingDetails,
} from "@/lib/rss/mapping";

describe("defaults", () => {
  it("follow the field order and the sources of ADR 0015", () => {
    expect(Object.keys(DEFAULT_MAPPING)).toEqual([...MAPPING_FIELDS]);
    expect(DEFAULT_MAPPING.release).toEqual(["release", "title"]);
    expect(DEFAULT_MAPPING.pub_date).toEqual(["pubDate"]);
  });

  it("are prefilled on a new feed form and sent in full", () => {
    expect(emptyFeedForm().mapping).toEqual(defaultMappingText());
    const body = buildFeedWrite({ ...emptyFeedForm(), name: "N", url: "https://x.example.invalid/rss" });
    expect(body.mapping).toEqual(DEFAULT_MAPPING);
  });

  it("are not shared by reference with the constant", () => {
    const mapping = textToMapping(defaultMappingText());
    mapping.subject.push("x");
    expect(DEFAULT_MAPPING.subject).toEqual(["filename"]);
  });
});

describe("comma lists", () => {
  it("trims each source", () => {
    expect(parseSources("  release ,  title ")).toEqual(["release", "title"]);
  });

  it("removes empty entries", () => {
    expect(parseSources(", release,, ,title,")).toEqual(["release", "title"]);
  });

  it("gives an empty list for blank text", () => {
    expect(parseSources("   ")).toEqual([]);
  });

  it("keeps the order when serializing", () => {
    expect(serializeSources(["b", "a"])).toBe("b, a");
  });

  it("appends a source once", () => {
    expect(appendSource("release", "title")).toBe("release, title");
    expect(appendSource("release, title", "title")).toBe("release, title");
    expect(appendSource("", "title")).toBe("title");
  });
});

describe("source grammar", () => {
  it.each(["release", "nzb:subject", "enclosure@url", "newznab:attr[name=password]@value", "a.b-c_d"])("accepts %s", (source) => {
    expect(isValidSource(source)).toBe(true);
  });

  it.each(["", "1abc", "a b", "a:b:c", "a@", "a[x]", "a[=v]", "a[x=]", "@url"])("rejects %j", (source) => {
    expect(isValidSource(source)).toBe(false);
  });

  it("rejects a source longer than 200 characters", () => {
    expect(isValidSource("a".repeat(200))).toBe(true);
    expect(isValidSource("a".repeat(201))).toBe(false);
  });
});

describe("mapping validation", () => {
  it("accepts the defaults", () => {
    expect(validateMapping(defaultMappingText())).toEqual({});
  });

  it.each(["subject", "release", "groups", "pub_date"] as const)("requires a source for %s", (field) => {
    expect(validateMapping({ ...defaultMappingText(), [field]: " , " })[field]).toEqual({ issue: "mapping_required" });
  });

  it("lets the password have no source, as in a manual search", () => {
    expect(validateMapping({ ...defaultMappingText(), password: "" })).toEqual({});
  });

  it("lets an optional field be empty", () => {
    expect(validateMapping({ ...defaultMappingText(), language: "" })).toEqual({});
  });

  it("reports the index of the first invalid source", () => {
    const errors = validateMapping({ ...defaultMappingText(), release: "release, bad source" });
    expect(errors.release).toEqual({ issue: "mapping_invalid_source", index: 1 });
  });

  it("accepts 5 sources and rejects 6", () => {
    expect(validateMapping({ ...defaultMappingText(), title: "a, b, c, d, e" })).toEqual({});
    expect(validateMapping({ ...defaultMappingText(), title: "a, b, c, d, e, f" }).title).toEqual({
      issue: "mapping_too_many_sources",
    });
  });

  it("blocks the form through validateFeed", () => {
    const values = { ...emptyFeedForm(), name: "N", url: "https://x.example.invalid/rss" };
    expect(hasFeedErrors(validateFeed(values))).toBe(false);
    const bad = { ...values, mapping: { ...values.mapping, subject: "" } };
    expect(hasFeedErrors(validateFeed(bad))).toBe(true);
    expect(validateFeed(bad).mapping?.subject?.issue).toBe("mapping_required");
  });
});

describe("edit prefill", () => {
  it("fills the typed lists from Feed.mapping and sends them back", () => {
    const feed = {
      id: 1, name: "F", url: "https://x.example.invalid/rss", media_type: "tv", newznab_category: 5000,
      category_target: "sonarr", client_category: null, user_agent: null, headers: [], use_byparr: false,
      enabled: true, retention_days: 30, last_checked_at: null, last_status: null, item_stats: { total: 0, indexed: 0, active: 0, sent: 0, failed: 0 }, created_at: "", updated_at: "",
      mapping: { ...DEFAULT_MAPPING, subject: ["nzb:subject", "enclosure@url"] },
    } as Feed;
    const values = feedFormFrom(feed);
    expect(values.mapping.subject).toBe("nzb:subject, enclosure@url");
    expect(buildFeedWrite(values).mapping?.subject).toEqual(["nzb:subject", "enclosure@url"]);
  });
});

describe("server errors", () => {
  const error = new ApiError(422, "validation_error", "x", {
    details: [
      { loc: ["body", "mapping", "release", 1], type: "mapping_invalid_source", msg: "m" },
      { loc: ["body", "mapping", "groups"], type: "mapping_required", msg: "m" },
      { loc: ["body", "url"], type: "string_too_long", msg: "m" },
    ],
  });

  it("are located by field and index", () => {
    expect(mappingErrorsFromServer(error)).toEqual({
      release: { issue: "mapping_invalid_source", index: 1 },
      groups: { issue: "mapping_required" },
    });
  });

  it("leave the other details for the general alert", () => {
    const rest = withoutMappingDetails(error) as ApiError;
    expect(rest.details).toEqual([{ loc: ["body", "url"], type: "string_too_long", msg: "m" }]);
  });

  it("ignore an unknown field or code", () => {
    const odd = new ApiError(422, "validation_error", "x", {
      details: [
        { loc: ["body", "mapping", "nope"], type: "mapping_required", msg: "m" },
        { loc: ["body", "mapping", "title"], type: "other", msg: "m" },
      ],
    });
    expect(mappingErrorsFromServer(odd)).toEqual({});
    expect(withoutMappingDetails(odd)).toBe(odd);
  });
});
