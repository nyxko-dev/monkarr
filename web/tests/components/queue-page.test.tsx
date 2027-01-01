import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueuePage } from "@/components/queue/queue-page";
import { ACTIVE_POLL_MS, IDLE_POLL_MS, QueueProvider } from "@/components/queue/queue-provider";
import { ApiError } from "@/lib/api/client";
import type { DownloadProgress, QueueItem, QueueStatus } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), retryQueueItem: vi.fn(), redownloadQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

function item(id: number, status: QueueStatus, patch: Partial<QueueItem> = {}): QueueItem {
  return {
    id, source: "rss", priority: false, feed_id: 1, feed_name: "Fictional forum", release_name: `Release.${id}.${status}`, filename: `file-${id}`,
    groups: ["alt.binaries.example"], pub_date: "2026-12-09T20:00:00Z", post_date: null, category_label: null, log_lines: 0, category_target: "sonarr", client_category: null,
    status, triggered_at: "2026-12-10T08:00:00Z", started_at: null, sending_at: null, finished_at: null, attempts: 1,
    error_code: null, error_message: null, download_client: null, download_id: null, download_phase: null, download_gone: false, download_final_status: null, run_id: null, ...patch,
  };
}

const PROGRESS: DownloadProgress = {
  client: "nzbget", download_id: "42", phase: "downloading", client_status: "DOWNLOADING", total_bytes: 1000, downloaded_bytes: 500,
  remaining_bytes: 500, percent: 50, download_rate_bps: 100, eta_seconds: 5, health_permille: 1000, post_stage: null,
  post_stage_progress_permille: null, post_info: null, final_status: null, messages: [], checked_at: "2026-12-10T08:05:00Z",
};

function renderPage() {
  return render(
    <QueueProvider>
      <QueuePage />
    </QueueProvider>,
  );
}

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getQueue.mockResolvedValue({ items: [] });
});
afterEach(() => vi.useRealTimers());

describe("queue rendering", () => {
  it.each([
    ["queued", "Queued"],
    ["searching", "Searching"],
    ["sending", "Sending"],
    ["sent_to_client", "Sent"],
    ["error", "Error"],
    ["cancelled", "Cancelled"],
  ] as const)("shows the %s status as a badge", async (status, label) => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, status)] });
    renderPage();
    const row = (await screen.findByText(`Release.1.${status}`)).closest("tr")!;
    const badge = within(row).getByText(label, { selector: "[data-status]" });
    expect(badge).toHaveAttribute("data-status", status);
  });

  it("shows feed, release, file name, attempts and times", async () => {
    endpoints.getQueue.mockResolvedValue({
      items: [item(1, "sent_to_client", { attempts: 3, started_at: "2026-12-10T08:01:00Z", sending_at: "2026-12-10T08:03:00Z", finished_at: "2026-12-10T08:04:00Z", download_client: "nzbget", download_id: "42" })],
    });
    renderPage();
    const row = (await screen.findByText("Release.1.sent_to_client")).closest("tr")!;
    expect(within(row).getByText("Fictional forum")).toBeInTheDocument();
    expect(within(row).getByText("file-1")).toBeInTheDocument();
    expect(within(row).getByText("3")).toBeInTheDocument();
    expect(row.querySelectorAll("time")).toHaveLength(3);
  });

  it("keeps the order of the server (newest first)", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(3, "queued"), item(2, "error"), item(1, "sent_to_client")] });
    renderPage();
    await screen.findByText("Release.3.queued");
    const names = screen.getAllByRole("row").slice(1).map((r) => r.textContent ?? "");
    expect(names[0]).toContain("Release.3");
    expect(names[2]).toContain("Release.1");
  });

  it("explains an error with its translated code", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error", { error_code: "nzb_not_found", error_message: "raw" })] });
    renderPage();
    expect(await screen.findByText("No NZB was found on Usenet for this item.")).toBeInTheDocument();
    expect(screen.getByText("(nzb_not_found)")).toBeInTheDocument();
  });

  it.each([
    ["item_incomplete", "The feed item has no file name to search or no group."],
    ["no_post_date", "The feed item has no publication date: the search needs one."],
    ["item_invalid", "The feed item holds an invalid value (subject, groups or password)."],
    ["post_date_in_future", "The publication date of the feed item is in the future."],
  ])("translates the server error code %s", async (code, text) => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error", { error_code: code, error_message: "raw" })] });
    renderPage();
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("falls back to the server message for an unknown error code", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error", { error_code: "odd", error_message: "Odd thing happened" })] });
    renderPage();
    expect(await screen.findByText(/Odd thing happened/)).toBeInTheDocument();
  });

  it("says when the queue is empty", async () => {
    renderPage();
    expect(await screen.findByText("The queue is empty.")).toBeInTheDocument();
  });

  it("shows a load error and keeps retrying on demand", async () => {
    endpoints.getQueue.mockRejectedValue(new ApiError(0, "network_error", "x"));
    renderPage();
    expect(await screen.findByText(/Unable to load the queue: Unable to reach the server/)).toBeInTheDocument();
  });
});

describe("queue actions", () => {
  it.each([
    ["queued", { retry: false, cancel: true, remove: false }],
    ["searching", { retry: false, cancel: true, remove: false }],
    ["sending", { retry: false, cancel: true, remove: false }],
    ["sent_to_client", { retry: false, cancel: false, remove: true }],
    ["error", { retry: true, cancel: false, remove: true }],
    ["cancelled", { retry: true, cancel: false, remove: true }],
  ] as const)("offers the right actions for %s", async (status, expected) => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, status)] });
    renderPage();
    await screen.findByText(`Release.1.${status}`);
    const has = (name: RegExp) => screen.queryByRole("button", { name }) !== null;
    expect({ retry: has(/^Retry /), cancel: has(/^Cancel /), remove: has(/^Remove /) }).toEqual(expected);
  });

  it("retries an item then reloads the queue", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error")] });
    endpoints.retryQueueItem.mockResolvedValue(item(1, "queued"));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Retry Release.1.error" }));
    await waitFor(() => expect(endpoints.retryQueueItem).toHaveBeenCalledWith(1));
    // Provider load + page mount + the reload after the action.
    await waitFor(() => expect(endpoints.getQueue.mock.calls.length).toBeGreaterThanOrEqual(3));
  });

  it("asks for a confirmation before cancelling and cancels only after it", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "searching")] });
    endpoints.cancelQueueItem.mockResolvedValue(item(1, "cancelled"));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Cancel Release.1.searching" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Cancel this item?")).toBeInTheDocument();
    expect(endpoints.cancelQueueItem).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Cancel the item" }));
    await waitFor(() => expect(endpoints.cancelQueueItem).toHaveBeenCalledWith(1));
  });

  it("does not cancel when the confirmation is declined", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "queued")] });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Cancel Release.1.queued" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep it" }));
    expect(endpoints.cancelQueueItem).not.toHaveBeenCalled();
  });

  it("asks for a confirmation before removing and removes only after it", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "sent_to_client")] });
    endpoints.removeQueueItem.mockResolvedValue(undefined);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Remove Release.1.sent_to_client from the list" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Remove this item?")).toBeInTheDocument();
    expect(within(dialog).getByText(/Release\.1\.sent_to_client/)).toBeInTheDocument();
    expect(endpoints.removeQueueItem).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Remove the item" }));
    await waitFor(() => expect(endpoints.removeQueueItem).toHaveBeenCalledWith(1));
  });

  it("does not remove when the confirmation is declined", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error")] });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Remove Release.1.error from the list" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep it" }));
    expect(endpoints.removeQueueItem).not.toHaveBeenCalled();
  });

  it.each(["DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD"])(
    "offers to force the download of a sent item deleted by NZBGet as %s",
    async (status) => {
      endpoints.getQueue.mockResolvedValue({
        items: [item(1, "sent_to_client", { download_client: "nzbget", download_id: "41", download_phase: "deleted", download_final_status: status })],
      });
      renderPage();
      expect(await screen.findByRole("button", { name: "Force the download of Release.1.sent_to_client" })).toBeInTheDocument();
    },
  );

  it("does not offer to force a download deleted for another reason", async () => {
    endpoints.getQueue.mockResolvedValue({
      items: [item(1, "sent_to_client", { download_phase: "deleted", download_final_status: "DELETED/MANUAL" })],
    });
    renderPage();
    await screen.findByText("Release.1.sent_to_client");
    expect(screen.queryByRole("button", { name: /^Force the download of / })).toBeNull();
  });

  it("forces the download then reloads the queue", async () => {
    endpoints.getQueue.mockResolvedValue({
      items: [item(1, "sent_to_client", { download_client: "nzbget", download_id: "41", download_phase: "deleted", download_final_status: "DELETED/COPY" })],
    });
    endpoints.redownloadQueueItem.mockResolvedValue(item(1, "queued", { attempts: 2 }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Force the download of Release.1.sent_to_client" }));
    await waitFor(() => expect(endpoints.redownloadQueueItem).toHaveBeenCalledWith(1));
    // Provider load + page mount + the reload after the action.
    await waitFor(() => expect(endpoints.getQueue.mock.calls.length).toBeGreaterThanOrEqual(3));
  });

  it("shows the translated reason when an action is refused", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error")] });
    endpoints.retryQueueItem.mockRejectedValue(new ApiError(409, "queue_item_not_retryable", "x"));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Retry Release.1.error" }));
    expect(await screen.findByText("This item cannot be retried in its current state.")).toBeInTheDocument();
  });
});

describe("download progress of a sent item", () => {
  it("expands the live NZBGet progress and polls the queue download route", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(5, "sent_to_client", { download_client: "nzbget", download_id: "42" })] });
    endpoints.getQueueDownload.mockResolvedValue(PROGRESS);
    endpoints.getQueueLogs.mockResolvedValue({ lines: [], attempt: 1, done: true });
    const user = userEvent.setup();
    renderPage();
    const toggle = await screen.findByRole("button", { name: "Show the details of Release.5.sent_to_client" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(endpoints.getQueueDownload).not.toHaveBeenCalled();
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByText("Download progress")).toBeInTheDocument();
    expect(await screen.findByRole("progressbar", { name: /./ })).toBeInTheDocument();
    expect(endpoints.getQueueDownload.mock.calls[0]![0]).toBe(5);
    await user.click(toggle);
    expect(screen.queryByText("Download progress")).toBeNull();
  });

  it("offers no NZBGet progress for an item that was not sent", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "error")] });
    endpoints.getQueueLogs.mockResolvedValue({ lines: [], attempt: 1, done: true });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1.error" }));
    expect(screen.queryByText("Download progress")).toBeNull();
    expect(endpoints.getQueueDownload).not.toHaveBeenCalled();
  });
});

describe("auto refresh", () => {
  async function advance(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }
  const calls = () => endpoints.getQueue.mock.calls.length;

  async function startFake(items: QueueItem[]) {
    vi.useFakeTimers();
    endpoints.getQueue.mockResolvedValue({ items });
    renderPage();
    await advance(0);
  }

  it.each(["queued", "searching", "sending"] as const)("refreshes every 5 s while an item is %s", async (status) => {
    await startFake([item(1, status)]);
    const before = calls();
    await advance(ACTIVE_POLL_MS);
    expect(calls()).toBe(before + 1);
    await advance(ACTIVE_POLL_MS);
    expect(calls()).toBe(before + 2);
  });

  it("only polls lightly when nothing is active", async () => {
    await startFake([item(1, "sent_to_client"), item(2, "error")]);
    const before = calls();
    await advance(ACTIVE_POLL_MS * 2);
    expect(calls()).toBe(before);
    await advance(IDLE_POLL_MS);
    expect(calls()).toBeGreaterThan(before);
  });

  it("speeds up once an item becomes active and slows down once none is", async () => {
    await startFake([item(1, "sent_to_client")]);
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "queued")] });
    await advance(IDLE_POLL_MS);
    const fast = calls();
    await advance(ACTIVE_POLL_MS);
    expect(calls()).toBe(fast + 1);
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "sent_to_client")] });
    await advance(ACTIVE_POLL_MS);
    const slow = calls();
    await advance(ACTIVE_POLL_MS * 2);
    expect(calls()).toBe(slow);
  });

  it("pauses while the document is hidden and refreshes at once when shown again", async () => {
    await startFake([item(1, "queued")]);
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    await advance(ACTIVE_POLL_MS);
    const paused = calls();
    await advance(ACTIVE_POLL_MS * 3);
    expect(calls()).toBe(paused);
    hidden.mockReturnValue(false);
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(calls()).toBe(paused + 1);
    await advance(ACTIVE_POLL_MS);
    expect(calls()).toBe(paused + 2);
  });

  it("stops polling when the page is left", async () => {
    vi.useFakeTimers();
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "queued")] });
    const view = renderPage();
    await advance(0);
    view.unmount();
    const before = calls();
    await advance(ACTIVE_POLL_MS * 3);
    expect(calls()).toBe(before);
  });
});

describe("stop of a download (ADR 0020)", () => {
  const downloading = (patch: Partial<QueueItem> = {}) => item(1, "sent_to_client", { download_client: "nzbget", download_id: "42", download_phase: "downloading", ...patch });

  it("offers Stop for a download NZBGet has not finished", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [downloading()] });
    renderPage();
    expect(await screen.findByRole("button", { name: "Stop the download of Release.1.sent_to_client" })).toHaveTextContent("Stop");
  });

  it.each([
    ["completed", { download_phase: "completed" }],
    ["gone", { download_gone: true }],
  ] as const)("does not offer Stop for a download that is over (%s)", async (_, patch) => {
    endpoints.getQueue.mockResolvedValue({ items: [downloading(patch)] });
    renderPage();
    await screen.findByText("Release.1.sent_to_client");
    expect(screen.queryByRole("button", { name: /^Stop the download of / })).toBeNull();
  });

  it("asks for a confirmation before stopping and stops only after it", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [downloading()] });
    endpoints.cancelQueueItem.mockResolvedValue(item(1, "cancelled", { download_client: "nzbget", download_id: "42" }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Stop the download of Release.1.sent_to_client" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Stop this download?")).toBeInTheDocument();
    expect(within(dialog).getByText(/deletes it from its queue/)).toBeInTheDocument();
    expect(endpoints.cancelQueueItem).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Stop the download" }));
    await waitFor(() => expect(endpoints.cancelQueueItem).toHaveBeenCalledWith(1));
  });

  it("does not stop when the confirmation is declined", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [downloading()] });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Stop the download of Release.1.sent_to_client" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep downloading" }));
    expect(endpoints.cancelQueueItem).not.toHaveBeenCalled();
  });

  it("says what happens to the NZB when an entry is cancelled while it is sent", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "sending")] });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Cancel Release.1.sending" }));
    expect(within(screen.getByRole("dialog")).getByText(/if the client already received it, Monkarr deletes it there/)).toBeInTheDocument();
  });

  it("shows why the download client could not stop the download", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [downloading()] });
    endpoints.cancelQueueItem.mockRejectedValue(new ApiError(502, "download_stop_failed", "x"));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Stop the download of Release.1.sent_to_client" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Stop the download" }));
    expect(await screen.findByText("The download client could not be reached to stop the download: nothing was changed.")).toBeInTheDocument();
  });
});
