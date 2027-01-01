/**
 * Guard: UI text must come from the dictionaries. Parses every .tsx of `app/` and `components/`
 * and reports raw text in JSX: text nodes, string attributes that users read or hear
 * (aria-label, alt, placeholder, title, label, hint) and string literals chosen by a ternary or
 * `||`/`??`/`&&` inside a JSX child expression.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

// Vitest runs from `web/`.
const ROOT = process.cwd();
const SCAN_DIRS = ["app", "components"];
const TEXT_ATTRIBUTES = new Set(["aria-label", "aria-description", "alt", "placeholder", "title", "label", "hint"]);

/**
 * Words that are not translated on purpose: brand and product names, keyboard keys, and the
 * name of the bundled binary.
 */
const NOT_TRANSLATED = new Set(["Monk", "arr", "Sonarr", "Radarr", "NZBGet", "nzb-monkey-go"]);

function tsxFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return tsxFiles(path);
    return path.endsWith(".tsx") ? [path] : [];
  });
}

/** True if the text contains letters and is not only made of non-translated names. */
function isUserText(text: string): boolean {
  const trimmed = text.trim();
  if (!/\p{L}/u.test(trimmed)) return false;
  return !NOT_TRANSLATED.has(trimmed);
}

/** Raw user-visible texts found in the JSX of one source file. */
export function findHardcodedText(fileName: string, source: string): string[] {
  const file = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];

  // String literals that end up displayed by a JSX child expression.
  function literalsShown(node: ts.Node): void {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      if (isUserText(node.text)) found.push(node.text);
    } else if (ts.isTemplateExpression(node)) {
      if (isUserText(node.head.text)) found.push(node.head.text);
      node.templateSpans.forEach((span) => {
        if (isUserText(span.literal.text)) found.push(span.literal.text);
      });
    } else if (ts.isConditionalExpression(node)) {
      literalsShown(node.whenTrue);
      literalsShown(node.whenFalse);
    } else if (ts.isParenthesizedExpression(node)) {
      literalsShown(node.expression);
    } else if (ts.isBinaryExpression(node)) {
      const op = node.operatorToken.kind;
      if (
        op === ts.SyntaxKind.BarBarToken ||
        op === ts.SyntaxKind.QuestionQuestionToken ||
        op === ts.SyntaxKind.AmpersandAmpersandToken
      ) {
        literalsShown(node.right);
        if (op !== ts.SyntaxKind.AmpersandAmpersandToken) literalsShown(node.left);
      }
    }
  }

  function visit(node: ts.Node): void {
    if (ts.isJsxText(node) && isUserText(node.text)) found.push(node.text.trim());
    if (ts.isJsxExpression(node) && node.expression && !ts.isJsxAttribute(node.parent)) {
      literalsShown(node.expression);
    }
    if (ts.isJsxAttribute(node) && TEXT_ATTRIBUTES.has(node.name.getText(file)) && node.initializer) {
      const init = node.initializer;
      if (ts.isStringLiteral(init)) {
        if (isUserText(init.text)) found.push(init.text);
      } else if (ts.isJsxExpression(init) && init.expression) {
        literalsShown(init.expression);
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(file);
  return found;
}

describe("findHardcodedText (the guard itself)", () => {
  const scan = (jsx: string) => findHardcodedText("x.tsx", `const a = ${jsx};`);

  it("flags a raw text node", () => {
    expect(scan("<p>Hello</p>")).toEqual(["Hello"]);
  });
  it("flags raw text chosen by a ternary", () => {
    expect(scan('<p>{ok ? "Yes" : "No"}</p>')).toEqual(["Yes", "No"]);
  });
  it("flags a raw aria-label, alt and placeholder", () => {
    expect(scan('<img alt="Logo" aria-label="Go" placeholder="Type" />')).toEqual(["Logo", "Go", "Type"]);
  });
  it("flags raw text inside a template literal", () => {
    expect(scan("<p>{`Clear ${x}`}</p>")).toEqual(["Clear "]);
  });
  it("accepts dictionary lookups, symbols, brand names and comparisons", () => {
    expect(scan('<p>{t("a.b")} * • <b>Sonarr</b> {x === "loading" ? t("c") : null}</p>')).toEqual([]);
  });
});

describe("UI text", () => {
  it("has no raw text literal in app/ and components/ JSX", () => {
    const offenders: string[] = [];
    for (const dir of SCAN_DIRS) {
      for (const path of tsxFiles(join(ROOT, dir))) {
        const texts = findHardcodedText(path, readFileSync(path, "utf8"));
        texts.forEach((text) => offenders.push(`${relative(ROOT, path)}: ${JSON.stringify(text)}`));
      }
    }
    expect(offenders).toEqual([]);
  });
});
