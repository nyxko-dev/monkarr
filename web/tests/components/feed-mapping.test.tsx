import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FeedsPage } from "@/components/feeds/feeds-page";
import { ApiError } from "@/lib/api/client";
import type { Feed, FeedTestResult } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_MAPPING } from "@/lib/rss/mapping";

const endpoints = vi.hoisted(() => ({
  getFeeds: vi.fn(), createFeed: vi.fn(), updateFeed: vi.fn(), deleteFeed: vi.fn(), testFeed: vi.fn(),
  getSettings: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const FEED: Feed = {
  id: 1, name: "Fictional forum", url: "https://forum.example.invalid/rss", media_type: "tv",
  newznab_category: 5000, category_target: "sonarr", client_category: null, user_agent: null,
  headers: [], use_byparr: false, enabled: true, retention_days: 30,
  mapping: { ...DEFAULT_MAPPING, subject: ["nzb:subject", "enclosure@url"] },
  last_checked_at: null, last_status: null, item_stats: { total: 0, indexed: 0, active: 0, sent: 0, failed: 0 }, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z",
};

const RESULT: FeedTestResult = {
  ok: true, http_status: 200, error_code: null, message: null, byparr_used: false, item_count: 2,
  items: [
    {
      release_name: "Fictional.Show.S01E01", filename: "fictional-show", groups: ["alt.binaries.a", "alt.binaries.b"],
      password_set: true, pub_date: "2026-12-09T20:00:00Z", category_label: null,
      fields: {
        subject: "fictional-show", release: "Fictional.Show.S01E01", groups: ["alt.binaries.a", "alt.binaries.b"],
        password: true, pub_date: "2026-12-09T20:00:00Z", title: "Fictional Show", language: null, size: 1468006400,
      },
      matched: { subject: "filename", release: "release", groups: "group", password: "password", pub_date: "pubDate", title: "title", size: "size" },
      missing: [],
    },
    {
      release_name: "Other.Release", filename: "", groups: [], password_set: false, pub_date: null, category_label: null,
      fields: { subject: null, release: "Other.Release", groups: [], password: false, pub_date: null },
      matched: { subject: null, release: "title", groups: null, password: null, pub_date: null },
      missing: ["subject", "groups", "pub_date"],
    },
  ],
  available_sources: ["enclosure@url", "newznab:attr[name=password]@value"],
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.getFeeds.mockResolvedValue([FEED]);
  endpoints.getSettings.mockResolvedValue({ byparr: { url: null, timeout_seconds: 60 } });
});

async function openCreate() {
  const user = userEvent.setup();
  render(<I18nProvider><FeedsPage /></I18nProvider>);
  await user.click(await screen.findByRole("button", { name: "Add a feed" }));
  await user.type(screen.getByLabelText(/^Name/), "N");
  await user.type(screen.getByLabelText(/^Feed URL/), "https://x.example.invalid/rss");
  return user;
}

async function openEdit() {
  const user = userEvent.setup();
  render(<I18nProvider><FeedsPage /></I18nProvider>);
  await user.click(await screen.findByRole("button", { name: "Edit Fictional forum" }));
  return user;
}

const section = () => screen.getByTestId("feed-mapping");
const sources = (label: RegExp | string) => within(section()).getByLabelText(label);

describe("mapping section", () => {
  it("is expanded from the start and explains the syntax with examples", async () => {
    await openCreate();
    expect(section()).toBeVisible();
    expect(within(section()).getByText("Field mapping")).toBeInTheDocument();
    for (const example of ["release, title", "nzb:subject", "enclosure@url", "newznab:attr[name=password]@value"]) {
      expect(within(section()).getByText(example)).toBeInTheDocument();
    }
  });

  it("has one row per field, in order, with the required ones marked", async () => {
    await openCreate();
    const inputs = Array.from(section().querySelectorAll("input"));
    expect(inputs.map((input) => input.getAttribute("name"))).toEqual([
      "feed-mapping-subject", "feed-mapping-release", "feed-mapping-groups", "feed-mapping-password",
      "feed-mapping-pub_date", "feed-mapping-title", "feed-mapping-guid", "feed-mapping-link",
      "feed-mapping-category", "feed-mapping-language", "feed-mapping-subtitles", "feed-mapping-size",
      "feed-mapping-poster",
    ]);
    const required = inputs.filter((input) => input.getAttribute("aria-required") === "true").map((i) => i.getAttribute("name"));
    expect(required).toEqual([
      "feed-mapping-subject", "feed-mapping-release", "feed-mapping-groups", "feed-mapping-pub_date",
    ]);
  });

  it("prefills the defaults on a new feed", async () => {
    await openCreate();
    expect(sources(/^Subject/)).toHaveValue("filename");
    expect(sources(/^Release/)).toHaveValue("release, title");
    expect(sources(/^Publication date/)).toHaveValue("pubDate");
  });

  it("prefills from Feed.mapping when editing", async () => {
    await openEdit();
    expect(sources(/^Subject/)).toHaveValue("nzb:subject, enclosure@url");
  });

  it("always sends the full mapping, parsed from the typed lists", async () => {
    endpoints.createFeed.mockResolvedValue(FEED);
    const user = await openCreate();
    await user.clear(sources(/^Subject/));
    await user.type(sources(/^Subject/), " nzb:subject ,, enclosure@url ");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalled());
    expect(endpoints.createFeed.mock.calls[0]![0].mapping).toEqual({
      ...DEFAULT_MAPPING, subject: ["nzb:subject", "enclosure@url"],
    });
  });

  it("resets every row to the defaults", async () => {
    const user = await openEdit();
    await user.click(within(section()).getByRole("button", { name: "Reset to defaults" }));
    expect(sources(/^Subject/)).toHaveValue("filename");
  });
});

describe("client validation", () => {
  it("blocks saving when a required field has no source, and opens the section", async () => {
    const user = await openCreate();
    await user.clear(sources(/^Groups/));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await within(section()).findByText("At least one source is required for this field.")).toBeInTheDocument();
    expect(endpoints.createFeed).not.toHaveBeenCalled();
  });

  it("flags the invalid source by its position", async () => {
    const user = await openCreate();
    await user.clear(sources(/^Release/));
    await user.type(sources(/^Release/), "release, bad source");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await within(section()).findByText(/Source 2: Invalid source/)).toBeInTheDocument();
  });

  it("refuses more than 5 sources", async () => {
    const user = await openCreate();
    await user.type(sources(/^Display title/), ", a, b, c, d, e");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await within(section()).findByText("5 sources maximum.")).toBeInTheDocument();
  });

  it("lets an optional field stay empty", async () => {
    endpoints.createFeed.mockResolvedValue(FEED);
    const user = await openCreate();
    await user.clear(sources(/^Language/));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalled());
    expect(endpoints.createFeed.mock.calls[0]![0].mapping.language).toEqual([]);
  });
});

describe("server validation errors", () => {
  it("are shown on the right row with the translated code", async () => {
    endpoints.createFeed.mockRejectedValue(
      new ApiError(422, "validation_error", "x", {
        details: [
          { loc: ["body", "mapping", "release", 1], type: "mapping_invalid_source", msg: "m" },
          { loc: ["body", "mapping", "groups"], type: "mapping_required", msg: "m" },
          { loc: ["body", "mapping", "title"], type: "mapping_too_many_sources", msg: "m" },
        ],
      }),
    );
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.createFeed).toHaveBeenCalled());
    const release = sources(/^Release/);
    await waitFor(() => expect(release).toHaveAttribute("aria-invalid", "true"));
    expect(document.getElementById("feed-mapping-release-error")).toHaveTextContent(/Source 2: Invalid source/);
    expect(document.getElementById("feed-mapping-groups-error")).toHaveTextContent("At least one source is required for this field.");
    expect(document.getElementById("feed-mapping-title-error")).toHaveTextContent("5 sources maximum.");
    expect(document.getElementById("feed-mapping-subject-error")).toBeNull();
  });

  it("disappear from the row once it is edited", async () => {
    endpoints.createFeed.mockRejectedValue(
      new ApiError(422, "validation_error", "x", {
        details: [{ loc: ["body", "mapping", "groups"], type: "mapping_required", msg: "m" }],
      }),
    );
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(document.getElementById("feed-mapping-groups-error")).not.toBeNull());
    await user.type(sources(/^Groups/), "x");
    expect(document.getElementById("feed-mapping-groups-error")).toBeNull();
  });
});

describe("suggestions and test panel", () => {
  it("offers the available sources as datalist options and chips that append to the focused field", async () => {
    endpoints.testFeed.mockResolvedValue(RESULT);
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await screen.findByText("The feed is valid.");
    const options = Array.from(section().querySelectorAll("datalist option")).map((o) => o.getAttribute("value"));
    expect(options).toEqual(["enclosure@url", "newznab:attr[name=password]@value"]);
    expect(sources(/^Subject/).getAttribute("list")).toBe("feed-mapping-sources");
    await user.click(sources(/^Password/));
    await user.click(within(section()).getByRole("button", { name: "Add newznab:attr[name=password]@value" }));
    expect(sources(/^Password/)).toHaveValue("password, newznab:attr[name=password]@value");
    await user.click(within(section()).getByRole("button", { name: "Add newznab:attr[name=password]@value" }));
    expect(sources(/^Password/)).toHaveValue("password, newznab:attr[name=password]@value");
  });

  it("sends the mapping of the form to the test route", async () => {
    endpoints.testFeed.mockResolvedValue(RESULT);
    const user = await openCreate();
    await user.clear(sources(/^Subject/));
    await user.type(sources(/^Subject/), "nzb:subject");
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await waitFor(() => expect(endpoints.testFeed).toHaveBeenCalled());
    expect(endpoints.testFeed.mock.calls[0]![0].mapping.subject).toEqual(["nzb:subject"]);
  });

  it("links the suggestions hint to the mapping section", async () => {
    endpoints.testFeed.mockResolvedValue(RESULT);
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    const panel = await screen.findByTestId("feed-test");
    await within(panel).findByText("The feed is valid.");
    const scrollIntoView = vi.fn();
    section().scrollIntoView = scrollIntoView;
    await user.click(within(panel).getByRole("button", { name: "Use these suggestions" }));
    expect(scrollIntoView).toHaveBeenCalled();
  });

  it("shows no suggestions hint when the feed exposes no source", async () => {
    endpoints.testFeed.mockResolvedValue({ ...RESULT, available_sources: [] });
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    const panel = await screen.findByTestId("feed-test");
    await within(panel).findByText("The feed is valid.");
    expect(within(panel).queryByRole("button", { name: "Use these suggestions" })).toBeNull();
  });

  const cell = (field: string, kind: "source" | "value", index = 0) => {
    const row = screen.getByTestId("feed-test-preview").querySelector(`tr[data-field="${field}"]`)!;
    return row.querySelectorAll(`td[data-cell="${kind}"]`)[kind === "source" ? 0 : index]!;
  };

  async function runTest() {
    endpoints.testFeed.mockResolvedValue(RESULT);
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await screen.findByTestId("feed-test-preview");
  }

  it("shows the mapping preview with one row per field in the ADR order", async () => {
    await runTest();
    expect(screen.getByRole("heading", { name: "Mapping preview" })).toBeInTheDocument();
    const rows = Array.from(screen.getByTestId("feed-test-preview").querySelectorAll("tbody tr"));
    expect(rows.map((row) => row.getAttribute("data-field"))).toEqual([
      "subject", "release", "groups", "password", "pub_date", "title", "guid", "link", "category", "language", "subtitles", "size", "poster",
    ]);
  });

  it("shows the source used for the first item, or a dash when none matched", async () => {
    await runTest();
    expect(cell("subject", "source")).toHaveTextContent("filename");
    expect(cell("pub_date", "source")).toHaveTextContent("pubDate");
    expect(cell("language", "source")).toHaveTextContent("—");
    expect(cell("language", "source")).toHaveAttribute("title", "No source matched");
  });

  it("shows the value of each field per item, groups joined, with the full text in the title", async () => {
    await runTest();
    expect(cell("groups", "value", 0)).toHaveTextContent("alt.binaries.a, alt.binaries.b");
    expect(cell("groups", "value", 0)).toHaveAttribute("title", "alt.binaries.a, alt.binaries.b");
    expect(cell("release", "value", 1)).toHaveTextContent("Other.Release");
    expect(cell("language", "value", 0)).toHaveTextContent("—");
  });

  it("shows a size in readable units, and a dash when the item has none (R14.24)", async () => {
    await runTest();
    expect(cell("size", "value", 0)).toHaveTextContent("1.37 GB");
    expect(cell("size", "source", 0)).toHaveTextContent("size");
    expect(cell("size", "value", 1)).toHaveTextContent("—");
  });

  it("offers size as an optional mapping field with its defaults (R14.24)", async () => {
    await openCreate();
    const input = section().querySelector<HTMLInputElement>('input[name="feed-mapping-size"]')!;
    expect(input).toHaveValue("size, enclosure@length");
    expect(input).not.toHaveAttribute("aria-required", "true");
  });

  it("marks the required fields in the first column", async () => {
    await runTest();
    const row = (field: string) => screen.getByTestId("feed-test-preview").querySelector(`tr[data-field="${field}"] th`)!;
    expect(row("subject")).toHaveTextContent("Subject *");
    expect(row("title")).not.toHaveTextContent("*");
  });

  it("shows the password only as set or not set", async () => {
    await runTest();
    expect(cell("password", "value", 0)).toHaveTextContent("Set");
    expect(cell("password", "value", 1)).toHaveTextContent("Not set");
  });

  it("never flags an absent password as missing", async () => {
    await runTest();
    expect(cell("password", "value", 1)).not.toHaveAttribute("data-missing");
    const header = screen.getByTestId("feed-test-preview").querySelector('tr[data-field="password"] th')!;
    expect(header).not.toHaveTextContent("*");
  });

  it("highlights a missing required value with text and an icon, and only that one", async () => {
    await runTest();
    expect(cell("subject", "value", 1)).toHaveAttribute("data-missing");
    expect(cell("subject", "value", 1)).toHaveTextContent("Missing");
    expect(cell("subject", "value", 1).querySelector("svg")).not.toBeNull();
    expect(cell("subject", "value", 0)).not.toHaveAttribute("data-missing");
    expect(cell("release", "value", 1)).not.toHaveAttribute("data-missing");
    expect(cell("language", "value", 1)).not.toHaveAttribute("data-missing");
  });

  it("shows at most 5 items as columns", async () => {
    const many = Array.from({ length: 7 }, () => RESULT.items[0]!);
    endpoints.testFeed.mockResolvedValue({ ...RESULT, items: many });
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await screen.findByTestId("feed-test-preview");
    expect(cell("subject", "value", 0).parentElement!.querySelectorAll('td[data-cell="value"]')).toHaveLength(5);
  });

  it("summarizes the items missing a required field", async () => {
    await runTest();
    expect(screen.getByTestId("feed-test-missing-summary")).toHaveTextContent(
      "1 of 2 previewed items miss a required value: check the field mapping.",
    );
  });

  it("shows no summary when no item misses a required field", async () => {
    endpoints.testFeed.mockResolvedValue({ ...RESULT, items: [RESULT.items[0]!] });
    const user = await openCreate();
    await user.click(screen.getByRole("button", { name: "Test / validate feed" }));
    await screen.findByTestId("feed-test-preview");
    expect(screen.queryByTestId("feed-test-missing-summary")).toBeNull();
  });
});

describe("French rendering", () => {
  it("renders the section, the validation and the test panel in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    endpoints.testFeed.mockResolvedValue(RESULT);
    const user = userEvent.setup();
    render(<I18nProvider><FeedsPage /></I18nProvider>);
    await user.click(await screen.findByRole("button", { name: "Ajouter un flux" }));
    await user.type(screen.getByLabelText(/^Nom/), "N");
    await user.type(screen.getByLabelText(/^URL du flux/), "https://x.example.invalid/rss");
    const fr = screen.getByTestId("feed-mapping");
    expect(within(fr).getByText("Correspondance des champs")).toBeInTheDocument();
    expect(within(fr).getByLabelText(/^Sujet/)).toHaveValue("filename");
    expect(within(fr).getByRole("button", { name: "Rétablir les valeurs par défaut" })).toBeInTheDocument();
    await user.clear(within(fr).getByLabelText(/^Groupes/));
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await within(fr).findByText("Au moins une source est requise pour ce champ.")).toBeInTheDocument();
    await user.type(within(fr).getByLabelText(/^Groupes/), "group");
    await user.click(screen.getByRole("button", { name: "Tester / Valider le flux" }));
    expect(await screen.findByText(/1 éléments sur 2 aperçus/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Utiliser ces suggestions" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Aperçu de la correspondance" })).toBeInTheDocument();
    const password = screen.getByTestId("feed-test-preview").querySelector('tr[data-field="password"]')!;
    expect(password.querySelectorAll('td[data-cell="value"]')[1]).toHaveTextContent("Non défini");
    expect(password).toHaveTextContent("Mot de passe");
  });
});
