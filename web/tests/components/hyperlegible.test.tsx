import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as React from "react";
import { beforeEach, describe, expect, it } from "vitest";

import { GrabForm } from "@/components/grab/grab-form";
import { SourcePanel } from "@/components/grab/source-panel";
import type { ParseWarning } from "@/lib/api/types";
import { EMPTY_FORM, type GrabFormValues } from "@/lib/grab/form";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const WARNING: ParseWarning = "subject_ambiguous_characters";

function Harness({ subject, warnings }: { subject: string; warnings: ParseWarning[] }) {
  const [values, setValues] = React.useState<GrabFormValues>({
    ...EMPTY_FORM,
    subject,
    groups: "alt.binaries.example",
  });
  return (
    <I18nProvider>
      <GrabForm
        values={values}
        onChange={setValues}
        warnings={warnings}
        parsedSubject={subject}
        launching={false}
        blocked={false}
        priority={false}
        onPriorityChange={() => undefined}
        problem={null}
        onSubmit={() => undefined}
      />
    </I18nProvider>
  );
}

beforeEach(() => window.localStorage.clear());

const root = join(__dirname, "..", "..");
const read = (file: string) => readFileSync(join(root, file), "utf8");

describe("self-hosted hyperlegible fonts", () => {
  it("imports both font packages in the root layout", () => {
    const layout = read("app/layout.tsx");
    expect(layout).toContain("@fontsource-variable/atkinson-hyperlegible-next");
    expect(layout).toContain("@fontsource-variable/atkinson-hyperlegible-mono");
  });

  it("points --font-sans to Atkinson Hyperlegible Next", () => {
    expect(read("app/globals.css")).toMatch(/--font-sans:\s*"Atkinson Hyperlegible Next Variable"/);
  });

  it("points --font-mono to Atkinson Hyperlegible Mono", () => {
    expect(read("app/globals.css")).toMatch(/--font-mono:\s*"Atkinson Hyperlegible Mono Variable"/);
  });

  it("uses the mono class on the subject input", () => {
    render(<Harness subject="abc" warnings={[]} />);
    expect(screen.getByLabelText(/Subject to search/i)).toHaveClass("font-mono");
  });

  it("uses the mono class on the release input", () => {
    render(<Harness subject="abc" warnings={[]} />);
    expect(screen.getByRole("textbox", { name: /^Release/i })).toHaveClass("font-mono");
  });

  it("uses the mono class on the groups input", () => {
    render(<Harness subject="abc" warnings={[]} />);
    expect(screen.getByRole("textbox", { name: /^Group\(s\)/i })).toHaveClass("font-mono");
  });

  it("uses the mono class on the reference password input", () => {
    const { container } = render(<Harness subject="abc" warnings={[]} />);
    expect(container.querySelector('input[name="reference-password"]')).toHaveClass("font-mono");
  });

  it("uses the mono class on the raw source panel text", () => {
    render(
      <I18nProvider>
        <SourcePanel rawText="Release : Abc" kind="text" previewUrl={null} />
      </I18nProvider>,
    );
    expect(screen.getByText("Release : Abc")).toHaveClass("font-mono");
  });
});

describe("subject character check (R3.11)", () => {
  it("shows the ambiguous warning message in English", () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    expect(screen.getByText(/contains I or i, L or l, 0 \(zero\), O or o/)).toBeInTheDocument();
  });

  it("shows the ambiguous warning message in French", () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    expect(screen.getByText(/contient I ou i, L ou l, 0 \(zéro\), O ou o/)).toBeInTheDocument();
  });

  it("highlights exactly the I, l, 0, O and o positions", () => {
    render(<Harness subject="aIbl0Oo1" warnings={[WARNING]} />);
    const marks = screen.getAllByTestId("char-ambiguous");
    expect(marks.map((m) => m.textContent?.trim().charAt(0))).toEqual(["I", "l", "0", "O", "o"]);
  });

  it("does not highlight other characters", () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    const check = screen.getByTestId("char-check");
    expect(check.textContent?.startsWith("a")).toBe(true);
    expect(within(check).queryByText("a", { selector: "mark" })).toBeNull();
    expect(within(check).queryByText("b", { selector: "mark" })).toBeNull();
  });

  it("gives each highlight an accessible description", () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    expect(screen.getByText("(I uppercase i)")).toBeInTheDocument();
    expect(screen.getByText("(l lowercase L)")).toBeInTheDocument();
  });

  it("names zero and the letters O and o for screen readers", () => {
    render(<Harness subject="0Oo" warnings={[WARNING]} />);
    expect(screen.getByText("(0 zero)")).toBeInTheDocument();
    expect(screen.getByText("(O uppercase o)")).toBeInTheDocument();
    expect(screen.getByText("(o lowercase o)")).toBeInTheDocument();
  });

  it("renders the check in the mono font", () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    expect(screen.getByTestId("char-check")).toHaveClass("font-mono");
  });

  it("links the subject input to the check with aria-describedby", () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    expect(screen.getByLabelText(/Subject to search/i).getAttribute("aria-describedby")).toContain(
      "subject-char-check",
    );
  });

  it("removes the check once the subject is edited", async () => {
    render(<Harness subject="aIbl0" warnings={[WARNING]} />);
    await userEvent.setup().type(screen.getByLabelText(/Subject to search/i), "x");
    expect(screen.queryByTestId("char-check")).toBeNull();
  });

  it("shows no check without the warning", () => {
    render(<Harness subject="aIbl0" warnings={[]} />);
    expect(screen.queryByTestId("char-check")).toBeNull();
  });
});
