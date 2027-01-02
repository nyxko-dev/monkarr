import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatLocalDateTime } from "@/lib/format";
import { FeedsPage } from "@/components/feeds/feeds-page";
import { ApiError } from "@/lib/api/client";
import type { Feed, FeedTestResult } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  getFeeds: vi.fn(), createFeed: vi.fn(), updateFeed: vi.fn(), deleteFeed: vi.fn(), testFeed: vi.fn(),
  getSettings: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const FEED: Feed = {
  id: 1, name: "Fictional forum", url: "https://forum.example.invalid/rss", media_type: "tv",
  newznab_category: 5000, category_target: "sonarr", client_category: null, user_agent: null,
  headers: [{ name: "Cookie", configured: true }], use_byparr: false, enabled: true, retention_days: 30,
  mapping: { subject: ["filename"], release: ["release", "title"], groups: ["group"], password: ["password"], pub_date: ["pubDate"], title: ["title"], guid: ["guid"], link: ["link"], category: ["category"], language: ["language"], subtitles: ["subtitles"], size: ["size", "enclosure@length"], poster: ["author", "dc:creator"] },
  last_checked_at: "2026-12-10T08:30:00Z",
  last_status: { ok: true, http_status: 200, item_count: 12, error_code: null, message: null },
  item_stats: { total: 12, indexed: 9, active: 1, sent: 2, failed: 0 },
  created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z",
};
const DEFAULT_MAPPING = FEED.mapping;
const BYPARR_URL = "http://byparr.example.invalid:8191";
const BROKEN: Feed = {
  ...FEED, id: 2, name: "Broken feed", headers: [],
  last_status: { ok: false, http_status: null, item_count: null, error_code: "timeout", message: "Timed out" },
  item_stats: { total: 0, indexed: 0, active: 0, sent: 0, failed: 0 },
};

const TEST_RESULT: FeedTestResult = {
  ok: true, http_status: 200, error_code: null, message: null, byparr_used: false, item_count: 3,
  items: [
    { release_name: "Fictional.Show.S01E01", filename: "fictional-show-s01e01", groups: ["alt.binaries.example"], password_set: true, pub_date: "2026-12-09T20:00:00Z", category_label: "Séries fictives", fields: {}, matched: {}, missing: [] },
    { release_name: "Other.Release", filename: "other-release", groups: [], password_set: false, pub_date: null, category_label: null, fields: {}, matched: {}, missing: [] },
  ],
  available_sources: [],
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getFeeds.mockResolvedValue([FEED, BROKEN]);
  endpoints.getSettings.mockResolvedValue({ byparr: { url: BYPARR_URL, timeout_seconds: 60 } });
});

async function openCreate() {
  const user = userEvent.setup();
  render(<FeedsPage />);
  await screen.findByText("Fictional forum");
  await user.click(screen.getByRole("button", { name: "Add a feed" }));
  return user;
}

describe("feed list", () => {
  it("shows name, URL, type, category, target, enabled state and last check status", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Fictional forum")).closest("tr")!;
    expect(within(row).getByText("https://forum.example.invalid/rss")).toBeInTheDocument();
    expect(within(row).getByText("TV series")).toBeInTheDocument();
    expect(within(row).getByText("5000")).toBeInTheDocument();
    expect(within(row).getByText("Sonarr")).toBeInTheDocument();
    expect(within(row).getByRole("checkbox", { name: "Enabled: Fictional forum" })).toBeChecked();
    expect(within(row).getByText("OK, 12 items")).toBeInTheDocument();
  });

  it("shows the last check time in the time zone of the browser", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Fictional forum")).closest("tr")!;
    const time = row.querySelector('time[datetime="2026-12-10T08:30:00Z"]');
    expect(time).toHaveTextContent(formatLocalDateTime("2026-12-10T08:30:00Z", "en")!);
  });

  it("keeps the last check time on one line, above its status badge", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Fictional forum")).closest("tr")!;
    const time = row.querySelector("time")!;
    expect(time).toHaveClass("whitespace-nowrap");
    expect(time.nextElementSibling).toHaveTextContent("OK, 12 items");
  });

  it("shows the row actions as icons named on hover", async () => {
    render(<FeedsPage />);
    const edit = await screen.findByRole("button", { name: "Edit Fictional forum" });
    const remove = screen.getByRole("button", { name: "Delete Fictional forum" });
    expect(edit).toHaveAttribute("title", "Edit");
    expect(remove).toHaveAttribute("title", "Delete");
    expect(edit).not.toHaveTextContent("Edit");
    expect(remove).not.toHaveTextContent("Delete");
  });

  it("explains a failed last check with the translated error code", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Broken feed")).closest("tr")!;
    expect(within(row).getByText("The feed did not answer in time.")).toBeInTheDocument();
  });

  it("says when there is no feed", async () => {
    endpoints.getFeeds.mockResolvedValue([]);
    render(<FeedsPage />);
    expect(await screen.findByText("No feed yet. Add one to start.")).toBeInTheDocument();
  });

  it("shows a load error with a retry", async () => {
    endpoints.getFeeds.mockRejectedValueOnce(new ApiError(0, "network_error", "x"));
    const user = userEvent.setup();
    render(<FeedsPage />);
    expect(await screen.findByText(/Unable to load the feeds: Unable to reach the server/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Fictional forum")).toBeInTheDocument();
  });

  it("toggles a feed with a partial update", async () => {
    endpoints.updateFeed.mockResolvedValue({ ...FEED, enabled: false });
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("checkbox", { name: "Enabled: Fictional forum" }));
    await waitFor(() => expect(endpoints.updateFeed).toHaveBeenCalledWith(1, { enabled: false }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Enabled: Fictional forum" })).not.toBeChecked());
  });
});

describe("create a feed", () => {
  it("applies the defaults of each media type and keeps them editable", async () => {
    const user = await openCreate();
    const form = screen.getByRole("form", { name: "New RSS feed" });
    const category = within(form).getByLabelText(/Newznab category/);
    const target = within(form).getByLabelText("Download target");
    expect(category).toHaveValue("5000");
    expect(target).toHaveValue("sonarr");
    await user.selectOptions(within(form).getByLabelText("Media type"), "movie");
    expect(category).toHaveValue("2000");
    expect(target).toHaveValue("radarr");
    await user.selectOptions(within(form).getByLabelText("Media type"), "other");
    expect(category).toHaveValue("8000");
    expect(target).toHaveValue("none");
    await user.clear(category);
    await user.type(category, "7020");
    expect(category).toHaveValue("7020");
  });

  it("validates before sending anything", async () => {
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findAllByText("This field is required.")).not.toHaveLength(0);
    expect(endpoints.createFeed).not.toHaveBeenCalled();
  });

  it("creates the feed with every contract field and adds it to the list", async () => {
    endpoints.createFeed.mockResolvedValue({ ...FEED, id: 3, name: "New one", headers: [{ name: "X-Token", configured: true }] });
    const user = await openCreate();
    const form = screen.getByRole("form", { name: "New RSS feed" });
    await user.type(within(form).getByLabelText(/^Name/), "New one");
    await user.type(within(form).getByLabelText(/^Feed URL/), "https://new.example.invalid/rss");
    await user.selectOptions(within(form).getByLabelText("Media type"), "movie");
    await user.type(within(form).getByLabelText("User agent"), "TestAgent/1.0");
    await user.click(within(form).getByRole("button", { name: "Add a header" }));
    await user.type(within(form).getByLabelText("Header name"), "X-Token");
    await user.type(within(form).getByLabelText("Header value"), "secret-value");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalled());
    expect(endpoints.createFeed.mock.calls[0]![0]).toEqual({
      name: "New one", url: "https://new.example.invalid/rss", media_type: "movie", newznab_category: 2000,
      category_target: "radarr", client_category: null, user_agent: "TestAgent/1.0",
      headers: { "X-Token": "secret-value" }, use_byparr: false, enabled: true,
      mapping: DEFAULT_MAPPING, retention_days: 30,
    });
    expect(await screen.findByText("New one")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "New RSS feed" })).toBeNull();
  });

  it("shows server validation details in understandable lines", async () => {
    endpoints.createFeed.mockRejectedValue(
      new ApiError(422, "validation_error", "x", { details: [{ loc: ["body", "url"], type: "string_too_long", msg: "m" }] }),
    );
    const user = await openCreate();
    await user.type(screen.getByLabelText(/^Name/), "N");
    await user.type(screen.getByLabelText(/^Feed URL/), "https://x.example.invalid/rss");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Some values are invalid.")).toBeInTheDocument();
    expect(screen.getByText(/Feed URL: too long/)).toBeInTheDocument();
  });
});

describe("Byparr fields", () => {
  it("disables Use Byparr while Settings > Byparr has no URL, and links to it", async () => {
    endpoints.getSettings.mockResolvedValue({ byparr: { url: null, timeout_seconds: 60 } });
    await openCreate();
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Use Byparr" })).toBeDisabled());
    const status = screen.getByTestId("feed-byparr-status");
    expect(status).toHaveTextContent(/Byparr is not configured/);
    expect(within(status).getByRole("link", { name: "Settings > Byparr" })).toHaveAttribute("href", "/settings?tab=byparr");
  });

  it("shows the Byparr URL of the Settings and sends use_byparr only", async () => {
    endpoints.createFeed.mockResolvedValue(FEED);
    const user = await openCreate();
    expect(await screen.findByText(BYPARR_URL)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^Name/), "N");
    await user.type(screen.getByLabelText(/^Feed URL/), "https://x.example.invalid/rss");
    await user.click(screen.getByRole("checkbox", { name: "Use Byparr" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalled());
    const body = endpoints.createFeed.mock.calls[0]![0];
    expect(body).toMatchObject({ use_byparr: true });
    expect(body).not.toHaveProperty("byparr_url");
  });

  it("lets a feed that uses Byparr turn it off once its URL is cleared, with a warning", async () => {
    endpoints.getSettings.mockResolvedValue({ byparr: { url: null, timeout_seconds: 60 } });
    const user = userEvent.setup();
    endpoints.getFeeds.mockResolvedValue([{ ...FEED, use_byparr: true }]);
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Edit Fictional forum" }));
    expect(await screen.findByText(/its URL is no longer set/)).toBeInTheDocument();
    const box = screen.getByRole("checkbox", { name: "Use Byparr" });
    expect(box).toBeEnabled();
    await user.click(box);
    expect(box).not.toBeChecked();
    expect(box).toBeDisabled();
  });
});


describe("edit a feed and its write-only headers", () => {
  async function openEdit() {
    endpoints.updateFeed.mockResolvedValue(FEED);
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Edit Fictional forum" }));
    return { user, form: screen.getByRole("form", { name: "Edit RSS feed" }) };
  }

  it("shows a stored header as configured, never its value, with an empty input", async () => {
    const { form } = await openEdit();
    expect(within(form).getByText("Cookie")).toBeInTheDocument();
    expect(within(form).getByText("••••• configured")).toBeInTheDocument();
    expect(within(form).getByLabelText("Header value")).toHaveValue("");
  });

  it("keeps the stored header (null) when saving without typing", async () => {
    const { user, form } = await openEdit();
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateFeed).toHaveBeenCalled());
    expect(endpoints.updateFeed.mock.calls[0]![0]).toBe(1);
    expect(endpoints.updateFeed.mock.calls[0]![1].headers).toEqual({ Cookie: null });
  });

  it("replaces the stored header when a value is typed", async () => {
    const { user, form } = await openEdit();
    await user.type(within(form).getByLabelText("Header value"), "fresh");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateFeed).toHaveBeenCalled());
    expect(endpoints.updateFeed.mock.calls[0]![1].headers).toEqual({ Cookie: "fresh" });
  });

  it("removes the stored header (absent from the request) and can undo", async () => {
    const { user, form } = await openEdit();
    await user.click(within(form).getByRole("button", { name: "Remove header Cookie" }));
    expect(within(form).getByText("This header will be removed when you save.")).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "Cancel clearing" }));
    expect(within(form).getByText("••••• configured")).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "Remove header Cookie" }));
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateFeed).toHaveBeenCalled());
    expect(endpoints.updateFeed.mock.calls[0]![1].headers).toEqual({});
  });
});

describe("feed entries", () => {
  it("shows how many entries of the feed the database holds", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Fictional forum")).closest("tr")!;
    const stats = within(row).getByRole("group", { name: "Entries of Fictional forum" });
    expect(within(stats).getByText("12 in database")).toBeInTheDocument();
  });

  it("lists the stages that hold entries and leaves out the empty ones", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Fictional forum")).closest("tr")!;
    const stats = within(row).getByRole("group", { name: "Entries of Fictional forum" });
    const stages = Array.from(stats.querySelectorAll("[data-stat]:not([data-stat=total])"), (el) => el.textContent);
    expect(stages).toEqual(["9 indexed", "1 in progress", "2 sent"]);
  });

  it("shows a feed without entries as zero, without stages", async () => {
    render(<FeedsPage />);
    const row = (await screen.findByText("Broken feed")).closest("tr")!;
    const stats = within(row).getByRole("group", { name: "Entries of Broken feed" });
    expect(stats).toHaveTextContent(/^0 in database$/);
  });
});

describe("delete a feed", () => {
  it("says in the confirmation how many entries are deleted with the feed", async () => {
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Delete Fictional forum" }));
    expect(within(screen.getByRole("dialog")).getByText(/its 12 entries \(indexed items, queue and history, with their logs\)/)).toBeInTheDocument();
  });

  it("asks for a confirmation in a dialog and deletes only after it", async () => {
    endpoints.deleteFeed.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Delete Fictional forum" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Delete this feed?")).toBeInTheDocument();
    expect(endpoints.deleteFeed).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(endpoints.deleteFeed).toHaveBeenCalledWith(1));
    await waitFor(() => expect(screen.queryByText("Fictional forum")).toBeNull());
  });

  it("keeps the feed when the confirmation is declined", async () => {
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Delete Fictional forum" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep it" }));
    expect(endpoints.deleteFeed).not.toHaveBeenCalled();
    expect(screen.getByText("Fictional forum")).toBeInTheDocument();
  });

  it("explains a feed_busy refusal and keeps the feed", async () => {
    endpoints.deleteFeed.mockRejectedValue(new ApiError(409, "feed_busy", "busy"));
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Delete Fictional forum" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText(/has items being searched or sent/)).toBeInTheDocument();
    expect(screen.getByText("Fictional forum")).toBeInTheDocument();
  });
});

describe("test / validate feed", () => {
  async function fill() {
    const user = await openCreate();
    await user.type(screen.getByLabelText(/^Name/), "N");
    await user.type(screen.getByLabelText(/^Feed URL/), "https://x.example.invalid/rss");
    return user;
  }

  it("posts the form without saving, shows the loading state, then the preview table", async () => {
    let resolve!: (value: FeedTestResult) => void;
    endpoints.testFeed.mockReturnValue(new Promise<FeedTestResult>((r) => (resolve = r)));
    const user = await fill();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    expect(await screen.findByRole("button", { name: "Testing the feed…" })).toBeDisabled();
    resolve(TEST_RESULT);
    const panel = await screen.findByTestId("feed-test");
    await within(panel).findByText("The feed is valid.");
    expect(within(panel).getByText(/HTTP status 200/)).toBeInTheDocument();
    expect(within(panel).getByText(/3 items/)).toBeInTheDocument();
    const rows = within(panel).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]!).getByText("Fictional.Show.S01E01")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("fictional-show-s01e01")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("alt.binaries.example")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Yes")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Séries fictives")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("No")).toBeInTheDocument();
    expect(endpoints.testFeed.mock.calls[0]![0]).toMatchObject({ name: "N", url: "https://x.example.invalid/rss" });
    expect(endpoints.testFeed.mock.calls[0]![0]).not.toHaveProperty("feed_id");
    expect(endpoints.createFeed).not.toHaveBeenCalled();
  });

  it("sends the edited feed id so the stored header values are reused", async () => {
    endpoints.testFeed.mockResolvedValue(TEST_RESULT);
    const user = userEvent.setup();
    render(<FeedsPage />);
    await user.click(await screen.findByRole("button", { name: "Edit Fictional forum" }));
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await waitFor(() => expect(endpoints.testFeed).toHaveBeenCalled());
    expect(endpoints.testFeed.mock.calls[0]![0]).toMatchObject({ feed_id: 1, headers: { Cookie: null } });
  });

  it("shows the translated error code and HTTP status of a failed test", async () => {
    endpoints.testFeed.mockResolvedValue({
      ...TEST_RESULT, ok: false, http_status: 403, error_code: "http_status", message: "HTTP 403", item_count: 0, items: [],
    });
    const user = await fill();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    const panel = await screen.findByTestId("feed-test");
    expect(await within(panel).findByText("The feed server answered with an HTTP error.")).toBeInTheDocument();
    expect(within(panel).getByText(/HTTP status 403/)).toBeInTheDocument();
    expect(within(panel).queryByRole("table")).toBeNull();
  });

  it("shows an API error of the test route", async () => {
    endpoints.testFeed.mockRejectedValue(new ApiError(0, "network_error", "x"));
    const user = await fill();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    expect(await screen.findByText(/Unable to reach the server/)).toBeInTheDocument();
  });

  it("does not call the server while the form is invalid", async () => {
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    expect(endpoints.testFeed).not.toHaveBeenCalled();
  });
});

describe("feed retention field (R18.4)", () => {
  it("offers 30 days by default and sends a typed retention", async () => {
    endpoints.createFeed.mockResolvedValue({ ...FEED, id: 3, retention_days: 0 });
    const user = await openCreate();
    const form = screen.getByRole("form", { name: "New RSS feed" });
    const field = within(form).getByLabelText(/^Keep entries/);
    expect(field).toHaveValue("30");
    await user.type(within(form).getByLabelText(/^Name/), "New one");
    await user.type(within(form).getByLabelText(/^Feed URL/), "https://new.example.invalid/rss");
    await user.clear(field);
    await user.type(field, "0");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalledWith(expect.objectContaining({ retention_days: 0 })));
  });

  it("refuses a retention over 365 days without calling the server", async () => {
    const user = await openCreate();
    const form = screen.getByRole("form", { name: "New RSS feed" });
    await user.type(within(form).getByLabelText(/^Name/), "New one");
    await user.type(within(form).getByLabelText(/^Feed URL/), "https://new.example.invalid/rss");
    const field = within(form).getByLabelText(/^Keep entries/);
    await user.clear(field);
    await user.type(field, "400");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(await within(form).findByText(/^Invalid duration: a whole number of days from 0/)).toBeInTheDocument();
    expect(endpoints.createFeed).not.toHaveBeenCalled();
  });
});
