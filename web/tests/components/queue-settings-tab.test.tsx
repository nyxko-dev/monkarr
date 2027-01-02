import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { PublicSettings } from "@/lib/api/types";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({ getSettings: vi.fn(), updateSettings: vi.fn() }));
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
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
});

async function openTab() {
  const user = userEvent.setup();
  render(<SettingsPage />);
  await user.click(await screen.findByRole("tab", { name: "Queue" }));
  return user;
}
const days = () => screen.getByLabelText(/History duration/);

describe("Queue settings tab", () => {
  it("is one of the settings tabs", async () => {
    render(<SettingsPage />);
    expect(await screen.findByRole("tab", { name: "Queue" })).toBeInTheDocument();
  });

  it("shows the saved history duration", async () => {
    await openTab();
    expect(days()).toHaveValue(30);
  });

  it("keeps Save disabled until the value changes", async () => {
    const user = await openTab();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.clear(days());
    await user.type(days(), "45");
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("saves only the queue section", async () => {
    endpoints.updateSettings.mockResolvedValue({ ...SETTINGS, queue: { history_days: 45 } });
    const user = await openTab();
    await user.clear(days());
    await user.type(days(), "45");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ queue: { history_days: 45 } }));
    expect(await screen.findByText("Queue settings saved.")).toBeInTheDocument();
  });

  it.each(["0", "366", ""])("refuses %j days without calling the server", async (value) => {
    const user = await openTab();
    await user.clear(days());
    if (value !== "") await user.type(days(), value);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/a whole number of days between 1 and 365/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("shows the server refusal", async () => {
    endpoints.updateSettings.mockRejectedValue(new ApiError(500, "internal_error", "x"));
    const user = await openTab();
    await user.clear(days());
    await user.type(days(), "45");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
