import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FeedsPage } from "@/components/feeds/feeds-page";
import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { Feed, QueueItem } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  getFeeds: vi.fn(), createFeed: vi.fn(), updateFeed: vi.fn(), deleteFeed: vi.fn(), testFeed: vi.fn(),
  getQueue: vi.fn(), retryQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(), getQueueDownload: vi.fn(),
  getSettings: vi.fn(), updateSettings: vi.fn(), regenerateApiKey: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const FEED: Feed = {
  id: 1, name: "Forum fictif", url: "https://forum.example.invalid/rss", media_type: "movie",
  newznab_category: 2000, category_target: "radarr", client_category: null, user_agent: null, headers: [],
  use_byparr: false, enabled: true, retention_days: 30,
  mapping: { subject: ["filename"], release: ["release", "title"], groups: ["group"], password: ["password"], pub_date: ["pubDate"], title: ["title"], guid: ["guid"], link: ["link"], category: ["category"], language: ["language"], subtitles: ["subtitles"], size: ["size", "enclosure@length"], poster: ["author", "dc:creator"] },
  last_checked_at: "2026-12-10T08:30:00Z",
  last_status: { ok: false, http_status: null, item_count: null, error_code: "timeout", message: "Timed out" },
  item_stats: { total: 5, indexed: 4, active: 0, sent: 0, failed: 1 },
  created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z",
};
const QUEUED: QueueItem = {
  id: 1, source: "rss", priority: false, feed_id: 1, feed_name: "Forum fictif", release_name: "Release.Fictive", filename: "fichier", groups: [],
  pub_date: null, post_date: null, category_label: null, log_lines: 0, category_target: "radarr", client_category: null, status: "searching", triggered_at: null,
  started_at: null, sending_at: null, finished_at: null, attempts: 2, error_code: null, error_message: null, download_client: null, download_id: null, download_phase: null, download_gone: false, download_final_status: null, run_id: null,
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
  endpoints.getFeeds.mockResolvedValue([FEED]);
  endpoints.getQueue.mockResolvedValue({ items: [QUEUED] });
  endpoints.getSettings.mockResolvedValue({
    usenet: { host: null, port: 563, ssl: true, username: null, password: { configured: false }, connections: 4 },
    nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false } },
    download_client: { active: "nzbget" },
    sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false } },
    categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
    search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false },
    indexer: { api_key_configured: true, public_url: null, rss_cache_seconds: 300 },
    queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
    labels: DEFAULT_LABELS,
    exclusions: { entries: [] },
  });
});

describe("French rendering of feeds, queue and indexer", () => {
  it("renders the feed list and its last check error in French", async () => {
    render(<I18nProvider><FeedsPage /></I18nProvider>);
    expect(await screen.findByRole("heading", { level: 1, name: "Flux RSS" })).toBeInTheDocument();
    const row = screen.getByText("Forum fictif").closest("tr")!;
    expect(within(row).getByText("Films")).toBeInTheDocument();
    expect(within(row).getByText("Le flux n’a pas répondu à temps.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ajouter un flux" })).toBeInTheDocument();
  });

  it("renders the entries of a feed in French", async () => {
    render(<I18nProvider><FeedsPage /></I18nProvider>);
    const row = (await screen.findByText("Forum fictif")).closest("tr")!;
    const stats = within(row).getByRole("group", { name: "Entrées de Forum fictif" });
    expect(stats).toHaveTextContent("5 en base");
    expect(stats).toHaveTextContent("4 indexées");
    expect(stats).toHaveTextContent("1 en échec");
    expect(screen.getByRole("columnheader", { name: "Entrées" })).toBeInTheDocument();
  });

  it("renders the feed form, the test button and the Byparr field in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><FeedsPage /></I18nProvider>);
    await user.click(await screen.findByRole("button", { name: "Ajouter un flux" }));
    expect(screen.getByRole("button", { name: "Tester / Valider le flux" })).toBeInTheDocument();
    expect(await screen.findByText(/Byparr n’est pas configuré/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Réglages > Byparr" })).toBeInTheDocument();
  });

  it("maps a server validation detail of a feed to a French line", async () => {
    endpoints.createFeed.mockRejectedValue(
      new ApiError(422, "validation_error", "x", { details: [{ loc: ["body", "newznab_category"], type: "int_parsing", msg: "m" }] }),
    );
    const user = userEvent.setup();
    render(<I18nProvider><FeedsPage /></I18nProvider>);
    await user.click(await screen.findByRole("button", { name: "Ajouter un flux" }));
    await user.type(screen.getByLabelText(/^Nom/), "N");
    await user.type(screen.getByLabelText(/^URL du flux/), "https://x.example.invalid/rss");
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText(/Catégorie Newznab : nombre invalide/)).toBeInTheDocument();
  });

  it("renders the queue with French statuses and actions", async () => {
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    expect(await screen.findByRole("heading", { level: 1, name: "File d’attente" })).toBeInTheDocument();
    const row = (await screen.findByText("Release.Fictive")).closest("tr")!;
    expect(within(row).getByText("Recherche", { selector: "[data-status]" })).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Annuler Release.Fictive" })).toBeInTheDocument();
  });

  it("renders the Indexer tab in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("tab", { name: "Indexeur" }));
    expect(screen.getByRole("button", { name: "Générer une nouvelle clé" })).toBeInTheDocument();
    expect(screen.getByText("••••• configurée")).toBeInTheDocument();
    expect(screen.getByLabelText("URL Newznab à coller dans Prowlarr")).toBeInTheDocument();
  });
});
