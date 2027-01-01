import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement, Fragment } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DECLARATION_PATH, flatten, readMessages, renderDeclaration } from "@/scripts/i18n.mts";
import { LOCALES } from "@/lib/i18n/locales";
import { createTranslator, withEnglishFallback } from "@/lib/i18n/translate";

type Tree = Parameters<typeof flatten>[0];

const en = flatten(readMessages("en"));
const fr = flatten(readMessages("fr"));
const enEntries = [...en.entries()];

/** `{name}` / `{name, number}` arguments of a message, as `name:type`. */
const args = (text: string) =>
  [...text.matchAll(/\{(\w+)(?:,\s*(\w+))?/g)].map((m) => `${m[1]}:${m[2] ?? "string"}`).sort();
const tags = (text: string) => [...text.matchAll(/<(\w+)>/g)].map((m) => m[1]).sort();

afterEach(() => vi.restoreAllMocks());

describe("language registry", () => {
  it("has one messages file per language, read from disk as registered", () => {
    for (const locale of LOCALES) {
      expect(flatten(locale.messages as Tree)).toEqual(flatten(readMessages(locale.code)));
    }
  });

  it("has unique language codes, English first", () => {
    const codes = LOCALES.map((locale) => locale.code);
    expect(new Set(codes).size).toBe(codes.length);
    expect(codes[0]).toBe("en");
  });

  it("keeps the generated English type declaration up to date (run `npm run i18n:types`)", () => {
    expect(readFileSync(DECLARATION_PATH, "utf8")).toBe(renderDeclaration(readMessages("en")));
  });
});

describe.each(LOCALES.map((locale) => [locale.code, locale] as const))("%s dictionary", (code, locale) => {
  const messages = flatten(locale.messages as Tree);

  it("has no key that English does not have", () => {
    expect([...messages.keys()].filter((key) => !en.has(key))).toEqual([]);
  });

  it("has no empty message", () => {
    expect([...messages].filter(([, text]) => text.trim() === "").map(([key]) => key)).toEqual([]);
  });

  it("uses the same {arguments} as English", () => {
    const mismatches = [...messages]
      .filter(([key, text]) => en.has(key) && args(text).join() !== args(en.get(key)!).join())
      .map(([key]) => key);
    expect(mismatches).toEqual([]);
  });

  it("uses the same <tags> as English", () => {
    const mismatches = [...messages]
      .filter(([key, text]) => en.has(key) && tags(text).join() !== tags(en.get(key)!).join())
      .map(([key]) => key);
    expect(mismatches).toEqual([]);
  });

  it("has only valid ICU messages", () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const translator = createTranslator(code);
    for (const [key, text] of messages) {
      const params = Object.fromEntries(args(text).map((arg) => [arg.split(":")[0]!, 1]));
      renderToStaticMarkup(createElement(Fragment, null, translator.rich(key as never, {}, params)));
    }
    expect(errors).not.toHaveBeenCalled();
  });

  it.runIf(locale.complete)("translates every English message (complete language)", () => {
    expect(enEntries.map(([key]) => key).filter((key) => !messages.has(key))).toEqual([]);
  });
});

describe("French dictionary", () => {
  it("translates every message: only words identical in French may be equal", () => {
    // Words that are the same in both languages (Port, Release, Source, Version…).
    const identical = enEntries
      .filter(([key, text]) => fr.get(key) === text)
      .map(([key]) => key)
      .sort();
    expect(identical).toEqual([
      "about.version",
      "error.field.confirm_password",
      "error.field.port",
      "error.field.ssl",
      "error.field.title",
      "error.field.use_byparr",
      "feeds.col.actions",
      "feeds.lastCheck.ok",
      "feeds.media.audio",
      "feeds.media.console",
      "feeds.media.pc",
      "feeds.media.xxx",
      "grab.form.day.rangeSym",
      "grab.form.missing.title",
      "grab.form.postTime.placeholder",
      "grab.form.title.label",
      "provider.port.label",
      "queue.col.actions",
      "queue.col.release",
      "queue.source.rss",
      "settings.tab.byparr",
      "settings.tab.searchWindow",
      "source.title",
    ]);
  });
});

describe("English fallback", () => {
  const base = { a: { b: "B", c: "C {n}" }, d: "D" };

  it("shows the English message when a translation misses it", () => {
    expect(withEnglishFallback(base, { a: { b: "b-fr" } })).toEqual({ a: { b: "b-fr", c: "C {n}" }, d: "D" });
  });

  it("shows the English message when a translation is empty", () => {
    expect(withEnglishFallback(base, { d: "  " })).toEqual(base);
  });

  it("ignores a translated key that English does not have", () => {
    expect(withEnglishFallback(base, { z: "Z", a: { y: "Y" } })).toEqual(base);
  });

  it("ignores a translation whose shape differs from English", () => {
    expect(withEnglishFallback(base, { d: { x: "X" }, a: "A" })).toEqual(base);
  });
});

describe("translator", () => {
  it("interpolates {params}", () => {
    expect(createTranslator("en").t("categories.rule.up", { n: 2 })).toBe("Move rule 2 up");
  });

  it("formats {n, number} arguments for the language", () => {
    expect(createTranslator("en").t("queue.clear.result", { count: 20000 })).toContain("20,000");
    expect(createTranslator("fr").t("queue.clear.result", { count: 20000 }).replace(/\s/g, " ")).toContain("20 000");
  });

  it("returns undefined for an unknown dynamic key and ignores inherited properties", () => {
    const { lookup } = createTranslator("en");
    expect(lookup("error.code.does_not_exist")).toBeUndefined();
    expect(lookup("constructor")).toBeUndefined();
    expect(lookup("error.code.constructor")).toBeUndefined();
  });

  it("returns undefined for a dynamic key naming a group of messages", () => {
    expect(createTranslator("en").lookup("error.code")).toBeUndefined();
  });

  it("renders the tags of a rich message with the given renderers", () => {
    const rendered = createTranslator("en").rich("provider.testNote", {
      strong: (chunks) => createElement("b", null, chunks),
    });
    expect(renderToStaticMarkup(createElement(Fragment, null, rendered))).toBe(
      "The test uses the <b>saved</b> settings.",
    );
  });

  it("renders a tag without renderer as plain text", () => {
    const rendered = createTranslator("en").rich("provider.testNote", {});
    expect(renderToStaticMarkup(createElement(Fragment, null, rendered))).toBe("The test uses the saved settings.");
  });

  it("never lets a param value inject a rich tag", () => {
    const rendered = createTranslator("en").rich("grab.form.poster", {}, { poster: "<value>x</value>" });
    expect(renderToStaticMarkup(createElement(Fragment, null, rendered))).toContain("&lt;value&gt;x&lt;/value&gt;");
  });

  it("formats numbers for the language", () => {
    expect(createTranslator("en").formatNumber(20000)).toBe("20,000");
    expect(createTranslator("fr").formatNumber(20000).replace(/\s/g, " ")).toBe("20 000");
  });
});
