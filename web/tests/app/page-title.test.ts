import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { metadata } from "@/app/layout";
import { APP_TITLE } from "@/lib/app-title";

/** Every page has the same title, "Monkarr" (user request, 2026-12-10). */
const PAGES = ["app/(app)/grab/page.tsx", "app/(app)/settings/page.tsx", "app/login/page.tsx"];

describe("page title", () => {
  it("is just Monkarr", () => {
    expect(APP_TITLE).toBe("Monkarr");
  });

  it("is the title of the exported HTML", () => {
    expect(metadata.title).toBe(APP_TITLE);
  });

  it.each(PAGES)("is not overridden by %s", (page) => {
    const source = readFileSync(join(process.cwd(), page), "utf8");
    expect(source).not.toMatch(/title/);
  });

  it("is not translated", () => {
    const source = readFileSync(join(process.cwd(), "lib/i18n/provider.tsx"), "utf8");
    expect(source).not.toMatch(/document\.title/);
  });
});
