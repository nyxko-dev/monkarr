import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FeedsPage } from "@/components/feeds/feeds-page";
import { I18nProvider } from "@/lib/i18n/provider";

const endpoints = vi.hoisted(() => ({
  getFeeds: vi.fn(), createFeed: vi.fn(), updateFeed: vi.fn(), deleteFeed: vi.fn(), testFeed: vi.fn(),
  getSettings: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getFeeds.mockResolvedValue([]);
  endpoints.getSettings.mockResolvedValue({ byparr: { url: null, timeout_seconds: 60 } });
});

async function openCreate() {
  const user = userEvent.setup();
  render(<I18nProvider><FeedsPage /></I18nProvider>);
  await user.click(await screen.findByRole("button", { name: "Add a feed" }));
  return screen.getByRole("form", { name: "New RSS feed" });
}

const panelOf = (element: Element) => element.closest("[data-settings-panel], [data-testid=feed-mapping]");

// 2026-12-12: the feed form uses the framed groups of the Settings page (docs/design.md).
describe("feed form frames", () => {
  it("puts the name and URL in a frame and leaves the form title outside", async () => {
    const form = await openCreate();
    expect(panelOf(within(form).getByLabelText(/^Name/))).not.toBeNull();
    expect(panelOf(within(form).getByRole("heading", { name: "New feed" }))).toBeNull();
  });

  it("gives the field mapping its own frame", async () => {
    const form = await openCreate();
    const mapping = within(form).getByTestId("feed-mapping");
    expect(mapping).toHaveClass("border-primary/50");
    expect(panelOf(within(form).getByLabelText(/^Name/))).not.toBe(mapping);
  });

  it("keeps the save button outside the frames", async () => {
    const form = await openCreate();
    expect(panelOf(within(form).getByRole("button", { name: "Save" }))).toBeNull();
  });
});

// ADR 0012: the Newznab standard media types, Movies and TV series first.
describe("media types", () => {
  it("lists Movies and TV series first, then the other standard types", async () => {
    const form = await openCreate();
    const options = within(within(form).getByLabelText("Media type")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "Movies", "TV series", "Console", "Audio", "PC", "XXX", "Books", "Other",
    ]);
  });

  it("applies the books category 7000 without download target", async () => {
    const user = userEvent.setup();
    const form = await openCreate();
    await user.selectOptions(within(form).getByLabelText("Media type"), "books");
    expect(within(form).getByLabelText(/Newznab category/)).toHaveValue("7000");
    expect(within(form).getByLabelText("Download target")).toHaveValue("none");
  });
});
