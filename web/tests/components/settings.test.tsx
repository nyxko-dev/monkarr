import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [{ pattern: "*Séries*", target: "sonarr", client_category: null }] },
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

describe("settings secrets", () => {
  it("shows the configured badge and an empty input for a stored secret", async () => {
    render(<SettingsPage />);
    expect(await screen.findByText("••••• configured")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("keeps the stored secret when saving without typing one", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await user.clear(await screen.findByLabelText("Number of connections", { exact: false }));
    await user.type(screen.getByLabelText("Number of connections", { exact: false }), "6");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    const usenet = endpoints.updateSettings.mock.calls[0]![0].usenet;
    expect(usenet.connections).toBe(6);
    expect(usenet).not.toHaveProperty("password");
    expect(usenet).not.toHaveProperty("clear_password");
  });

  it("sends clear_password after the explicit Clear action", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await user.click(await screen.findByRole("button", { name: /Clear/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.calls[0]![0].usenet.clear_password).toBe(true);
  });

  it("replaces the secret when a new one is typed and empties the input after saving", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const input = await screen.findByLabelText("Password");
    await user.type(input, "new-secret");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings.mock.calls[0]![0].usenet.password).toBe("new-secret"));
    await waitFor(() => expect(screen.getByLabelText("Password")).toHaveValue(""));
  });

  it("saves unsaved changes before testing the connection", async () => {
    endpoints.testUsenet.mockResolvedValue({ ok: false, diagnostic_code: "too_many_connections", message: "x" });
    const user = userEvent.setup();
    render(<SettingsPage />);
    const host = await screen.findByLabelText(/^Host/);
    await user.type(host, "x");
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    await waitFor(() => expect(endpoints.testUsenet).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.invocationCallOrder[0]!).toBeLessThan(endpoints.testUsenet.mock.invocationCallOrder[0]!);
    expect(await screen.findByText(/502 too many connections: the account/)).toBeInTheDocument();
  });

  it("shows the shared-quota warning on the Usenet tab", async () => {
    render(<SettingsPage />);
    expect(await screen.findByText(/"502 too many connections"/)).toBeInTheDocument();
  });
});
