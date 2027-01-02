import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import type { PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const endpoints = vi.hoisted(() => ({
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
  testUsenet: vi.fn(),
  testNzbget: vi.fn(),
  changePassword: vi.fn(),
}));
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
const withUtc = (post_time_utc: boolean): PublicSettings => ({
  ...SETTINGS,
  search_window: { ...SETTINGS.search_window, post_time_utc },
});

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
});

async function openTab(user: ReturnType<typeof userEvent.setup>, name = "Search") {
  await user.click(await screen.findByRole("tab", { name }));
}
const box = () => screen.getByRole("checkbox", { name: "Post times are in UTC by default" });

describe("Search settings: post times in UTC by default (R4.9)", () => {
  it("shows the box unchecked by default, with its hint", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    expect(box()).not.toBeChecked();
    expect(box()).toHaveAccessibleDescription(/Default of the "Time is in UTC" box/);
  });

  it("shows the saved value", async () => {
    endpoints.getSettings.mockResolvedValue(withUtc(true));
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    expect(box()).toBeChecked();
  });

  it("saves only the changed box", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    await user.click(box());
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.calls[0]![0]).toEqual({ search_window: { post_time_utc: true } });
  });

  it("enables Save when the box changes", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.click(box());
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("restores the default (unchecked) in the form without saving", async () => {
    endpoints.getSettings.mockResolvedValue(withUtc(true));
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    await user.click(screen.getByRole("button", { name: "Restore defaults" }));
    expect(box()).not.toBeChecked();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("is labelled in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await openTab(user, "Recherche");
    expect(screen.getByRole("checkbox", { name: "Heures de post en UTC par défaut" })).toBeInTheDocument();
  });
});
