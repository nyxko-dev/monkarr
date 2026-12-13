import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CategoriesTab } from "@/components/settings/categories-tab";

vi.mock("@/lib/api/endpoints", () => ({ updateSettings: vi.fn() }));

describe("default category rules", () => {
  it("restores *Séries* and *Films* contains-patterns", async () => {
    const user = userEvent.setup();
    render(
      <CategoriesTab settings={{ sonarr_category: "tv", radarr_category: "movies", rules: [] }} onSaved={vi.fn()} />,
    );
    await user.click(screen.getByRole("button", { name: "Restore default rules" }));
    const patterns = screen.getAllByLabelText(/pattern/i).map((el) => (el as HTMLInputElement).value);
    expect(patterns).toEqual(["*Séries*", "*Films*"]);
  });
});
