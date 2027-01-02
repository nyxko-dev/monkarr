import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import type { ParsedFields, ParseResponse, PublicSettings } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";
import { GrabPage } from "@/tests/support/harness";

const endpoints = vi.hoisted(() => ({
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
  previewParsing: vi.fn(),
  parseText: vi.fn(),
  parseImage: vi.fn(),
  createQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/grab" }));

const SECRET = "MDP-FORUM-FICTIF";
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
const FIELDS: ParsedFields = {
  subject: "SUJET-FICTIF-777", title: "Release.Fictive", groups: ["alt.binaries.fictif"],
  poster: null, post_age: null, post_date: "10.01.2026", post_timestamp: null, post_time: null,
  category_label: null, category_target: null, display_title: null, languages: null,
  source: "labels", warnings: ["password_from_label"], emptied_fields: [],
};
const RESPONSE: ParseResponse = { fields: FIELDS, ocr_text: null, reference_password: SECRET };

type User = ReturnType<typeof userEvent.setup>;

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
  endpoints.previewParsing.mockResolvedValue(RESPONSE);
  URL.createObjectURL = vi.fn(() => "blob:fake");
});

function paste(data: { text?: string; files?: File[] }) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = {
    files: data.files ?? [],
    items: [],
    getData: (f: string) => (f === "text/plain" ? (data.text ?? "") : ""),
  };
  document.body.dispatchEvent(event);
}
const image = () => new File([new Uint8Array([1])], "capture.png", { type: "image/png" });
const passwordInput = () => document.getElementById("reference-password") as HTMLInputElement;

async function openTab(tab: string): Promise<User> {
  const user = userEvent.setup();
  render(
    <I18nProvider>
      <SettingsPage />
    </I18nProvider>,
  );
  await user.click(await screen.findByRole("tab", { name: tab }));
  return user;
}

async function runTest(user: User, run: string, label: string) {
  const box = screen.getByRole("group", { name: /^(Test on a text|Essai sur un texte)/ });
  await user.click(within(box).getByLabelText(label));
  await user.paste("Mot de passe : x");
  await user.click(within(box).getByRole("button", { name: run }));
}

describe("Parsing tab: password label field (ADR 0017)", () => {
  it("lists the password aliases among the forum fields", async () => {
    await openTab("Parsing");
    const field = screen.getByRole("group", { name: /^Reference password/ });
    const values = within(field).getAllByRole("textbox").map((input) => (input as HTMLInputElement).value);
    expect(values).toEqual(["Mot de passe", "Mot-de-passe", "MDP", "Password", "Pass"]);
  });

  it("does not mark the password field as required", async () => {
    await openTab("Parsing");
    expect(screen.getByRole("group", { name: /^Reference password/ }).textContent).not.toMatch(/required/);
  });

  it("says that the value fills the reference password and is never logged", async () => {
    await openTab("Parsing");
    expect(screen.getByText(/never logged/)).toBeInTheDocument();
  });

  it("saves the password aliases with the other labels", async () => {
    const user = await openTab("Parsing");
    await user.click(screen.getByRole("button", { name: "Add a label to Reference password" }));
    await user.click(screen.getByRole("textbox", { name: "Reference password: label 6" }));
    await user.paste("Clé");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledTimes(1));
    const labels = endpoints.updateSettings.mock.calls[0]![0].labels;
    expect(labels.fields.password).toEqual([...DEFAULT_LABELS.fields.password, "Clé"]);
  });

  it("refuses a password alias already used by another field", async () => {
    const user = await openTab("Parsing");
    await user.click(screen.getByRole("button", { name: "Add a label to Reference password" }));
    await user.click(screen.getByRole("textbox", { name: "Reference password: label 6" }));
    await user.paste("Sujet");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findAllByText(/already used/)).not.toHaveLength(0);
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });
});

describe("Parsing test box: reference password (ADR 0017)", () => {
  it("shows the password found masked", async () => {
    const user = await openTab("Parsing");
    await runTest(user, "Test the text", "Text to test");
    const table = await screen.findByRole("table", { name: "Fields found" });
    expect(within(table).getByTestId("test-password")).toHaveTextContent("••••••••");
  });

  it("does not put the password anywhere in the page while masked", async () => {
    const user = await openTab("Parsing");
    await runTest(user, "Test the text", "Text to test");
    await screen.findByRole("table", { name: "Fields found" });
    expect(document.body.textContent).not.toContain(SECRET);
  });

  it("reveals the password with the toggle and hides it again", async () => {
    const user = await openTab("Parsing");
    await runTest(user, "Test the text", "Text to test");
    await user.click(await screen.findByRole("button", { name: "Show the password" }));
    expect(screen.getByTestId("test-password")).toHaveTextContent(SECRET);
    await user.click(screen.getByRole("button", { name: "Hide the password" }));
    expect(screen.getByTestId("test-password")).toHaveTextContent("••••••••");
  });

  it("shows (empty) when no password was found", async () => {
    endpoints.previewParsing.mockResolvedValue({ ...RESPONSE, reference_password: null });
    const user = await openTab("Parsing");
    await runTest(user, "Test the text", "Text to test");
    const table = await screen.findByRole("table", { name: "Fields found" });
    expect(within(table).getByRole("row", { name: /^Reference password/ })).toHaveTextContent("(empty)");
  });

  it("explains the password warning of the test", async () => {
    const user = await openTab("Parsing");
    await runTest(user, "Test the text", "Text to test");
    expect(await screen.findByText(/filled in from the password label of the text/)).toBeInTheDocument();
  });

  it("is translated in French, toggle included", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    const user = await openTab("Analyse");
    await runTest(user, "Essayer le texte", "Texte à essayer");
    const table = await screen.findByRole("table", { name: "Champs trouvés" });
    expect(within(table).getByRole("row", { name: /^Mot de passe de référencement/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Afficher le mot de passe" })).toBeInTheDocument();
  });
});

describe("Search page: password from the label (ADR 0017)", () => {
  it("fills the reference password from a pasted text", async () => {
    endpoints.parseText.mockResolvedValue(RESPONSE);
    render(<GrabPage />);
    paste({ text: `Sujet : x\nMot de passe : ${SECRET}` });
    await waitFor(() => expect(passwordInput()).toHaveValue(SECRET));
  });

  it("fills the reference password from a screenshot answer", async () => {
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: "x" });
    render(<GrabPage />);
    paste({ files: [image()] });
    await waitFor(() => expect(passwordInput()).toHaveValue(SECRET));
  });

  it("asks to proofread a password read from a text", async () => {
    endpoints.parseText.mockResolvedValue(RESPONSE);
    render(<GrabPage />);
    paste({ text: "Sujet : x" });
    expect(await screen.findByText(/filled in from the password label of the text: proofread it/)).toBeInTheDocument();
  });

  it("warns that the text recognition may misread a password read from a screenshot", async () => {
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: "x" });
    render(<GrabPage />);
    paste({ files: [image()] });
    expect(await screen.findByText(/read from the screenshot: compare it with the forum/)).toBeInTheDocument();
  });

  it("explains an unusable password label value", async () => {
    endpoints.parseText.mockResolvedValue({
      ...RESPONSE,
      reference_password: null,
      fields: { ...FIELDS, warnings: ["password_label_invalid"] },
    });
    render(<GrabPage />);
    paste({ text: "Sujet : x" });
    expect(await screen.findByText(/value of the password label was ignored/)).toBeInTheDocument();
  });

  it("clears an earlier password when the new screenshot has none", async () => {
    endpoints.parseText.mockResolvedValue(RESPONSE);
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: "x", reference_password: null, fields: { ...FIELDS, warnings: [] } });
    render(<GrabPage />);
    paste({ text: "Sujet : x" });
    await waitFor(() => expect(passwordInput()).toHaveValue(SECRET));
    paste({ files: [image()] });
    await waitFor(() => expect(passwordInput()).toHaveValue(""));
  });

  it("words the warnings in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: "x" });
    render(
      <I18nProvider>
        <GrabPage />
      </I18nProvider>,
    );
    await screen.findByText("Nouveau téléchargement");
    paste({ files: [image()] });
    expect(await screen.findByText(/lu sur la capture : comparez-le avec le forum/)).toBeInTheDocument();
  });
});
