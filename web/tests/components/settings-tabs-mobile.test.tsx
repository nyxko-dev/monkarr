import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import type { PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  getSettings: vi.fn(), updateSettings: vi.fn(), testUsenet: vi.fn(), testNzbget: vi.fn(), changePassword: vi.fn(),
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

const scrollIntoView = vi.fn();
beforeEach(() => {
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  scrollIntoView.mockReset();
  Element.prototype.scrollIntoView = scrollIntoView;
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    cb(0);
    return 0;
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

describe("settings tabs on mobile", () => {
  it("keeps the tabs on one row that scrolls horizontally below sm", async () => {
    render(<SettingsPage />);
    const list = await screen.findByRole("tablist");
    expect(list).toHaveClass("max-sm:flex-nowrap", "max-sm:overflow-x-auto");
  });

  it("draws each tab as a pill badge below sm", async () => {
    render(<SettingsPage />);
    const tabs = await screen.findAllByRole("tab");
    expect(tabs.length).toBe(8);
    for (const tab of tabs) expect(tab).toHaveClass("max-sm:rounded-full", "max-sm:flex-none");
  });

  it("fills the active pill with the accent colour", async () => {
    render(<SettingsPage />);
    const tab = await screen.findByRole("tab", { name: "Usenet provider" });
    expect(tab).toHaveAttribute("data-state", "active");
    expect(tab).toHaveClass("max-sm:data-[state=active]:bg-primary");
  });

  it("scrolls the newly selected tab into view", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const indexer = await screen.findByRole("tab", { name: "Indexer" });
    await user.click(indexer);
    expect(scrollIntoView).toHaveBeenCalled();
    expect(scrollIntoView.mock.contexts.at(-1)).toBe(indexer);
  });
});
