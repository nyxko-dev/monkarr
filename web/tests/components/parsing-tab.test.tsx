import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { ParsedFields, PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({ getSettings: vi.fn(), updateSettings: vi.fn(), previewParsing: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const SETTINGS: PublicSettings = {
  usenet: { host: "news.example.invalid", port: 563, ssl: true, username: "user", password: { configured: true }, connections: 4 },
  nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false }, api_profile: "auto" },
  download_client: { active: "nzbget" },
  sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false }, api_profile: "auto" },
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false },
  indexer: { api_key_configured: false, public_url: null, rss_cache_seconds: 300 },
  queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
  labels: DEFAULT_LABELS,
  exclusions: { entries: [] },
};

const PARSED: ParsedFields = {
  subject: "SUJET-FICTIF",
  title: "T-FICTIF.WEB",
  groups: ["alt.binaries.example", "alt.binaries.autre"],
  poster: null,
  post_age: null,
  post_date: "10.01.2026",
  post_timestamp: null,
  post_time: null,
  category_label: "Séries fictives",
  category_target: "sonarr",
  languages: null,
  source: "labels",
  warnings: [],
  emptied_fields: [],
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
  endpoints.previewParsing.mockResolvedValue({ fields: PARSED, ocr_text: null });
});

type User = ReturnType<typeof userEvent.setup>;

async function openTab(): Promise<User> {
  const user = userEvent.setup();
  render(<SettingsPage />);
  await user.click(await screen.findByRole("tab", { name: "Parsing" }));
  return user;
}

/** Replaces the content of a field (paste: `[` and `{` are special for `user.type`). */
async function setValue(user: User, field: HTMLElement, text: string) {
  await user.clear(field);
  if (text !== "") {
    await user.click(field);
    await user.paste(text);
  }
}

const group = (name: string | RegExp) => screen.getByRole("group", { name });
const save = () => screen.getByRole("button", { name: "Save" });

describe("Parsing settings tab", () => {
  it("is a settings tab placed before the Indexer tab", async () => {
    render(<SettingsPage />);
    const tabs = (await screen.findAllByRole("tab")).map((tab) => tab.textContent);
    expect(tabs.indexOf("Parsing")).toBe(tabs.indexOf("Indexer") - 1);
  });

  it("shows the four sections", async () => {
    await openTab();
    expect(
      ["Forum labels", "Ignored labels", "Exclusion list", "Test on a text"].map(
        (name) => screen.queryByRole("heading", { name }) ?? screen.queryByRole("group", { name }),
      ),
    ).not.toContain(null);
  });

  it("shows the saved labels of a field, one per line", async () => {
    await openTab();
    const subject = group(/^Subject \(name to search\)/);
    const values = within(subject).getAllByRole("textbox").map((input) => (input as HTMLInputElement).value);
    expect(values).toEqual(DEFAULT_LABELS.fields.subject);
  });

  it("marks the subject and the groups as required, not the poster", async () => {
    await openTab();
    expect([/^Subject \(name to search\)/, /^Groups/, /^Poster/].map((name) => /required/.test(group(name).textContent ?? ""))).toEqual([
      true,
      true,
      false,
    ]);
  });

  it("shows the saved ignored labels", async () => {
    await openTab();
    expect(screen.getByRole("textbox", { name: "Ignored label 1" })).toHaveValue("Taille");
  });

  it("keeps Save disabled until something changes", async () => {
    const user = await openTab();
    expect(save()).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    expect(save()).toBeEnabled();
  });
});

async function removeAllReleaseLabels(user: User) {
  for (let i = 0; i < DEFAULT_LABELS.fields.release.length; i += 1) {
    await user.click(screen.getByRole("button", { name: "Remove label 1 of Release name" }));
  }
}

const releaseLabels = () =>
  within(group(/^Release name/))
    .getAllByRole("textbox")
    .map((input) => (input as HTMLInputElement).value);

describe("forum labels editor", () => {
  it("saves an edited label together with the other values", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Mis en ligne par");
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledTimes(1));
    const body = endpoints.updateSettings.mock.calls[0]![0];
    expect([body.labels.fields.poster[0], body.labels.fields.subject, body.labels.ignored, body.exclusions]).toEqual([
      "Mis en ligne par",
      DEFAULT_LABELS.fields.subject,
      DEFAULT_LABELS.ignored,
      { entries: [] },
    ]);
  });

  it("adds a label to a field and puts the focus on it", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add a label to Languages" }));
    const added = screen.getByRole("textbox", { name: "Languages: label 5" });
    expect(added).toHaveFocus();
    await user.paste("Audio");
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings.mock.calls[0]![0].labels.fields.languages).toEqual([...DEFAULT_LABELS.fields.languages, "Audio"]));
  });

  it("has no separate Title field: Title and Titre are Release aliases", async () => {
    await openTab();
    expect([screen.queryByRole("group", { name: /^Title/ }), releaseLabels()]).toEqual([null, ["Release", "Nom de la release", "Title", "Titre"]]);
  });

  it("moves a label down and up", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Move label 1 of Release name down" }));
    expect(releaseLabels().slice(0, 2)).toEqual(["Nom de la release", "Release"]);
    await user.click(screen.getByRole("button", { name: "Move label 2 of Release name up" }));
    expect(releaseLabels().slice(0, 2)).toEqual(["Release", "Nom de la release"]);
  });

  it("cannot move the first label up nor the last one down", async () => {
    await openTab();
    const last = DEFAULT_LABELS.fields.release.length;
    expect([
      screen.getByRole("button", { name: "Move label 1 of Release name up" }),
      screen.getByRole("button", { name: `Move label ${last} of Release name down` }),
    ]).toEqual([expect.objectContaining({ disabled: true }), expect.objectContaining({ disabled: true })]);
  });

  it("gives the move buttons a title as well as a name", async () => {
    await openTab();
    expect(screen.getByRole("button", { name: "Move label 2 of Release name up" })).toHaveAttribute("title", "Move label 2 of Release name up");
  });

  it("saves the new order of the labels", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Move label 4 of Release name up" }));
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledTimes(1));
    expect(endpoints.updateSettings.mock.calls[0]![0].labels.fields.release).toEqual(["Release", "Nom de la release", "Titre", "Title"]);
  });

  it("does not move the ignored labels (their order does not matter)", async () => {
    await openTab();
    expect(screen.queryByRole("button", { name: /Move .*ignored/ })).toBeNull();
  });

  it("says that the highest label wins, under each list", async () => {
    await openTab();
    expect(screen.getAllByText("When several labels are in the text, the highest one wins.")).toHaveLength(
      Object.keys(DEFAULT_LABELS.fields).length,
    );
  });

  it("removes a label", async () => {
    const user = await openTab();
    await removeAllReleaseLabels(user);
    expect(screen.queryByRole("textbox", { name: "Release name: label 1" })).toBeNull();
    expect(screen.getByText("No label: this field is never read.")).toBeInTheDocument();
  });

  it("sends an empty list for a field whose labels were all removed", async () => {
    const user = await openTab();
    await removeAllReleaseLabels(user);
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings.mock.calls[0]![0].labels.fields.release).toEqual([]));
  });

  it("stops adding labels at 20 per field", async () => {
    const user = await openTab();
    const add = screen.getByRole("button", { name: "Add a label to Poster" });
    for (let i = 0; i < 16; i += 1) await user.click(add);
    expect(add).toBeDisabled();
  });

  it("refuses an empty label without calling the server", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add a label to Poster" }));
    await user.click(save());
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses a label with a colon", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Poster:");
    await user.click(save());
    expect(await screen.findByText("A label cannot contain a colon or a semicolon.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses a label already used by another field", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "categorie");
    await user.click(save());
    expect(await screen.findByText("This label is already used by another field or ignored label.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses a subject without any label", async () => {
    const user = await openTab();
    const subject = group(/^Subject \(name to search\)/);
    for (let n = DEFAULT_LABELS.fields.subject.length; n >= 1; n -= 1) {
      await user.click(within(subject).getByRole("button", { name: `Remove label ${n} of Subject (name to search)` }));
    }
    await user.click(save());
    expect(await screen.findByText("At least one label is required for this field.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("restores the default labels of the fields, and only those", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Mis en ligne par");
    await setValue(user, screen.getByRole("textbox", { name: "Ignored label 1" }), "Phrase");
    await user.click(screen.getByRole("button", { name: "Reset forum labels to defaults" }));
    expect(screen.getByRole("textbox", { name: "Poster: label 1" })).toHaveValue("Posteur");
    expect(screen.getByRole("textbox", { name: "Ignored label 1" })).toHaveValue("Phrase");
  });
});

describe("ignored labels editor", () => {
  it("adds and saves an ignored label", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add an ignored label" }));
    await user.paste("Poids");
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings.mock.calls[0]![0].labels.ignored).toEqual([...DEFAULT_LABELS.ignored, "Poids"]));
  });

  it("removes an ignored label", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Remove ignored label 1" }));
    expect(screen.getByRole("textbox", { name: "Ignored label 1" })).toHaveValue("Size");
  });

  it("restores the default ignored labels, and only those", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Ignored label 1" }), "Phrase");
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Mis en ligne par");
    await user.click(screen.getByRole("button", { name: "Reset ignored labels to defaults" }));
    expect(screen.getByRole("textbox", { name: "Ignored label 1" })).toHaveValue("Taille");
    expect(screen.getByRole("textbox", { name: "Poster: label 1" })).toHaveValue("Mis en ligne par");
  });
});

describe("exclusions editor", () => {
  async function addExclusion(user: User, pattern: string, regex = false) {
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    const inputs = screen.getAllByRole("textbox", { name: /^Exclusion entry/ });
    const input = inputs[inputs.length - 1]!;
    await user.click(input);
    await user.paste(pattern);
    if (regex) await user.click(screen.getAllByRole("checkbox", { name: /^Regular expression for exclusion/ }).at(-1)!);
  }

  it("starts empty", async () => {
    await openTab();
    expect(screen.getByText("No exclusion.")).toBeInTheDocument();
  });

  it("saves the entries with their regex flag", async () => {
    const user = await openTab();
    await addExclusion(user, "[PUB]");
    await addExclusion(user, "\\d{4}", true);
    await user.click(save());
    await waitFor(() =>
      expect(endpoints.updateSettings.mock.calls[0]![0].exclusions).toEqual({
        entries: [
          { pattern: "[PUB]", regex: false },
          { pattern: "\\d{4}", regex: true },
        ],
      }),
    );
  });

  it("moves an entry up and down", async () => {
    const user = await openTab();
    await addExclusion(user, "premier");
    await addExclusion(user, "second");
    await user.click(screen.getByRole("button", { name: "Move exclusion 2 up" }));
    expect(screen.getByRole("textbox", { name: "Exclusion entry 1" })).toHaveValue("second");
    await user.click(screen.getByRole("button", { name: "Move exclusion 1 down" }));
    expect(screen.getByRole("textbox", { name: "Exclusion entry 1" })).toHaveValue("premier");
  });

  it("cannot move the first entry up nor the last down", async () => {
    const user = await openTab();
    await addExclusion(user, "premier");
    await addExclusion(user, "second");
    expect([screen.getByRole("button", { name: "Move exclusion 1 up" }), screen.getByRole("button", { name: "Move exclusion 2 down" })]).toEqual([
      expect.objectContaining({ disabled: true }),
      expect.objectContaining({ disabled: true }),
    ]);
  });

  it("removes an entry", async () => {
    const user = await openTab();
    await addExclusion(user, "premier");
    await user.click(screen.getByRole("button", { name: "Remove exclusion 1" }));
    expect(screen.getByText("No exclusion.")).toBeInTheDocument();
  });

  it("refuses an empty pattern", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    await user.click(save());
    expect(await screen.findByText("This field is required.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses a pattern longer than 200 characters", async () => {
    const user = await openTab();
    await addExclusion(user, "a".repeat(201));
    await user.click(save());
    expect(await screen.findByText("Too long: 200 characters maximum.")).toBeInTheDocument();
  });

  it("only hints at a regular expression the browser cannot read, and still sends it", async () => {
    const user = await openTab();
    await addExclusion(user, "(?P<x>a)", true);
    expect(screen.getByText(/This browser cannot read this expression/)).toBeInTheDocument();
    await user.click(save());
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
  });

  it("hints at a regular expression matching the empty text", async () => {
    const user = await openTab();
    await addExclusion(user, "a*", true);
    expect(screen.getByText(/matches the empty text/)).toBeInTheDocument();
  });

  it("clears the list with its reset button", async () => {
    const user = await openTab();
    await addExclusion(user, "premier");
    await user.click(screen.getByRole("button", { name: "Reset exclusions to defaults" }));
    expect(screen.getByText("No exclusion.")).toBeInTheDocument();
  });
});

describe("saving", () => {
  it("shows the confirmation and disables Save again", async () => {
    const exclusions = { entries: [{ pattern: "[PUB]", regex: false }] };
    endpoints.updateSettings.mockResolvedValue({ ...SETTINGS, exclusions });
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    await user.click(screen.getByRole("textbox", { name: "Exclusion entry 1" }));
    await user.paste("[PUB]");
    await user.click(save());
    expect(await screen.findByText("Parsing settings saved.")).toBeInTheDocument();
    await waitFor(() => expect(save()).toBeDisabled());
    expect(screen.getByRole("textbox", { name: "Exclusion entry 1" })).toHaveValue("[PUB]");
  });

  it("shows the server refusal located on the entry, in the language of the page", async () => {
    endpoints.updateSettings.mockRejectedValue(
      new ApiError(422, "validation_error", "The request is invalid", {
        details: [{ loc: ["body", "exclusions", "entries", 0, "pattern"], type: "exclusion_invalid_regex", msg: "x" }],
      }),
    );
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    await user.click(screen.getByRole("textbox", { name: "Exclusion entry 1" }));
    await user.paste("(?P<x>a)");
    await user.click(screen.getByRole("checkbox", { name: "Regular expression for exclusion 1" }));
    await user.click(save());
    expect(await screen.findByText("Pattern: not a valid regular expression.")).toBeInTheDocument();
  });

  it("names the field of a refused label", async () => {
    endpoints.updateSettings.mockRejectedValue(
      new ApiError(422, "validation_error", "The request is invalid", {
        details: [{ loc: ["body", "labels", "fields", "subject"], type: "labels_required", msg: "x" }],
      }),
    );
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Mis en ligne par");
    await user.click(save());
    expect(await screen.findByText("Subject to search in groups: at least one label is required.")).toBeInTheDocument();
  });
});

describe("test box", () => {
  const box = () => screen.getByRole("group", { name: "Test on a text" });
  async function runTest(user: User, text = "Sujet : SUJET-FICTIF") {
    await user.click(within(box()).getByLabelText("Text to test"));
    await user.paste(text);
    await user.click(within(box()).getByRole("button", { name: "Test the text" }));
  }

  it("sends the text with the unsaved labels and exclusions", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Mis en ligne par");
    await user.click(screen.getByRole("button", { name: "Add an exclusion" }));
    await user.click(screen.getByRole("textbox", { name: "Exclusion entry 1" }));
    await user.paste("[PUB]");
    await runTest(user);
    await waitFor(() => expect(endpoints.previewParsing).toHaveBeenCalledTimes(1));
    const body = endpoints.previewParsing.mock.calls[0]![0];
    expect([body.text, body.labels.fields.poster[0], body.exclusions.entries]).toEqual([
      "Sujet : SUJET-FICTIF",
      "Mis en ligne par",
      [{ pattern: "[PUB]", regex: false }],
    ]);
  });

  it("sends the unsaved order of the labels to the test", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Move label 4 of Release name up" }));
    await runTest(user);
    await waitFor(() => expect(endpoints.previewParsing).toHaveBeenCalledTimes(1));
    expect(endpoints.previewParsing.mock.calls[0]![0].labels.fields.release).toEqual(["Release", "Nom de la release", "Titre", "Title"]);
  });

  it("saves nothing", async () => {
    const user = await openTab();
    await runTest(user);
    await screen.findByRole("table", { name: "Fields found" });
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("shows the resulting fields in a table", async () => {
    const user = await openTab();
    await runTest(user);
    const table = await screen.findByRole("table", { name: "Fields found" });
    const row = (name: string) => within(table).getByRole("row", { name: new RegExp(`^${name}`) });
    expect(row("Subject")).toHaveTextContent("SUJET-FICTIF");
    expect(row("Groups")).toHaveTextContent("alt.binaries.example, alt.binaries.autre");
    expect(row("Download target")).toHaveTextContent("Sonarr");
  });

  it("marks a field that was not found as empty", async () => {
    const user = await openTab();
    await runTest(user);
    const table = await screen.findByRole("table", { name: "Fields found" });
    expect(within(table).getByRole("row", { name: /^Poster/ })).toHaveTextContent("(empty)");
  });

  it("translates the warnings and names the fields emptied by the exclusions", async () => {
    endpoints.previewParsing.mockResolvedValue({
      fields: { ...PARSED, subject: null, warnings: ["field_emptied_by_exclusions"], emptied_fields: ["subject"] },
      ocr_text: null,
    });
    const user = await openTab();
    await runTest(user);
    expect(await screen.findByText(/The exclusions removed the whole value of a field/)).toBeInTheDocument();
    expect(screen.getByText("Emptied by the exclusions: Subject.")).toBeInTheDocument();
  });

  it("says when there is no warning", async () => {
    const user = await openTab();
    await runTest(user);
    expect(await screen.findByText("No warning.")).toBeInTheDocument();
  });

  it("asks for a text first", async () => {
    const user = await openTab();
    await user.click(within(box()).getByRole("button", { name: "Test the text" }));
    expect(await within(box()).findByText("This field is required.")).toBeInTheDocument();
    expect(endpoints.previewParsing).not.toHaveBeenCalled();
  });

  it("does not call the server while the form has errors", async () => {
    const user = await openTab();
    await setValue(user, screen.getByRole("textbox", { name: "Poster: label 1" }), "Poster:");
    await runTest(user);
    expect(await screen.findByText("Fix the errors above before testing.")).toBeInTheDocument();
    expect(endpoints.previewParsing).not.toHaveBeenCalled();
  });

  it("shows the server refusal of the test", async () => {
    endpoints.previewParsing.mockRejectedValue(new ApiError(500, "internal_error", "x"));
    const user = await openTab();
    await runTest(user);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
