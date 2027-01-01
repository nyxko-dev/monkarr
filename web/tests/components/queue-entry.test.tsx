import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueueDetails } from "@/components/queue/queue-details";
import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import { LOG_BACKOFF_MS, LOG_POLL_MS } from "@/components/queue/use-queue-logs";
import { ApiError } from "@/lib/api/client";
import type { DownloadPhase, DownloadProgress, QueueItem, QueueLogLine, QueueLogs, QueueStatus } from "@/lib/api/types";

const LOADING_PROGRESS = "Checking NZBGet…";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(),
  retryQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const params = vi.hoisted(() => ({ current: new URLSearchParams() }));
vi.mock("next/navigation", () => ({ useSearchParams: () => params.current }));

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

const line = (seq: number, message: string, level: QueueLogLine["level"] = "info"): QueueLogLine => ({
  seq, at: "2026-12-10T08:02:00Z", level, message,
});
const logs = (lines: QueueLogLine[], done = false, attempt = 1): QueueLogs => ({ lines, attempt, done });

function renderPage(items: QueueItem[]) {
  endpoints.getQueue.mockResolvedValue({ items });
  return render(
    <QueueProvider>
      <QueuePage />
    </QueueProvider>,
  );
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

const stepStates = (container: HTMLElement) =>
  Array.from(container.querySelectorAll("[data-step]")).map((el) => `${el.getAttribute("data-step")}:${el.getAttribute("data-state")}`);

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getQueueLogs.mockResolvedValue(logs([], true));
  params.current = new URLSearchParams();
});
afterEach(() => {
  vi.useRealTimers();
  // Layout stubs of the tests above, set on the prototype.
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>;
  for (const name of ["scrollIntoView", "scrollHeight", "clientHeight"]) delete proto[name];
});

describe("source and priority badges", () => {
  it("shows a manual entry as Manual", async () => {
    renderPage([item(1, "queued")]);
    const row = (await screen.findByText("Release.1")).closest("tr")!;
    expect(within(row).getByText("Manual")).toHaveAttribute("data-source", "manual");
  });

  it("shows an RSS entry with the name of its feed", async () => {
    renderPage([item(1, "queued", { source: "rss", feed_id: 3, feed_name: "Fictional forum" })]);
    const row = (await screen.findByText("Release.1")).closest("tr")!;
    expect(within(row).getByText("Fictional forum")).toHaveAttribute("data-source", "rss");
    expect(within(row).queryByText("Manual")).toBeNull();
  });

  it("shows an RSS badge before the feed name of an RSS entry", async () => {
    renderPage([item(1, "queued", { source: "rss", feed_id: 3, feed_name: "Fictional forum" })]);
    const row = (await screen.findByText("Release.1")).closest("tr")!;
    const rss = within(row).getByText("RSS");
    expect(rss).toHaveAttribute("data-rss");
    expect(rss.compareDocumentPosition(within(row).getByText("Fictional forum")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows no RSS badge on a manual or NZB file entry", async () => {
    renderPage([item(1, "queued"), item(2, "queued", { source: "nzb", post_date: null })]);
    await screen.findByText("Release.1");
    expect(document.querySelector("[data-rss]")).toBeNull();
  });

  it("shows an NZB file entry as NZB file", async () => {
    renderPage([item(1, "queued", { source: "nzb", post_date: null })]);
    const row = (await screen.findByText("Release.1")).closest("tr")!;
    expect(within(row).getByText("NZB file")).toHaveAttribute("data-source", "nzb");
  });

  it("shows the priority badge only on a priority entry", async () => {
    renderPage([item(1, "queued", { priority: true }), item(2, "queued")]);
    const first = (await screen.findByText("Release.1")).closest("tr")!;
    const second = screen.getByText("Release.2").closest("tr")!;
    expect(within(first).getByText("Priority")).toBeInTheDocument();
    expect(within(second).queryByText("Priority")).toBeNull();
  });
});

describe("expanding an entry", () => {
  it("keeps every entry collapsed without ?item", async () => {
    renderPage([item(1, "queued"), item(2, "queued")]);
    await screen.findByText("Release.1");
    expect(screen.queryByRole("log")).toBeNull();
  });

  it("expands the entry named by ?item and only that one", async () => {
    params.current = new URLSearchParams("item=2");
    renderPage([item(1, "queued"), item(2, "queued")]);
    await screen.findByText("Release.2");
    expect(screen.getAllByRole("log")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Show the details of Release.2" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Show the details of Release.1" })).toHaveAttribute("aria-expanded", "false");
  });

  it("scrolls to the entry named by ?item", async () => {
    const scroll = vi.fn();
    HTMLElement.prototype.scrollIntoView = scroll;
    params.current = new URLSearchParams("item=2");
    renderPage([item(1, "queued"), item(2, "queued")]);
    await screen.findByText("Release.2");
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll.mock.contexts[0]).toBe(document.getElementById("queue-item-2"));
  });

  it("ignores an invalid ?item", async () => {
    params.current = new URLSearchParams("item=abc");
    renderPage([item(1, "queued")]);
    await screen.findByText("Release.1");
    expect(screen.queryByRole("log")).toBeNull();
  });

  it("toggles the details with the button", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "queued")]);
    const toggle = await screen.findByRole("button", { name: "Show the details of Release.1" });
    await user.click(toggle);
    expect(screen.getByRole("log")).toBeInTheDocument();
    await user.click(toggle);
    expect(screen.queryByRole("log")).toBeNull();
  });
});

describe("stepper", () => {
  async function steps(status: QueueStatus, patch: Partial<QueueItem> = {}, phase?: DownloadPhase) {
    params.current = new URLSearchParams("item=1");
    if (phase) endpoints.getQueueDownload.mockResolvedValue(progress(phase));
    const view = renderPage([item(1, status, patch)]);
    await screen.findByRole("list", { name: "Steps of the entry" });
    // The panel title shows while NZBGet is still being read: wait for the answer itself,
    // since the steps of a sent entry follow the phase it carries.
    if (phase) {
      await screen.findByText("Download progress");
      await waitFor(() => expect(screen.queryByText(LOADING_PROGRESS)).toBeNull());
    }
    return stepStates(view.container);
  }

  it("follows a searching entry", async () => {
    expect(await steps("searching")).toEqual(["queued:done", "searching:current", "sending:upcoming", "downloading:upcoming", "done:upcoming"]);
  });

  it("follows a sent entry still downloading in NZBGet", async () => {
    expect(await steps("sent_to_client", { download_client: "nzbget", download_id: "42" }, "downloading")).toEqual([
      "queued:done", "searching:done", "sending:done", "downloading:current", "done:upcoming",
    ]);
  });

  it("is done once NZBGet completed the download", async () => {
    expect(await steps("sent_to_client", { download_client: "nzbget", download_id: "42" }, "completed")).toEqual([
      "queued:done", "searching:done", "sending:done", "downloading:done", "done:done",
    ]);
  });

  it("stops at the download step when NZBGet failed", async () => {
    expect((await steps("sent_to_client", { download_client: "nzbget", download_id: "42" }, "failed"))[3]).toBe("downloading:error");
  });

  it("stops an error at the step where it happened", async () => {
    expect(await steps("error", { error_code: "nzb_not_found" })).toEqual([
      "queued:done", "searching:error", "sending:upcoming", "downloading:upcoming", "done:upcoming",
    ]);
  });

  it("stops a cancelled entry at its step", async () => {
    expect((await steps("cancelled"))[1]).toBe("searching:cancelled");
  });

  it("writes the state of each step for screen readers", async () => {
    await steps("searching");
    const current = document.querySelector("[data-step=searching]")!;
    expect(current).toHaveTextContent("Searching, in progress");
    expect(current).toHaveAttribute("aria-current", "step");
    expect(document.querySelector("[data-step=queued]")).toHaveTextContent("Queued, completed");
  });

  it("does not ask NZBGet for an entry that was not sent", async () => {
    await steps("searching");
    expect(endpoints.getQueueDownload).not.toHaveBeenCalled();
  });
});

describe("log", () => {
  it("reads the whole log first, then from the last line", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs
      .mockResolvedValueOnce(logs([line(1, "first"), line(2, "second")]))
      .mockResolvedValue(logs([line(3, "third")]));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    expect(endpoints.getQueueLogs.mock.calls[0]!.slice(0, 2)).toEqual([1, 0]);
    await advance(LOG_POLL_MS);
    expect(endpoints.getQueueLogs.mock.calls[1]!.slice(0, 2)).toEqual([1, 2]);
    expect(within(screen.getByRole("log")).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["first", "second", "third"]);
  });

  it("does not repeat a line the server sends again", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "once")]));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    await advance(LOG_POLL_MS * 2);
    expect(screen.getAllByText("once")).toHaveLength(1);
  });

  it("polls every 2 s while the entry is active", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([]));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    const before = endpoints.getQueueLogs.mock.calls.length;
    await advance(LOG_POLL_MS * 3);
    expect(endpoints.getQueueLogs.mock.calls.length).toBe(before + 3);
  });

  it("stops polling once the server says the entry is done", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "end")], true));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "error")]);
    await advance(0);
    await advance(LOG_POLL_MS * 5);
    expect(endpoints.getQueueLogs).toHaveBeenCalledTimes(1);
    expect(screen.getByText("end")).toBeInTheDocument();
  });

  it("does not read the log of a collapsed entry", async () => {
    vi.useFakeTimers();
    renderPage([item(1, "searching")]);
    await advance(0);
    await advance(LOG_POLL_MS * 3);
    expect(endpoints.getQueueLogs).not.toHaveBeenCalled();
  });

  it("stops polling when the entry is collapsed", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([]));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    fireEvent.click(screen.getByRole("button", { name: "Show the details of Release.1" }));
    const before = endpoints.getQueueLogs.mock.calls.length;
    await advance(LOG_POLL_MS * 3);
    expect(endpoints.getQueueLogs.mock.calls.length).toBe(before);
  });

  it("pauses while the document is hidden and reads again when it is shown", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([]));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    await advance(LOG_POLL_MS);
    const paused = endpoints.getQueueLogs.mock.calls.length;
    await advance(LOG_POLL_MS * 4);
    expect(endpoints.getQueueLogs.mock.calls.length).toBe(paused);
    hidden.mockReturnValue(false);
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(endpoints.getQueueLogs.mock.calls.length).toBe(paused + 1);
  });

  it("slows down after repeated failures and reports them", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockRejectedValue(new ApiError(0, "network_error", "x"));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await advance(0);
    await advance(LOG_POLL_MS * 2);
    expect(endpoints.getQueueLogs).toHaveBeenCalledTimes(3);
    expect(screen.getByText(/Unable to read the log/)).toBeInTheDocument();
    await advance(LOG_POLL_MS);
    expect(endpoints.getQueueLogs).toHaveBeenCalledTimes(3);
    await advance(LOG_BACKOFF_MS);
    expect(endpoints.getQueueLogs).toHaveBeenCalledTimes(4);
  });

  it("reads the log once more when the entry stops being active", async () => {
    vi.useFakeTimers();
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "a")]));
    const view = render(<QueueDetails item={item(1, "searching")} />);
    await advance(0);
    const before = endpoints.getQueueLogs.mock.calls.length;
    endpoints.getQueueLogs.mockResolvedValue(logs([line(2, "last")], true));
    view.rerender(<QueueDetails item={item(1, "error", { error_code: "nzb_not_found" })} />);
    await advance(0);
    expect(endpoints.getQueueLogs.mock.calls.length).toBe(before + 1);
    expect(screen.getByText("last")).toBeInTheDocument();
  });

  it("is a log region that does not announce every line", async () => {
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "error")]);
    const region = await screen.findByRole("log", { name: "nzb-monkey-go log" });
    expect(region).toHaveAttribute("aria-live", "off");
  });

  it("says when there is no line yet", async () => {
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "queued")]);
    expect(await screen.findByText("No log line yet.")).toBeInTheDocument();
  });

  it("styles warning and error lines and names their level for screen readers", async () => {
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "fine"), line(2, "careful", "warning"), line(3, "broken", "error")], true));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "error")]);
    await screen.findByText("broken");
    const byLevel = (level: string) => document.querySelector(`[data-level=${level}]`)!;
    expect(byLevel("error")).toHaveClass("text-destructive");
    expect(byLevel("warning")).toHaveClass("text-warning");
    expect(byLevel("info")).not.toHaveClass("text-destructive", "text-warning");
    expect(byLevel("error")).toHaveTextContent("[error] broken");
    expect(byLevel("warning")).toHaveTextContent("[warning] careful");
    expect(byLevel("info")).toHaveTextContent(/^fine$/);
  });

  it("shows an attempt line as a separator", async () => {
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "old"), line(2, "--- attempt 2 ---"), line(3, "new")], true, 2));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "error", { attempts: 2 })]);
    await screen.findByText("new");
    expect(screen.getByText("--- attempt 2 ---").closest("li")).toHaveAttribute("data-separator");
    expect(screen.getByText("old").closest("li")).not.toHaveAttribute("data-separator");
  });

  it("renders a line as text, never as HTML", async () => {
    endpoints.getQueueLogs.mockResolvedValue(logs([line(1, "<img src=x onerror=alert(1)>")], true));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "error")]);
    const region = await screen.findByRole("log");
    await within(region).findByText("<img src=x onerror=alert(1)>");
    expect(region.querySelector("img")).toBeNull();
  });

  describe("auto-scroll", () => {
    function sizes(el: HTMLElement) {
      Object.defineProperty(el, "scrollHeight", { configurable: true, get: () => 1000 });
      Object.defineProperty(el, "clientHeight", { configurable: true, get: () => 100 });
    }

    it("follows the end of the log while the user stays at the bottom", async () => {
      vi.useFakeTimers();
      endpoints.getQueueLogs.mockResolvedValueOnce(logs([line(1, "a")])).mockResolvedValue(logs([line(2, "b")]));
      sizes(HTMLElement.prototype as HTMLElement);
      params.current = new URLSearchParams("item=1");
      renderPage([item(1, "searching")]);
      await advance(0);
      const region = screen.getByRole("log");
      expect(region.scrollTop).toBe(1000);
      region.scrollTop = 900; // still at the bottom
      fireEvent.scroll(region);
      await advance(LOG_POLL_MS);
      expect(region.scrollTop).toBe(1000);
    });

    it("stays where the user scrolled up", async () => {
      vi.useFakeTimers();
      endpoints.getQueueLogs.mockResolvedValueOnce(logs([line(1, "a")])).mockResolvedValue(logs([line(2, "b")]));
      sizes(HTMLElement.prototype as HTMLElement);
      params.current = new URLSearchParams("item=1");
      renderPage([item(1, "searching")]);
      await advance(0);
      const region = screen.getByRole("log");
      region.scrollTop = 100;
      fireEvent.scroll(region);
      await advance(LOG_POLL_MS);
      expect(screen.getByText("b")).toBeInTheDocument();
      expect(region.scrollTop).toBe(100);
    });
  });
});

describe("existing progress panel", () => {
  it("shows the NZBGet progress once the entry is sent", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("downloading"));
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "sent_to_client", { download_client: "nzbget", download_id: "42" })]);
    expect(await screen.findByText("Download progress")).toBeInTheDocument();
  });

  it("shows no NZBGet progress while the entry is still being searched", async () => {
    params.current = new URLSearchParams("item=1");
    renderPage([item(1, "searching")]);
    await screen.findByRole("log");
    expect(screen.queryByText("Download progress")).toBeNull();
  });
});

describe("details of a stopped download (ADR 0020)", () => {
  it("still shows the NZBGet progress where the download stopped", async () => {
    params.current = new URLSearchParams("item=1");
    endpoints.getQueueLogs.mockResolvedValue(logs([], true));
    endpoints.getQueueDownload.mockResolvedValue(progress("deleted"));
    renderPage([item(1, "cancelled", { sending_at: "2026-12-10T08:02:00Z", download_client: "nzbget", download_id: "42" })]);
    await waitFor(() => expect(endpoints.getQueueDownload).toHaveBeenCalledWith(1, expect.anything()));
    expect(document.querySelector("[data-step=downloading]")).toHaveAttribute("data-state", "cancelled");
  });

  it("does not ask NZBGet for an entry cancelled before NZBGet received it", async () => {
    params.current = new URLSearchParams("item=1");
    endpoints.getQueueLogs.mockResolvedValue(logs([], true));
    renderPage([item(1, "cancelled", { sending_at: "2026-12-10T08:02:00Z" })]);
    await screen.findByRole("log");
    expect(endpoints.getQueueDownload).not.toHaveBeenCalled();
  });
});
