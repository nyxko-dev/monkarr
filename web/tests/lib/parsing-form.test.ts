import { describe, expect, it } from "vitest";

import {
  aliasItemsFrom,
  buildExclusions,
  buildLabels,
  DEFAULT_LABELS,
  emptyExclusionItem,
  fieldListId,
  foldAlias,
  hasParsingErrors,
  LABEL_FIELDS,
  parsingFormFrom,
  regexHint,
  validateParsing,
  type ParsingFormValues,
} from "@/lib/settings/parsing";

function form(): ParsingFormValues {
  return parsingFormFrom(DEFAULT_LABELS, { entries: [] });
}

/** The form with some fields (by name) replaced by the given texts. */
function withFields(fields: Partial<Record<(typeof LABEL_FIELDS)[number], string[]>>, ignored?: string[]): ParsingFormValues {
  const values = form();
  for (const [name, texts] of Object.entries(fields)) {
    values.fields[name as (typeof LABEL_FIELDS)[number]] = aliasItemsFrom(texts);
  }
  if (ignored) values.ignored = aliasItemsFrom(ignored);
  return values;
}

describe("default labels", () => {
  it("hold the ten fields in the order of the server", () => {
    expect(Object.keys(DEFAULT_LABELS.fields)).toEqual([...LABEL_FIELDS]);
  });

  it("start the subject labels with the long forum label and end with Header", () => {
    const subject = DEFAULT_LABELS.fields.subject;
    expect([subject[0], subject.at(-1), subject.length]).toEqual(["Nom à chercher dans les groupes", "Header", 8]);
  });

  it("list the eleven ignored labels, the size first (the password labels moved to their own field)", () => {
    expect([DEFAULT_LABELS.ignored[0], DEFAULT_LABELS.ignored.length]).toEqual(["Taille", 11]);
  });

  it("pass the client validation", () => {
    expect(hasParsingErrors(validateParsing(form()))).toBe(false);
  });

  it("build back exactly the settings they came from", () => {
    expect(buildLabels(form())).toEqual(DEFAULT_LABELS);
  });
});

describe("alias folding", () => {
  it("ignores case, accents and spaces", () => {
    expect(foldAlias("Nom À Chercher")).toBe(foldAlias("nomachercher"));
  });
});

describe("alias validation", () => {
  it("refuses an empty alias", () => {
    const values = withFields({ poster: [""] });
    expect(validateParsing(values).items[values.fields.poster[0]!.key]).toBe("required");
  });

  it("refuses a blank alias", () => {
    const values = withFields({ poster: ["   "] });
    expect(validateParsing(values).items[values.fields.poster[0]!.key]).toBe("required");
  });

  it("accepts 80 characters and refuses 81", () => {
    const ok = withFields({ poster: ["a".repeat(80)] });
    const long = withFields({ poster: ["a".repeat(81)] });
    expect([
      validateParsing(ok).items[ok.fields.poster[0]!.key],
      validateParsing(long).items[long.fields.poster[0]!.key],
    ]).toEqual([undefined, "alias_too_long"]);
  });

  it.each([":", "：", ";"])("refuses the separator %j", (separator) => {
    const values = withFields({ poster: [`Pos${separator}teur`] });
    expect(validateParsing(values).items[values.fields.poster[0]!.key]).toBe("alias_separator");
  });

  it("refuses a control character", () => {
    const values = withFields({ poster: ["Pos\u0007teur"] });
    expect(validateParsing(values).items[values.fields.poster[0]!.key]).toBe("control_chars");
  });

  it("refuses an alias already used by another field, after folding", () => {
    const values = withFields({ poster: ["Posteur", "CATEGORIE"] });
    expect(validateParsing(values).items[values.fields.poster[1]!.key]).toBe("alias_duplicate");
  });

  it("refuses an alias already used by an ignored label", () => {
    const values = withFields({ poster: ["taille"] });
    const taille = values.ignored.find((item) => item.text === "Taille")!;
    expect(validateParsing(values).items[taille.key]).toBe("alias_duplicate"); // the later list is flagged, as on the server
  });

  it("ignores the spaces when comparing", () => {
    const values = withFields({ poster: ["Nomdelarelease"] });
    expect(validateParsing(values).items[values.fields.poster[0]!.key]).toBe("alias_duplicate");
  });

  it("accepts the same alias twice in one list, as the defaults do", () => {
    expect(hasParsingErrors(validateParsing(withFields({ poster: ["Posteur", "POSTEUR"] })))).toBe(false);
  });

  it("refuses 21 aliases in a field and accepts 20", () => {
    const twenty = withFields({ poster: Array.from({ length: 20 }, (_, i) => `Alias ${i}`) });
    const more = withFields({ poster: Array.from({ length: 21 }, (_, i) => `Alias ${i}`) });
    expect([validateParsing(twenty).lists[fieldListId("poster")], validateParsing(more).lists[fieldListId("poster")]]).toEqual([
      undefined,
      "too_many_aliases",
    ]);
  });

  it("refuses 101 ignored labels", () => {
    const values = withFields({}, Array.from({ length: 101 }, (_, i) => `Ignore ${i}`));
    expect(validateParsing(values).lists.ignored).toBe("too_many_ignored");
  });

  it.each(["subject", "groups"] as const)("requires an alias for %s", (name) => {
    expect(validateParsing(withFields({ [name]: [] })).lists[fieldListId(name)]).toBe("aliases_required");
  });

  it.each(["titre", "release", "category", "languages", "poster", "post_age", "post_date"] as const)(
    "lets %s have no alias",
    (name) => {
      expect(hasParsingErrors(validateParsing(withFields({ [name]: [] })))).toBe(false);
    },
  );
});

describe("exclusion validation", () => {
  const withExclusions = (...entries: Array<{ pattern: string; regex?: boolean }>) => {
    const values = form();
    values.exclusions = entries.map((entry) => ({ ...emptyExclusionItem(), regex: false, ...entry }));
    return values;
  };

  it("refuses an empty pattern", () => {
    const values = withExclusions({ pattern: "" });
    expect(validateParsing(values).items[values.exclusions[0]!.key]).toBe("required");
  });

  it("accepts 200 characters and refuses 201", () => {
    const ok = withExclusions({ pattern: "a".repeat(200) });
    const long = withExclusions({ pattern: "a".repeat(201) });
    expect([validateParsing(ok).items[ok.exclusions[0]!.key], validateParsing(long).items[long.exclusions[0]!.key]]).toEqual([
      undefined,
      "pattern_too_long",
    ]);
  });

  it("refuses a control character", () => {
    const values = withExclusions({ pattern: "a\u0000b" });
    expect(validateParsing(values).items[values.exclusions[0]!.key]).toBe("control_chars");
  });

  it("refuses 101 entries and accepts 100", () => {
    const hundred = withExclusions(...Array.from({ length: 100 }, (_, i) => ({ pattern: `x${i}` })));
    const more = withExclusions(...Array.from({ length: 101 }, (_, i) => ({ pattern: `x${i}` })));
    expect([validateParsing(hundred).lists.exclusions, validateParsing(more).lists.exclusions]).toEqual([
      undefined,
      "too_many_exclusions",
    ]);
  });

  it("only hints at an invalid regular expression, without blocking", () => {
    const values = withExclusions({ pattern: "([", regex: true });
    const errors = validateParsing(values);
    expect([errors.hints[values.exclusions[0]!.key], hasParsingErrors(errors)]).toEqual(["invalid_regex", false]);
  });

  it("only hints at a regular expression matching the empty text", () => {
    const values = withExclusions({ pattern: "a*", regex: true });
    expect(validateParsing(values).hints[values.exclusions[0]!.key]).toBe("regex_matches_empty");
  });

  it("does not compile an exact entry", () => {
    const values = withExclusions({ pattern: "([", regex: false });
    expect(validateParsing(values).hints).toEqual({});
  });

  it("accepts a usable regular expression", () => {
    expect(regexHint("\\d{4}")).toBeNull();
  });
});

describe("update body", () => {
  it("trims the aliases", () => {
    const values = withFields({ poster: ["  Posteur  "] });
    expect(buildLabels(values).fields.poster).toEqual(["Posteur"]);
  });

  it("keeps the patterns as typed, spaces included", () => {
    const values = form();
    values.exclusions = [{ key: "k", pattern: " HD ", regex: true }];
    expect(buildExclusions(values)).toEqual({ entries: [{ pattern: " HD ", regex: true }] });
  });

  it("keeps the order of the exclusions", () => {
    const values = form();
    values.exclusions = [
      { key: "a", pattern: "b", regex: false },
      { key: "b", pattern: "a", regex: false },
    ];
    expect(buildExclusions(values).entries.map((e) => e.pattern)).toEqual(["b", "a"]);
  });
});
