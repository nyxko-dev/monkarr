import { render, screen, waitFor, within } from "@testing-library/react";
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
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3 },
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

async function openTab(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("tab", { name: "nzb-monkey-go" }));
  return {
    timestamp: screen.getByRole("group", { name: "With a post time" }),
    day: screen.getByRole("group", { name: "Day only" }),
  };
}

describe("nzb-monkey-go settings tab", () => {
  it("shows the saved values of both groups", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { timestamp, day } = await openTab(user);
    expect(within(timestamp).getByLabelText(/Hours before/)).toHaveValue(1);
    expect(within(timestamp).getByLabelText(/Hours after/)).toHaveValue(1);
    expect(within(day).getByLabelText(/Hours before/)).toHaveValue(6);
    expect(within(day).getByLabelText(/Hours after/)).toHaveValue(6);
  });

  it("explains the scanned range of each group", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    expect(screen.getByText("Scanned range: post time − 1 h to post time + 1 h.")).toBeInTheDocument();
    expect(screen.getByText(/Scanned range: day 00:00 − 6 h to day 24:00 \+ 6 h/)).toBeInTheDocument();
  });

  it("uses number inputs bounded 1..168 with step 1", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    const back = within(day).getByLabelText(/Hours before/);
    const forward = within(day).getByLabelText(/Hours after/);
    expect([back.getAttribute("type"), back.getAttribute("min"), back.getAttribute("max"), back.getAttribute("step")]).toEqual(["number", "1", "168", "1"]);
    expect([forward.getAttribute("min"), forward.getAttribute("max")]).toEqual(["1", "168"]);
  });

  it("disables Save until a value changes", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.clear(within(day).getByLabelText(/Hours before/));
    await user.type(within(day).getByLabelText(/Hours before/), "12");
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("refuses 0 hours before and does not call the API", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    await user.clear(within(day).getByLabelText(/Hours before/));
    await user.type(within(day).getByLabelText(/Hours before/), "0");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid number of hours: a whole number between 1 and 168.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses 169 hours after", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { timestamp } = await openTab(user);
    await user.clear(within(timestamp).getByLabelText(/Hours after/));
    await user.type(within(timestamp).getByLabelText(/Hours after/), "169");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid number of hours: a whole number between 1 and 168.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses 0 hours after and does not call the API", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    await user.clear(within(day).getByLabelText(/Hours after/));
    await user.type(within(day).getByLabelText(/Hours after/), "0");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid number of hours: a whole number between 1 and 168.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("sends only the changed margins", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    await user.clear(within(day).getByLabelText(/Hours after/));
    await user.type(within(day).getByLabelText(/Hours after/), "2");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.calls[0]![0]).toEqual({ search_window: { day_hours_forward: 2 } });
    expect(await screen.findByText("Search window saved.")).toBeInTheDocument();
  });

  it("restores the defaults in the form without saving", async () => {
    endpoints.getSettings.mockResolvedValue({
      ...SETTINGS,
      search_window: { timestamp_hours_back: 5, timestamp_hours_forward: 4, day_hours_back: 24, day_hours_forward: 2, overview_timeout: 90, overview_retries: 7 },
    });
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { timestamp, day } = await openTab(user);
    await user.click(screen.getByRole("button", { name: "Restore defaults" }));
    expect(within(timestamp).getByLabelText(/Hours before/)).toHaveValue(1);
    expect(within(timestamp).getByLabelText(/Hours after/)).toHaveValue(1);
    expect(within(day).getByLabelText(/Hours before/)).toHaveValue(6);
    expect(within(day).getByLabelText(/Hours after/)).toHaveValue(6);
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("shows the API error when the save fails", async () => {
    const { ApiError } = await import("@/lib/api/client");
    endpoints.updateSettings.mockRejectedValue(new ApiError(503, "settings_unavailable", "boom"));
    const user = userEvent.setup();
    render(<SettingsPage />);
    const { day } = await openTab(user);
    await user.clear(within(day).getByLabelText(/Hours after/));
    await user.type(within(day).getByLabelText(/Hours after/), "2");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("renders in French with the same product name as tab label", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("tab", { name: "nzb-monkey-go" }));
    const timestamp = screen.getByRole("group", { name: "Avec l’heure du post" });
    expect(screen.getByRole("group", { name: "Jour seul" })).toBeInTheDocument();
    expect(within(timestamp).getByLabelText(/Heures avant/)).toHaveValue(1);
    expect(screen.getByRole("button", { name: "Rétablir les valeurs par défaut" })).toBeInTheDocument();
    expect(screen.getByText(/Plage parcourue : jour 00:00 − 6 h à jour 24:00 \+ 6 h/)).toBeInTheDocument();
  });

  it("shows the Usenet server requests group with the saved values", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    const group = screen.getByRole("group", { name: "Usenet server requests" });
    const timeout = within(group).getByLabelText(/Overview timeout \(seconds\)/);
    const retries = within(group).getByLabelText(/Overview retries/);
    expect([timeout, retries].map((input) => input.getAttribute("type"))).toEqual(["number", "number"]);
    expect([timeout.getAttribute("min"), timeout.getAttribute("max")]).toEqual(["1", "300"]);
    expect([retries.getAttribute("min"), retries.getAttribute("max")]).toEqual(["1", "10"]);
    expect(timeout).toHaveValue(15);
    expect(retries).toHaveValue(3);
  });

  it("refuses a timeout of 0 and does not call the API", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    const group = screen.getByRole("group", { name: "Usenet server requests" });
    await user.clear(within(group).getByLabelText(/Overview timeout/));
    await user.type(within(group).getByLabelText(/Overview timeout/), "0");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid timeout: a whole number of seconds between 1 and 300.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("refuses 11 retries", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    const group = screen.getByRole("group", { name: "Usenet server requests" });
    await user.clear(within(group).getByLabelText(/Overview retries/));
    await user.type(within(group).getByLabelText(/Overview retries/), "11");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid number of retries: a whole number between 1 and 10.")).toBeInTheDocument();
    expect(endpoints.updateSettings).not.toHaveBeenCalled();
  });

  it("sends only the changed overview value", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    const group = screen.getByRole("group", { name: "Usenet server requests" });
    await user.clear(within(group).getByLabelText(/Overview timeout/));
    await user.type(within(group).getByLabelText(/Overview timeout/), "60");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(endpoints.updateSettings).toHaveBeenCalled());
    expect(endpoints.updateSettings.mock.calls[0]![0]).toEqual({ search_window: { overview_timeout: 60 } });
  });

  it("restores the overview defaults 15 s and 3 retries", async () => {
    endpoints.getSettings.mockResolvedValue({
      ...SETTINGS,
      search_window: { ...SETTINGS.search_window, overview_timeout: 90, overview_retries: 7 },
    });
    const user = userEvent.setup();
    render(<SettingsPage />);
    await openTab(user);
    const group = screen.getByRole("group", { name: "Usenet server requests" });
    expect(within(group).getByLabelText(/Overview timeout/)).toHaveValue(90);
    await user.click(screen.getByRole("button", { name: "Restore defaults" }));
    expect(within(group).getByLabelText(/Overview timeout/)).toHaveValue(15);
    expect(within(group).getByLabelText(/Overview retries/)).toHaveValue(3);
  });

  it("renders the Usenet server requests group in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("tab", { name: "nzb-monkey-go" }));
    const group = screen.getByRole("group", { name: "Requêtes au serveur Usenet" });
    expect(within(group).getByLabelText(/Délai des requêtes d’aperçu \(secondes\)/)).toHaveValue(15);
    expect(within(group).getByLabelText(/Nombre d’essais/)).toHaveValue(3);
  });
});
