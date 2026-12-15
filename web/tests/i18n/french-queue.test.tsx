import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { QueueItem } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueLogs: vi.fn(), getQueueDownload: vi.fn(), createQueueItem: vi.fn(),
  getSettings: vi.fn(), updateSettings: vi.fn(), parseText: vi.fn(), parseImage: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/queue",
  useSearchParams: () => new URLSearchParams("item=1"),
}));

const ITEM: QueueItem = {
  id: 1, source: "manual", priority: true, feed_id: null, feed_name: null, release_name: "Release.Fictive", filename: "sujet",
  groups: [], pub_date: null, post_date: "05.12.2025", category_label: null, category_target: "sonarr", nzbget_category: null,
  status: "error", triggered_at: null, started_at: "2026-12-10T08:01:00Z", finished_at: null, attempts: 1,
  error_code: "nzb_not_found", error_message: null, nzbget_id: null, download_phase: null, download_gone: false, download_final_status: null, run_id: null, log_lines: 2,
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
  endpoints.getQueue.mockResolvedValue({ items: [ITEM] });
  endpoints.getQueueLogs.mockResolvedValue({
    lines: [{ seq: 1, at: "2026-12-10T08:02:00Z", level: "error", message: "boom" }],
    attempt: 1,
    done: true,
  });
  endpoints.getSettings.mockResolvedValue({
    usenet: { host: null, port: 563, ssl: true, username: null, password: { configured: false }, connections: 4 },
    nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false } },
    categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
    search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3 },
    indexer: { api_key_configured: false, public_url: null, rss_cache_seconds: 300 },
    queue: { history_days: 30 },
    labels: DEFAULT_LABELS,
    exclusions: { entries: [] },
  });
});

describe("French rendering of the queue entries", () => {
  it("shows the source and priority badges in French", async () => {
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    const row = (await screen.findByText("Release.Fictive")).closest("tr")!;
    expect(within(row).getByText("Manuel")).toBeInTheDocument();
    expect(within(row).getByText("Prioritaire")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Origine" })).toBeInTheDocument();
  });

  it("shows the stepper and the log of an expanded entry in French", async () => {
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    const steps = await screen.findByRole("list", { name: "Étapes de l’entrée" });
    expect(steps.querySelector("[data-step=searching]")).toHaveTextContent("Recherche, arrêtée ici : erreur");
    expect(steps.querySelector("[data-step=queued]")).toHaveTextContent("En file, terminée");
    const log = screen.getByRole("log", { name: "Journal de nzb-monkey-go" });
    expect(await within(log).findByText("boom")).toBeInTheDocument();
    expect(log).toHaveTextContent("[erreur] boom");
  });

  it("asks for the removal confirmation in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    await user.click(await screen.findByRole("button", { name: "Retirer Release.Fictive de la liste" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Retirer cet élément ?")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Retirer l’élément" })).toBeInTheDocument();
  });

  it("offers to force a download deleted as a copy in French", async () => {
    endpoints.getQueue.mockResolvedValue({
      items: [{ ...ITEM, status: "sent_to_nzbget", error_code: null, nzbget_id: 7, download_phase: "deleted", download_final_status: "DELETED/COPY" }],
    });
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    const force = await screen.findByRole("button", { name: "Forcer le téléchargement de Release.Fictive" });
    expect(force).toHaveTextContent("Forcer le téléchargement");
  });

  it("translates the toggle of the details", async () => {
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    expect(await screen.findByRole("button", { name: "Afficher le détail de Release.Fictive" })).toBeInTheDocument();
  });
});

describe("French rendering of the launch and of the Queue settings", () => {
  it("renders the Jump the queue switch in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.click(screen.getByRole("button", { name: "Saisir les champs à la main" }));
    expect(screen.getByRole("checkbox", { name: "Passer devant la file" })).toHaveAccessibleDescription(/juste après celle en cours/);
  });

  it("renders the Settings link of a 409 in French", async () => {
    endpoints.createQueueItem.mockRejectedValue(new ApiError(409, "usenet_not_configured", "x"));
    endpoints.parseText.mockResolvedValue({
      ocr_text: null,
      fields: {
        subject: "SUJET-FICTIF", title: null, groups: ["alt.binaries.example"], poster: null, post_age: null,
        post_date: "05.12.2025", post_timestamp: null, post_time: null, category_label: null, category_target: "none",
        display_title: null, languages: null, source: "labels", warnings: [],
      },
    });
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
    event.clipboardData = { files: [], items: [], getData: (f: string) => (f === "text/plain" ? "x" : "") };
    document.body.dispatchEvent(event);
    await screen.findByDisplayValue("SUJET-FICTIF");
    await user.click(screen.getByRole("button", { name: "Ajouter à la file" }));
    expect(await screen.findByText(/Le fournisseur Usenet n’est pas configuré/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ouvrir les paramètres" })).toHaveAttribute("href", "/settings");
  });

  it("renders the Queue tab in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("tab", { name: "File d’attente" }));
    expect(screen.getByLabelText(/Durée de l’historique \(jours\)/)).toHaveValue(30);
    await user.clear(screen.getByLabelText(/Durée de l’historique/));
    await user.type(screen.getByLabelText(/Durée de l’historique/), "400");
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(screen.getByText(/un nombre entier de jours entre 1 et 365/)).toBeInTheDocument());
  });
});
