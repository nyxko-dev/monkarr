// @vitest-environment node
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

// scripts/set-version.sh, run by the GitLab CI on a tag build (ADR 0009), on copies of the
// real manifests so the repository files are never touched.
const REPO = path.resolve(__dirname, "../../..");
const SCRIPT = path.join(REPO, "scripts/set-version.sh");

let root: string;
beforeEach(() => {
  root = mkdtempSync(path.join(tmpdir(), "monkarr-version-"));
  mkdirSync(path.join(root, "api"));
  mkdirSync(path.join(root, "web"));
  copyFileSync(path.join(REPO, "api/pyproject.toml"), path.join(root, "api/pyproject.toml"));
  copyFileSync(path.join(REPO, "web/package.json"), path.join(root, "web/package.json"));
});
afterEach(() => rmSync(root, { recursive: true, force: true }));

const run = (tag: string) =>
  execFileSync("sh", [SCRIPT, tag], { env: { ...process.env, MONKARR_ROOT: root }, stdio: "pipe" });
const pyproject = () => readFileSync(path.join(root, "api/pyproject.toml"), "utf8");
const pkg = () => JSON.parse(readFileSync(path.join(root, "web/package.json"), "utf8")) as Record<string, unknown>;

describe("set-version script (ADR 0009)", () => {
  it("writes the tag into pyproject.toml", () => {
    run("1.0.0-rc21");
    expect(pyproject()).toMatch(/^version = "1\.0\.0-rc21"$/m);
  });

  it("writes the tag into package.json", () => {
    run("1.0.0-rc21");
    expect(pkg().version).toBe("1.0.0-rc21");
  });

  it("drops a leading v from the tag", () => {
    run("v2.3.4");
    expect(pkg().version).toBe("2.3.4");
  });

  it("keeps the other fields, the author included", () => {
    run("1.0.0");
    expect(pkg().author).toBe("nyxko-dev");
    expect(pyproject()).toContain('authors = [{ name = "nyxko-dev" }]');
    expect(pyproject()).toContain('target-version = "py314"');
  });

  it("refuses a tag that is not a version and changes nothing", () => {
    const before = pyproject();
    expect(() => run("release/1.0")).toThrow();
    expect(pyproject()).toBe(before);
  });
});

describe("repository manifests (ADR 0009)", () => {
  it("declares nyxko-dev as author and the dev placeholder in package.json", () => {
    const manifest = JSON.parse(readFileSync(path.join(REPO, "web/package.json"), "utf8")) as Record<string, unknown>;
    expect([manifest.author, manifest.version]).toEqual(["nyxko-dev", "0.0.0-dev"]);
  });
});
