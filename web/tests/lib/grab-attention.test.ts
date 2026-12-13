import { describe, expect, it } from "vitest";

import type { ParseResponse } from "@/lib/api/types";
import { blockAttention, categoryUndetermined, detectedBlocks, orderBlocks } from "@/lib/grab/attention";

const RESULT: ParseResponse = {
  ocr_text: null,
  reference_password: null,
  fields: {
    subject: "SUJET-FICTIF", title: null, groups: ["alt.binaries.example"], poster: null, post_age: null,
    post_date: "05.12.2025", post_timestamp: null, post_time: null, category_label: null, category_target: null,
    display_title: null, languages: null, source: "labels", warnings: [],
  },
};

describe("blocks that need attention", () => {
  it("asks to fix a block with an invalid or missing field", () => {
    expect(blockAttention({ subject: "required" }, [])).toEqual({ subject: "fix" });
  });

  it("asks to check a block a parse warning concerns", () => {
    expect(blockAttention({}, ["category_unresolved"])).toEqual({ category: "check" });
  });

  it("puts the date and the time in one block", () => {
    expect(blockAttention({ postTime: "invalid_time" }, ["post_time_from_age"])).toEqual({ when: "fix" });
  });

  it("asks to check a field the exclusions emptied", () => {
    expect(blockAttention({}, ["field_emptied_by_exclusions"], ["title"])).toEqual({ title: "check" });
  });

  it("ignores a warning that concerns no single field", () => {
    expect(blockAttention({}, ["nzblnk_invalid"])).toEqual({});
  });

  it("lists the blocks that need attention first, each group in the usual order", () => {
    expect(orderBlocks({ password: "check", subject: "fix" })).toEqual({
      first: ["subject", "password"],
      rest: ["groups", "title", "when", "category"],
    });
  });
});

describe("undetermined category", () => {
  it("is undetermined when the source gave none and none is chosen", () => {
    expect(categoryUndetermined(["subject"], "none")).toBe(true);
  });

  it("is no longer undetermined once the user chose a destination", () => {
    expect(categoryUndetermined(["subject"], "sonarr")).toBe(false);
  });

  it("is not undetermined when the source gave the category", () => {
    expect(categoryUndetermined(["category"], "none")).toBe(false);
  });

  it("asks to check the category block", () => {
    expect(blockAttention({}, [], [], true)).toEqual({ category: "check" });
  });
});

describe("blocks the source filled", () => {
  it("are the blocks with a value", () => {
    expect(detectedBlocks(RESULT)).toEqual(["subject", "groups", "when"]);
  });

  it("include the password when the server found one", () => {
    expect(detectedBlocks({ ...RESULT, reference_password: "mdp" })).toContain("password");
  });

  it("include the category once a target is resolved", () => {
    expect(detectedBlocks({ ...RESULT, fields: { ...RESULT.fields, category_target: "sonarr" } })).toContain("category");
  });
});
