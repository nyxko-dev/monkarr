import { describe, expect, it } from "vitest";

import { settingsTabHref, tabFromSearch } from "@/lib/settings/tabs";

describe("Settings tab deep link", () => {
  it("builds the Byparr link", () => {
    expect(settingsTabHref("byparr")).toBe("/settings?tab=byparr");
  });

  it("reads a known tab from the query string", () => {
    expect(tabFromSearch("?tab=byparr")).toBe("byparr");
    expect(tabFromSearch("?x=1&tab=search-window")).toBe("search-window");
  });

  it("ignores a missing or unknown tab", () => {
    expect(tabFromSearch("")).toBeNull();
    expect(tabFromSearch("?tab=nope")).toBeNull();
    expect(tabFromSearch("?tab=")).toBeNull();
  });
});
