import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CharacterCheck } from "@/components/grab/character-check";

// R3.11 (2026-12-11): a lowercase i and an uppercase L are flagged too (OCR reads I as i).
describe("character check of i and L (R3.11)", () => {
  it("highlights a lowercase i and an uppercase L", () => {
    render(<CharacterCheck id="c" subject="YiTmGL" />);
    const marks = screen.getAllByTestId("char-ambiguous");
    expect(marks.map((m) => m.textContent?.trim().charAt(0))).toEqual(["i", "L"]);
  });

  it("names the lowercase i and the uppercase L for screen readers", () => {
    render(<CharacterCheck id="c" subject="iL" />);
    expect(screen.getByText("(i lowercase i)")).toBeInTheDocument();
    expect(screen.getByText("(L uppercase L)")).toBeInTheDocument();
  });
});
