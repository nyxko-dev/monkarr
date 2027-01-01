import { describe, expect, it } from "vitest";

import {
  charLength,
  checkNewPassword,
  checkSourceText,
  checkTextField,
  normalizeGroup,
  parseGroupsInput,
} from "@/lib/validation";

// Mirrors R1.3 (field limits), R2.x (groups) and R10.6 (password policy).

describe("text fields (R1.3)", () => {
  it("accepts a field of exactly 300 characters", () => {
    expect(checkTextField("a".repeat(300), true)).toBeNull();
  });

  it("refuses a field longer than 300 characters", () => {
    expect(checkTextField("a".repeat(301), true)).toBe("too_long");
  });

  it("counts characters like the server, not UTF-16 units", () => {
    const emoji = "😀".repeat(300); // 600 UTF-16 units, 300 characters
    expect(charLength(emoji)).toBe(300);
    expect(checkTextField(emoji, true)).toBeNull();
  });

  it("refuses control characters inside a field", () => {
    expect(checkTextField("abc\u0007def", true)).toBe("control_chars");
    expect(checkTextField("abc\tdef", true)).toBe("control_chars");
  });

  it("ignores surrounding whitespace like the server (strip)", () => {
    expect(checkTextField("  abc \n", true)).toBeNull();
  });

  it("refuses a blank required field", () => {
    expect(checkTextField("   ", true)).toBe("required");
  });

  it("accepts an empty optional field", () => {
    expect(checkTextField("", false)).toBeNull();
  });
});

describe("source text (R1.3)", () => {
  it("allows line breaks and tabs", () => {
    expect(checkSourceText("a\nb\r\nc\td")).toBeNull();
  });

  it("refuses other control characters", () => {
    expect(checkSourceText("a\u0000b")).toBe("control_chars");
  });

  it("refuses more than 20,000 characters", () => {
    expect(checkSourceText("a".repeat(20_001))).toBe("too_long");
    expect(checkSourceText("a".repeat(20_000))).toBeNull();
  });
});

describe("groups (R2)", () => {
  it("expands the a.b. shorthand (R2.1)", () => {
    expect(normalizeGroup("a.b.example")).toBe("alt.binaries.example");
  });

  it("lowercases names (R2.1)", () => {
    expect(normalizeGroup("Alt.Binaries.Example")).toBe("alt.binaries.example");
  });

  it("refuses a name with a single component (R2.2)", () => {
    expect(normalizeGroup("example")).toBeNull();
  });

  it("refuses an arbitrary fragment (R2.2)", () => {
    expect(normalizeGroup("not a group!")).toBeNull();
    expect(normalizeGroup("alt..binaries")).toBeNull();
  });

  it("deduplicates after normalization, keeping the first order (R2.3)", () => {
    const parsed = parseGroupsInput("a.b.one\nalt.binaries.two\nalt.binaries.one");
    expect(parsed.groups).toEqual(["alt.binaries.one", "alt.binaries.two"]);
  });

  it("splits on lines, spaces, commas and semicolons", () => {
    const parsed = parseGroupsInput("a.b.one, a.b.two;a.b.three  a.b.four\na.b.five");
    expect(parsed.groups).toHaveLength(5);
  });

  it("reports invalid tokens instead of dropping them (R2.5)", () => {
    const parsed = parseGroupsInput("a.b.one\nnope");
    expect(parsed.groups).toEqual(["alt.binaries.one"]);
    expect(parsed.invalid).toEqual(["nope"]);
  });

  it("flags more than 10 distinct groups (R2.4)", () => {
    const many = Array.from({ length: 11 }, (_, i) => `a.b.g${i}`).join("\n");
    expect(parseGroupsInput(many).tooMany).toBe(true);
    expect(parseGroupsInput(many.split("\n").slice(0, 10).join("\n")).tooMany).toBe(false);
  });
});

describe("admin password policy (R10.6)", () => {
  const ok = "correct horse battery";

  it("accepts a valid new password", () => {
    expect(checkNewPassword("old-password-xyz", ok, ok)).toBeNull();
  });

  it("refuses fewer than 5 characters", () => {
    expect(checkNewPassword("old", "a".repeat(4), "a".repeat(4))).toBe("too_short");
  });

  it("accepts exactly 5 characters", () => {
    expect(checkNewPassword("old", "a".repeat(5), "a".repeat(5))).toBeNull();
  });

  it("refuses more than 300 characters", () => {
    expect(checkNewPassword("old", "a".repeat(301), "a".repeat(301))).toBe("too_long");
  });

  it("refuses control characters", () => {
    expect(checkNewPassword("old", "abcdefghijk\u0001l", "abcdefghijk\u0001l")).toBe("control_chars");
  });

  it("requires the confirmation to match", () => {
    expect(checkNewPassword("old", ok, `${ok}x`)).toBe("mismatch");
  });

  it("requires the new password to differ from the current one", () => {
    expect(checkNewPassword(ok, ok, ok)).toBe("unchanged");
  });

  it("requires a value", () => {
    expect(checkNewPassword("old", "", "")).toBe("required");
  });
});
