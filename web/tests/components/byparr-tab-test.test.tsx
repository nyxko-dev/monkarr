import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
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
const OK = { ok: true, diagnostic_code: "ok", message: "fine", version: "2.1.0" };

describe("Byparr tab link and test (R14.8)", () => {
  it("links the first Byparr word to the official repository", async () => {
    await openTab();
    const link = screen.getByRole("link", { name: "Byparr" });
    expect(link).toHaveAttribute("href", "https://github.com/ThePhaseless/Byparr");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("tests the saved URL and shows the outcome with the version", async () => {
    endpoints.testByparr.mockResolvedValue(OK);
    const user = await openTab({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    await user.click(screen.getByRole("button", { name: "Test" }));
    expect(await screen.findByText("Version: 2.1.0")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("saves the unsaved URL before testing it", async () => {
    endpoints.updateSettings.mockResolvedValue({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    endpoints.testByparr.mockResolvedValue(OK);
    const user = await openTab();
    await user.type(screen.getByLabelText(/^Byparr URL/), BYPARR);
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    await waitFor(() => expect(endpoints.testByparr).toHaveBeenCalled());
    expect(endpoints.updateSettings).toHaveBeenCalledWith({ byparr: { url: BYPARR } });
  });

  it("does not test when the typed URL is invalid", async () => {
    const user = await openTab();
    await user.type(screen.getByLabelText(/^Byparr URL/), "byparr:8191");
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(endpoints.testByparr).not.toHaveBeenCalled();
  });

  it("shows a failed diagnostic as an error", async () => {
    endpoints.testByparr.mockResolvedValue({ ok: false, diagnostic_code: "not_configured", message: "x", version: null });
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Test" }));
    expect(await screen.findByText("Code: not_configured")).toBeInTheDocument();
  });

  it("explains a test page Byparr could not open", async () => {
    endpoints.testByparr.mockResolvedValue({ ok: false, diagnostic_code: "challenge_failed", message: "x", version: "2.1.0" });
    const user = await openTab({ ...SETTINGS, byparr: { url: BYPARR, timeout_seconds: 60 } });
    await user.click(screen.getByRole("button", { name: "Test" }));
    expect(await screen.findByText(/^Byparr answered but could not open the test page/)).toBeInTheDocument();
    expect(screen.getByText("Code: challenge_failed")).toBeInTheDocument();
  });
});

describe("Byparr timeout field (R14.8)", () => {
  it("shows the saved timeout, 60 seconds by default", async () => {
    await openTab();
    expect(screen.getByLabelText(/^Byparr timeout/)).toHaveValue("60");
  });

  it("saves a changed timeout alone", async () => {
    endpoints.updateSettings.mockResolvedValue({ ...SETTINGS, byparr: { url: null, timeout_seconds: 120 } });
    const user = await openTab();
    const field = screen.getByLabelText(/^Byparr timeout/);
    await user.clear(field);
    await user.type(field, "120");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalledWith({ byparr: { timeout_seconds: 120 } }));
  });

  it("refuses a timeout out of bounds without calling the server", async () => {
    const user = await openTab();
    const field = screen.getByLabelText(/^Byparr timeout/);
    await user.clear(field);
    await user.type(field, "5");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/^Invalid timeout/)).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });
});

describe("Settings deep link", () => {
  it("opens the Byparr tab from ?tab=byparr", async () => {
    window.history.pushState({}, "", "/settings?tab=byparr");
    try {
      render(<SettingsPage />);
      expect(await screen.findByRole("tab", { name: "Byparr", selected: true })).toBeInTheDocument();
    } finally {
      window.history.pushState({}, "", "/");
    }
  });

  it("keeps the first tab by default", async () => {
    render(<SettingsPage />);
    expect(await screen.findByRole("tab", { name: "Usenet provider", selected: true })).toBeInTheDocument();
  });
});
