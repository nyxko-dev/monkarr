import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import type { QueueItem } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(), clearQueue: vi.fn(),
  retryQueueItem: vi.fn(), redownloadQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams() }));

const LONG = "Une.Release.Fictive.Tres.Longue.Sans.Espace.S01E01.MULTi.1080p.WEB.x264-GROUPEFICTIF";

const ITEM: QueueItem = {
  id: 1, source: "rss", priority: false, feed_id: 1, feed_name: "Un-flux-fictif-au-nom-tres-long-sans-espace", release_name: LONG,
  filename: `${LONG}.mkv`, groups: ["alt.binaries.example"], pub_date: null, post_date: null, category_label: null,
  category_target: "sonarr", client_category: null, status: "error", triggered_at: "2026-12-10T08:00:00Z", started_at: null,
  sending_at: null, finished_at: "2026-12-10T08:04:00Z", attempts: 1, error_code: "client_not_configured", error_message: null,
  download_client: null, download_id: null, download_phase: null, download_gone: false, download_final_status: null,
  run_id: null, log_lines: 0,
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getQueue.mockResolvedValue({ items: [ITEM] });
  endpoints.getQueueLogs.mockResolvedValue({ lines: [], attempt: 1, done: true });
});

const renderPage = () => render(<QueueProvider><QueuePage /></QueueProvider>);

// jsdom does no layout: these tests pin the CSS that keeps the table within the page on desktop.
describe("queue table on desktop (no horizontal scrollbar)", () => {
  it("drops the minimum table width from the desktop width on", async () => {
    renderPage();
    await screen.findByText(LONG);
    const table = document.querySelector("[data-queue-table]")!;
    expect(table).toHaveClass("min-w-[56rem]", "lg:min-w-0", "w-full");
  });

  it("lets the release and its file name break anywhere", async () => {
    renderPage();
    expect(await screen.findByText(LONG)).toHaveClass("[overflow-wrap:anywhere]");
    expect(screen.getByText(`${LONG}.mkv`)).toHaveClass("[overflow-wrap:anywhere]");
  });

  it("lets a long feed name and an error code wrap", async () => {
    renderPage();
    await screen.findByText(LONG);
    expect(document.querySelector("[data-source]")).toHaveClass("whitespace-normal", "[overflow-wrap:anywhere]");
    expect(screen.getByText("(client_not_configured)")).toHaveClass("[overflow-wrap:anywhere]");
  });

  it("never lets the details widen the table", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: `Show the details of ${LONG}` }));
    expect(document.querySelector("[data-details-box]")).toHaveClass("w-0", "min-w-full");
  });
});
