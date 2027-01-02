import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import type { DownloadProgress, QueueItem, QueueStatus } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(), clearQueue: vi.fn(),
  retryQueueItem: vi.fn(), redownloadQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams() }));

const NZO_ID = "SABnzbd_nzo_fictif01";

function item(id: number, status: QueueStatus, patch: Partial<QueueItem> = {}): QueueItem {
  return {
    id, source: "manual", priority: false, feed_id: null, feed_name: null, release_name: `Release.${id}`, filename: `subject-${id}`,
    groups: ["alt.binaries.example"], pub_date: null, post_date: "05.12.2025", category_label: null,
    category_target: "sonarr", client_category: null, status, triggered_at: "2026-12-10T08:00:00Z", started_at: "2026-12-10T08:01:00Z",
    sending_at: "2026-12-10T08:03:00Z", finished_at: "2026-12-10T08:04:00Z", attempts: 1, error_code: null, error_message: null,
    download_client: "sabnzbd", download_id: NZO_ID, download_phase: null, download_gone: false, download_final_status: null,
    run_id: null, log_lines: 0, ...patch,
  };
}

const progress = (patch: Partial<DownloadProgress> = {}): DownloadProgress => ({
  client: "sabnzbd", download_id: NZO_ID, phase: "post_processing", client_status: "Extracting", total_bytes: 1000,
  downloaded_bytes: 1000, remaining_bytes: 0, percent: 100, download_rate_bps: null, eta_seconds: null, health_permille: null,
  post_stage: "Extracting", post_stage_progress_permille: null, post_info: null, final_status: null,
  messages: [{ kind: "info", time: "2026-12-10T08:04:30Z", text: "Unpack: Unpacked 1 file" }], checked_at: "2026-12-10T08:05:00Z", ...patch,
});

function renderPage(items: QueueItem[]) {
  endpoints.getQueue.mockResolvedValue({ items });
  return render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
}

const rowOf = async (name: string) => (await screen.findByText(name)).closest("tr")!;

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  endpoints.getQueueLogs.mockResolvedValue({ lines: [], attempt: 1, done: true });
  endpoints.getQueueDownload.mockResolvedValue(progress());
});

describe("queue entry sent to SABnzbd (ADR 0021)", () => {
  it("names the client of a sent entry", async () => {
    renderPage([item(1, "sent_to_client")]);
    expect(within(await rowOf("Release.1")).getByText("in SABnzbd")).toHaveAttribute("data-client", "sabnzbd");
  });

  it("names NZBGet for an entry NZBGet received", async () => {
    renderPage([item(1, "sent_to_client", { download_client: "nzbget", download_id: "42" })]);
    expect(within(await rowOf("Release.1")).getByText("in NZBGet")).toBeInTheDocument();
  });

  it("says that SABnzbd no longer has a gone entry", async () => {
    renderPage([item(1, "sent_to_client", { download_phase: "completed", download_gone: true })]);
    expect(within(await rowOf("Release.1")).getByText("No longer in SABnzbd")).toBeInTheDocument();
  });

  it("never offers to force a duplicate deleted in SABnzbd", async () => {
    renderPage([item(1, "sent_to_client", { download_phase: "deleted", download_final_status: "DELETED/COPY" })]);
    await rowOf("Release.1");
    expect(screen.queryByRole("button", { name: /^Force the download of / })).toBeNull();
  });

  it("names SABnzbd in the stop dialog", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "downloading" })]);
    await user.click(await screen.findByRole("button", { name: "Stop the download of Release.1" }));
    expect(within(screen.getByRole("dialog")).getByText(/^SABnzbd stops the download of/)).toBeInTheDocument();
  });

  it("shows the SABnzbd stage, its messages and the info kind in the details", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "post_processing" })]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    expect(await screen.findByText("SABnzbd messages")).toBeInTheDocument();
    expect(screen.getByText("Unpack: Unpacked 1 file")).toBeInTheDocument();
    expect(screen.getByText("Info")).toBeInTheDocument();
    expect(screen.getAllByText(/Unpacking/).length).toBeGreaterThan(0);
  });

  it("names SABnzbd in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    renderPage([item(1, "sent_to_client")]);
    expect(within(await rowOf("Release.1")).getByText("dans SABnzbd")).toBeInTheDocument();
  });
});
