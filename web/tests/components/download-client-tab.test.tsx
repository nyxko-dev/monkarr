import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import type { PublicSettings } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  getSettings: vi.fn(), updateSettings: vi.fn(), testUsenet: vi.fn(), testNzbget: vi.fn(), testSabnzbd: vi.fn(), changePassword: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const SETTINGS: PublicSettings = {
  usenet: { host: "news.example.invalid", port: 563, ssl: true, username: "user", password: { configured: true }, connections: 4 },
  nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false } },
  download_client: { active: "nzbget" },
  sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false } },
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3 },
  indexer: { api_key_configured: false, public_url: null, rss_cache_seconds: 300 },
  queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
  labels: DEFAULT_LABELS,
  exclusions: { entries: [] },
};

const withSabnzbd = (patch: Partial<PublicSettings["sabnzbd"]> = {}): PublicSettings => ({
  ...SETTINGS, download_client: { active: "sabnzbd" }, sabnzbd: { ...SETTINGS.sabnzbd, ...patch },
});

async function openClientTab(settings: PublicSettings = SETTINGS) {
  endpoints.getSettings.mockResolvedValue(settings);
  const user = userEvent.setup();
  render(<I18nProvider><SettingsPage /></I18nProvider>);
  await user.click(await screen.findByRole("tab", { name: /^(Download client|Client de téléchargement)$/ }));
  return user;
}

const activeSelect = () => screen.getByRole("combobox", { name: /^Active client/ });

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
});

describe("Settings > Download client", () => {
  it("selects NZBGet, the default client, and shows its settings", async () => {
    await openClientTab();
    expect(activeSelect()).toHaveValue("nzbget");
    expect(screen.getByRole("heading", { name: "NZBGet settings" })).toBeInTheDocument();
    expect(screen.getByText(/^NZBGet receiving the NZB/)).toBeInTheDocument();
  });

  it("shows the SABnzbd settings of a SABnzbd active client", async () => {
    await openClientTab(withSabnzbd());
    expect(activeSelect()).toHaveValue("sabnzbd");
    expect(screen.getByRole("heading", { name: "SABnzbd settings" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^URL base/)).toHaveValue("");
    expect(screen.getByLabelText(/^API key/)).toHaveValue("");
  });

  it("shows the chosen client's settings before it is applied, with a pending notice", async () => {
    const user = await openClientTab();
    await user.selectOptions(activeSelect(), "sabnzbd");
    expect(screen.getByRole("heading", { name: "SABnzbd settings" })).toBeInTheDocument();
    expect(screen.getByText(/the new downloads still go to NZBGet/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("applies the chosen client only on its own button", async () => {
    endpoints.updateSettings.mockResolvedValue(withSabnzbd());
    const user = await openClientTab();
    await user.selectOptions(activeSelect(), "sabnzbd");
    await user.click(screen.getByRole("button", { name: "Use this client" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ download_client: { active: "sabnzbd" } }));
    expect(await screen.findByText("SABnzbd now receives the new downloads.")).toBeInTheDocument();
  });

  it("does not offer to apply the client already active", async () => {
    await openClientTab();
    expect(screen.getByRole("button", { name: "Use this client" })).toBeDisabled();
  });

  it("saves the SABnzbd settings without an API key left empty", async () => {
    endpoints.updateSettings.mockResolvedValue(withSabnzbd({ url_base: "/sabnzbd" }));
    const user = await openClientTab(withSabnzbd());
    await user.type(screen.getByLabelText(/^URL base/), "/sabnzbd/");
    const form = screen.getByRole("form", { name: "SABnzbd settings" });
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(endpoints.updateSettings).toHaveBeenCalledWith({
        sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "/sabnzbd" },
      }),
    );
  });

  it("sends a typed API key, then empties the input", async () => {
    endpoints.updateSettings.mockResolvedValue(withSabnzbd({ api_key: { configured: true } }));
    const user = await openClientTab(withSabnzbd());
    await user.type(screen.getByLabelText(/^API key/), "fictional-key");
    const form = screen.getByRole("form", { name: "SABnzbd settings" });
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ sabnzbd: expect.objectContaining({ api_key: "fictional-key" }) }));
    await waitFor(() => expect(screen.getByLabelText(/^API key/)).toHaveValue(""));
  });

  it("refuses an invalid URL base before any request", async () => {
    const user = await openClientTab(withSabnzbd());
    await user.type(screen.getByLabelText(/^URL base/), "sabnzbd");
    const form = screen.getByRole("form", { name: "SABnzbd settings" });
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/^Invalid URL base/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("offers to clear a stored API key with API key wording", async () => {
    await openClientTab(withSabnzbd({ api_key: { configured: true } }));
    expect(screen.getByRole("button", { name: "Clear the API key" })).toBeInTheDocument();
    expect(screen.getByText("Leave empty to keep the current API key.")).toBeInTheDocument();
  });

  it("tests the saved SABnzbd settings and shows the diagnostic", async () => {
    endpoints.testSabnzbd.mockResolvedValue({ ok: true, diagnostic_code: "ok", message: "x", version: "4.5.1" });
    const user = await openClientTab(withSabnzbd({ api_key: { configured: true } }));
    await user.click(screen.getByRole("button", { name: "Test" }));
    await waitFor(() => expect(endpoints.testSabnzbd).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/4\.5\.1/)).toBeInTheDocument();
    expect(endpoints.testNzbget).not.toHaveBeenCalled();
  });

  it("is translated in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await openClientTab(withSabnzbd());
    expect(screen.getByRole("combobox", { name: /^Client actif/ })).toHaveValue("sabnzbd");
    expect(screen.getByRole("heading", { name: "Réglages de SABnzbd" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^Base d’URL/)).toBeInTheDocument();
  });
});
