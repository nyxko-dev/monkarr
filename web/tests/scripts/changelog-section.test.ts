// @vitest-environment node
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

// scripts/changelog-section.sh, run by the GitHub workflow to write the notes of a release
// (ADR 0008), on a temporary CHANGELOG.md so the repository file is never read.
const REPO = path.resolve(__dirname, "../../..");
const SCRIPT = path.join(REPO, "scripts/changelog-section.sh");

const CHANGELOG = [
  "# Changelog",
  "",
  "## 1.10.0 - 2027-02-01",
  "",
  "- Newer change",
  "",
  "## 1.1.0 - 2027-01-15",
  "",
  "### ⚠️ Breaking changes",
  "",
  "- Something breaks",
  "",
  "- Some change",
  "",
  "",
  "## 1.0.0 - 2027-01-01",
  "",
  "## 0.9.0 - 2026-12-01",
  "",
  "- First change",
  "",
].join("\n");

let root: string;
beforeEach(() => {
  root = mkdtempSync(path.join(tmpdir(), "monkarr-changelog-"));
  writeFileSync(path.join(root, "CHANGELOG.md"), CHANGELOG);
});
afterEach(() => rmSync(root, { recursive: true, force: true }));

const run = (tag: string) =>
  execFileSync("sh", [SCRIPT, tag], { env: { ...process.env, MONKARR_ROOT: root }, stdio: "pipe" }).toString();

const failure = (tag: string) => {
  try {
    run(tag);
  } catch (error) {
    return (error as { status: number }).status;
  }
  return 0;
};

describe("changelog-section script (ADR 0008)", () => {
  it("prints the section of the tag, subsections included, without its heading", () => {
    expect(run("1.1.0")).toBe("### ⚠️ Breaking changes\n\n- Something breaks\n\n- Some change\n");
  });

  it("stops at the next version heading", () => {
    expect(run("1.10.0")).toBe("- Newer change\n");
  });

  it("compares the tag as text, a dot being no wildcard", () => {
    expect(failure("1x1.0")).toBe(2);
  });

  it("fails when the tag has no section", () => {
    expect(failure("2.0.0")).toBe(2);
  });

  it("fails when the section of the tag is empty", () => {
    expect(failure("1.0.0")).toBe(2);
  });
});
