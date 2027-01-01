import { describe, expect, it } from "vitest";

import { displayVersion } from "@/lib/app-version";

describe("application version of the login page (ADR 0009)", () => {
  it("shows a release version as it is", () => {
    expect(displayVersion("1.10.1")).toBe("1.10.1");
  });

  it("shows dev for the placeholder of a source build", () => {
    expect(displayVersion("0.0.0-dev")).toBe("dev");
  });

  it("shows dev without a version", () => {
    expect(displayVersion(undefined)).toBe("dev");
  });

  it.each(["", "<script>", "1.0 beta", "-1.0"])("shows dev for a value that is not a tag: %j", (raw) => {
    expect(displayVersion(raw)).toBe("dev");
  });
});
