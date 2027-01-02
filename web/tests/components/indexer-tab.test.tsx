import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  getSettings: vi.fn(), updateSettings: vi.fn(), testUsenet: vi.fn(), testNzbget: vi.fn(), changePassword: vi.fn(),
  regenerateApiKey: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const SETTINGS: PublicSettings = {
  usenet: { host: "news.example.invalid", port: 563, ssl: true, username: "user", password: { configured: true }, connections: 4 },
  nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false }, api_profile: "auto" },
  download_client: { active: "nzbget" },
  sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false }, api_profile: "auto" },
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false },
  indexer: { api_key_configured: true, public_url: null, rss_cache_seconds: 300 },
  queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
  labels: DEFAULT_LABELS,
  exclusions: { entries: [] },
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
});

async function openTab(settings: PublicSettings = SETTINGS) {
  endpoints.getSettings.mockResolvedValue(settings);
  const user = userEvent.setup();
  render(<SettingsPage />);
  await user.click(await screen.findByRole("tab", { name: "Indexer" }));
  return user;
}

describe("Indexer tab", () => {
  it("is the last tab of the settings", async () => {
    render(<SettingsPage />);
    const tabs = await screen.findAllByRole("tab");
    expect(tabs[tabs.length - 1]).toHaveTextContent("Indexer");
  });

  it("shows the Newznab URL from the page origin when no public URL is set", async () => {
    await openTab();
    expect(screen.getByLabelText("Newznab URL to paste in Prowlarr")).toHaveValue(`${window.location.origin}/newznab`);
  });

  it("uses the saved public URL, without a trailing slash", async () => {
    await openTab({ ...SETTINGS, indexer: { ...SETTINGS.indexer, public_url: "https://monkarr.example.invalid/" } });
    expect(screen.getByLabelText("Newznab URL to paste in Prowlarr")).toHaveValue("https://monkarr.example.invalid/newznab");
  });

  it("shows the key as configured, never its value", async () => {
    await openTab();
    expect(screen.getByText("••••• configured")).toBeInTheDocument();
    expect(screen.queryByTestId("new-api-key")).toBeNull();
  });

  it("generates the first key without a confirmation and shows it once", async () => {
    endpoints.regenerateApiKey.mockResolvedValue({ api_key: "fictional-key-0001" });
    const user = await openTab({ ...SETTINGS, indexer: { ...SETTINGS.indexer, api_key_configured: false } });
    expect(screen.getByText("No key yet")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Generate a key" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await screen.findByLabelText("New API key")).toHaveValue("fictional-key-0001");
    expect(screen.getByText("Copy this key now: it will not be shown again.")).toBeInTheDocument();
    expect(screen.getByText("••••• configured")).toBeInTheDocument();
  });

  it("asks for a confirmation before replacing an existing key", async () => {
    endpoints.regenerateApiKey.mockResolvedValue({ api_key: "fictional-key-0002" });
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Generate a new key" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/previous key stops working/)).toBeInTheDocument();
    expect(endpoints.regenerateApiKey).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Generate" }));
    expect(await screen.findByLabelText("New API key")).toHaveValue("fictional-key-0002");
  });

  it("keeps the current key when the confirmation is declined", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Generate a new key" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep the current key" }));
    expect(endpoints.regenerateApiKey).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("New API key")).toBeNull();
  });

  it("copies the new key and hides it on request", async () => {
    endpoints.regenerateApiKey.mockResolvedValue({ api_key: "fictional-key-0003" });
    const user = await openTab();
    const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    await user.click(screen.getByRole("button", { name: "Generate a new key" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Generate" }));
    const panel = await screen.findByTestId("new-api-key");
    await user.click(within(panel).getByRole("button", { name: "Copy" }));
    expect(write).toHaveBeenCalledWith("fictional-key-0003");
    expect(await within(panel).findByText("Copied to the clipboard.")).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "I copied it, hide it" }));
    expect(screen.queryByLabelText("New API key")).toBeNull();
    expect(screen.queryByText("fictional-key-0003")).toBeNull();
  });

  it("does not show the key again after a reload of the settings", async () => {
    endpoints.regenerateApiKey.mockResolvedValue({ api_key: "fictional-key-0004" });
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Generate a new key" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Generate" }));
    await screen.findByLabelText("New API key");
    expect(endpoints.getSettings).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(endpoints.getSettings.mock.results)).not.toContain("fictional-key-0004");
  });

  it("explains a failed generation", async () => {
    endpoints.regenerateApiKey.mockRejectedValue(new ApiError(0, "network_error", "x"));
    const user = await openTab({ ...SETTINGS, indexer: { ...SETTINGS.indexer, api_key_configured: false } });
    await user.click(screen.getByRole("button", { name: "Generate a key" }));
    expect(await screen.findByText(/Unable to reach the server/)).toBeInTheDocument();
    expect(screen.queryByLabelText("New API key")).toBeNull();
  });

  it("saves the public URL and the cache duration as a partial update", async () => {
    const user = await openTab();
    await user.type(screen.getByLabelText(/^Public URL/), "https://monkarr.example.invalid");
    const cache = screen.getByLabelText(/^RSS cache duration/);
    await user.clear(cache);
    await user.type(cache, "600");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.calls[0]![0]).toEqual({
      indexer: { public_url: "https://monkarr.example.invalid", rss_cache_seconds: 600 },
    });
  });

  it("refuses a cache duration out of range without calling the server", async () => {
    const user = await openTab();
    const cache = screen.getByLabelText(/^RSS cache duration/);
    await user.clear(cache);
    await user.type(cache, "10");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/between 30 and 86400/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("shows the Prowlarr, Sonarr/Radarr and download client setup help", async () => {
    await openTab();
    expect(screen.getByText(/^Prowlarr: add an indexer of type Generic Newznab/)).toBeInTheDocument();
    expect(screen.getByText(/must NOT be a folder your download client watches/)).toBeInTheDocument();
    expect(screen.getByText(/through their NZBGet or SABnzbd download client/)).toBeInTheDocument();
  });
});
