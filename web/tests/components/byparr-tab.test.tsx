import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import type { PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({ getSettings: vi.fn(), updateSettings: vi.fn(), testByparr: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const BYPARR = "http://byparr.example.invalid:8191";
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

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
});

async function openTab(settings: PublicSettings = SETTINGS) {
  endpoints.getSettings.mockResolvedValue(settings);
  const user = userEvent.setup();
  render(<SettingsPage />);
  await user.click(await screen.findByRole("tab", { name: "Byparr" }));
  return user;
}
const url = () => screen.getByLabelText(/^Byparr URL/);

describe("Byparr settings tab (R14.8)", () => {
  it("is one of the settings tabs", async () => {
    render(<SettingsPage />);
    expect(await screen.findByRole("tab", { name: "Byparr" })).toBeInTheDocument();
  });

  it("shows the saved URL, or an empty field when none is set", async () => {
    await openTab({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    expect(url()).toHaveValue(BYPARR);
  });

  it("saves only the byparr section with the typed URL", async () => {
    endpoints.updateSettings.mockResolvedValue({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    const user = await openTab();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.type(url(), BYPARR);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ byparr: { url: BYPARR } }));
    expect(await screen.findByText("Byparr settings saved.")).toBeInTheDocument();
  });

  it("clears the URL when the field is emptied", async () => {
    const user = await openTab({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    await user.clear(url());
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ byparr: { url: null } }));
  });

  it("refuses an invalid URL without calling the server", async () => {
    const user = await openTab();
    await user.type(url(), "byparr:8191");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Invalid URL/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("renders in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("tab", { name: "Byparr" }));
    expect(screen.getByLabelText(/^URL de Byparr/)).toBeInTheDocument();
    expect(screen.getByText(/résout le défi Cloudflare/)).toBeInTheDocument();
  });
});
