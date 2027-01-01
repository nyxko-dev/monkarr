import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { QueueDetails } from "@/components/queue/queue-details";
import type { DownloadPhase, DownloadProgress, QueueItem, QueueLogLine, QueueLogs, QueueStatus } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(),
  retryQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

function item(id: number, status: QueueStatus, patch: Partial<QueueItem> = {}): QueueItem {
  return {
    id, source: "manual", priority: false, feed_id: null, feed_name: null, release_name: `Release.${id}`, filename: `subject-${id}`,
    groups: ["alt.binaries.example"], pub_date: null, post_date: "05.12.2025", category_label: null, category_target: "sonarr",
    client_category: null, status, triggered_at: "2026-12-10T08:00:00Z", started_at: "2026-12-10T08:01:00Z", sending_at: null, finished_at: null,
    attempts: 1, error_code: null, error_message: null, download_client: null, download_id: null, download_phase: null, download_gone: false, download_final_status: null, run_id: null, log_lines: 0, ...patch,
  };
}

const progress = (phase: DownloadPhase): DownloadProgress => ({
  client: "nzbget", download_id: "42", phase, client_status: null, total_bytes: 1000, downloaded_bytes: 500, remaining_bytes: 500, percent: 50,
  download_rate_bps: 100, eta_seconds: 5, health_permille: 1000, post_stage: null, post_stage_progress_permille: null,
  post_info: null, final_status: null, messages: [], checked_at: "2026-12-10T08:05:00Z",
});

const logs = (lines: QueueLogLine[], done = false, attempt = 1): QueueLogs => ({ lines, attempt, done });

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getQueueLogs.mockResolvedValue(logs([], true));
});

const bar = () => screen.getByRole("list", { name: "Steps of the entry" });
const step = (name: RegExp) => within(bar()).getByRole("button", { name });

// 2026-12-12: the details show a bar of the steps; the step in progress has its details open,
// a click on another reached step shows its own instead, one at a time.
describe("step bar of the details", () => {
  it("opens the log of the step in progress", async () => {
    render(<QueueDetails item={item(1, "searching")} />);
    expect(await screen.findByRole("log")).toBeInTheDocument();
    expect(step(/^Searching/)).toHaveAttribute("aria-expanded", "true");
  });

  it("opens the NZBGet progress of a finished download", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("completed"));
    render(<QueueDetails item={item(1, "sent_to_client", { download_client: "nzbget", download_id: "42", download_phase: "completed" })} />);
    expect(await screen.findByRole("progressbar")).toBeInTheDocument();
    expect(screen.queryByRole("log")).toBeNull();
  });

  it("shows the log instead when another reached step is clicked", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("completed"));
    const user = userEvent.setup();
    render(<QueueDetails item={item(1, "sent_to_client", { download_client: "nzbget", download_id: "42", download_phase: "completed" })} />);
    await screen.findByRole("progressbar");
    await user.click(step(/^Searching/));
    expect(await screen.findByRole("log")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("closes the details of a step clicked again and says how to open them", async () => {
    const user = userEvent.setup();
    render(<QueueDetails item={item(1, "searching")} />);
    await screen.findByRole("log");
    await user.click(step(/^Searching/));
    expect(screen.queryByRole("log")).toBeNull();
    expect(screen.getByText("Click a step to see its details.")).toBeInTheDocument();
  });

  it("offers no button for a step not reached yet", async () => {
    render(<QueueDetails item={item(1, "searching")} />);
    await screen.findByRole("log");
    expect(within(bar()).queryByRole("button", { name: /^Downloading/ })).toBeNull();
    expect(within(bar()).getByText("Downloading")).toBeInTheDocument();
  });

  it("keeps the screen-reader prefixes of the log inside its scroll box", async () => {
    // Root cause of the page scrolling far below its content: the absolutely positioned
    // prefixes of a long log escaped the scrolled list, which was not their containing block.
    render(<QueueDetails item={item(1, "searching")} />);
    expect(await screen.findByRole("log")).toHaveClass("relative");
  });
});
