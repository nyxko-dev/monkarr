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

beforeEach(() => {
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    cb(0);
    return 0;
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

const panelOf = (element: Element) => element.closest("[data-settings-panel]");

async function openTab(name: string) {
  const user = userEvent.setup();
  render(<SettingsPage />);
  await user.click(await screen.findByRole("tab", { name }));
}

// Settings frames (2026-12-12): the fields sit in a frame, informative texts stay outside.
describe("settings frames", () => {
  it("starts the Usenet frame at Host and leaves the quota alert outside", async () => {
    render(<SettingsPage />);
    const host = await screen.findByLabelText("Host");
    expect(panelOf(host)).not.toBeNull();
    expect(panelOf(screen.getByText("Shared connections quota"))).toBeNull();
  });

  it("keeps the NZBGet intro outside the NZBGet frame", async () => {
    await openTab("Download client");
    const intro = await screen.findByText(/^NZBGet receiving the NZB/);
    expect(panelOf(intro)).toBeNull();
    expect(panelOf(screen.getByLabelText(/^Host/))).not.toBeNull();
  });

  it("puts the client categories and the forum rules in two frames", async () => {
    await openTab("Categories");
    const sonarr = panelOf(await screen.findByLabelText("Client category for Sonarr"));
    const rules = panelOf(screen.getByText("Forum category rules"));
    expect(sonarr).not.toBeNull();
    expect(rules).not.toBeNull();
    expect(rules).not.toBe(sonarr);
  });

  it("keeps the save button of a tab outside its frames", async () => {
    await openTab("Queue");
    const save = await screen.findByRole("button", { name: "Save" });
    expect(panelOf(save)).toBeNull();
    expect(panelOf(screen.getByLabelText(/history/i))).not.toBeNull();
  });
});
