import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueuePage } from "@/components/queue/queue-page";
import { QueueProvider } from "@/components/queue/queue-provider";
import { ApiError } from "@/lib/api/client";
import type { DownloadPhase, DownloadProgress, QueueItem, QueueStatus } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const endpoints = vi.hoisted(() => ({
  getQueue: vi.fn(), getQueueDownload: vi.fn(), getQueueLogs: vi.fn(), clearQueue: vi.fn(),
  retryQueueItem: vi.fn(), cancelQueueItem: vi.fn(), removeQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams() }));

function item(id: number, status: QueueStatus, patch: Partial<QueueItem> = {}): QueueItem {
  return {
    id, source: "manual", priority: false, feed_id: null, feed_name: null, release_name: `Release.${id}`, filename: `subject-${id}`,
    groups: ["alt.binaries.example", "alt.binaries.other"], pub_date: null, post_date: "05.12.2025", category_label: null,
    category_target: "sonarr", client_category: null, status, triggered_at: "2026-12-10T08:00:00Z", started_at: "2026-12-10T08:01:00Z",
    sending_at: "2026-12-10T08:03:00Z", finished_at: "2026-12-10T08:04:00Z", attempts: 1, error_code: null, error_message: null, download_client: "nzbget", download_id: "42", download_phase: null,
    download_gone: false, download_final_status: null, run_id: null, log_lines: 0, ...patch,
  };
}

const progress = (phase: DownloadPhase, patch: Partial<DownloadProgress> = {}): DownloadProgress => ({
  client: "nzbget", download_id: "42", phase, client_status: null, total_bytes: 1000, downloaded_bytes: 1000, remaining_bytes: 0, percent: 100,
  download_rate_bps: null, eta_seconds: null, health_permille: 1000, post_stage: null, post_stage_progress_permille: null,
  post_info: null, final_status: null, messages: [], checked_at: "2026-12-10T08:05:00Z", ...patch,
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
  endpoints.getQueueDownload.mockRejectedValue(new ApiError(404, "download_not_found", "x"));
});

describe("status badge from the download phase", () => {
  it.each([
    ["downloading", "Downloading"],
    ["paused", "Paused"],
    ["post_processing", "Post-processing"],
    ["completed", "Downloaded"],
    ["warning", "Downloaded with warnings"],
    ["failed", "Download failed"],
    ["deleted", "Deleted in the client"],
  ] as const)("shows %s as %s", async (phase, label) => {
    renderPage([item(1, "sent_to_client", { download_phase: phase })]);
    const badge = within(await rowOf("Release.1")).getByText(label, { selector: "[data-status]" });
    expect(badge).toHaveAttribute("data-phase", phase);
  });

  it("keeps Sent while no phase is known", async () => {
    renderPage([item(1, "sent_to_client")]);
    expect(within(await rowOf("Release.1")).getByText("Sent", { selector: "[data-status]" })).toBeInTheDocument();
  });

  it("mentions that NZBGet no longer has a gone entry, next to its last phase", async () => {
    renderPage([item(1, "sent_to_client", { download_phase: "completed", download_gone: true })]);
    const row = await rowOf("Release.1");
    expect(within(row).getByText("Downloaded")).toBeInTheDocument();
    expect(within(row).getByText("No longer in NZBGet")).toBeInTheDocument();
  });

  it("does not mention NZBGet for an entry that is still known", async () => {
    renderPage([item(1, "sent_to_client", { download_phase: "downloading" })]);
    await rowOf("Release.1");
    expect(screen.queryByText("No longer in NZBGet")).toBeNull();
  });
});

describe("stepper from the list", () => {
  const steps = (el: HTMLElement) =>
    Array.from(el.querySelectorAll("[data-step]")).map((s) => `${s.getAttribute("data-step")}:${s.getAttribute("data-state")}`);

  async function open(i: QueueItem) {
    const user = userEvent.setup();
    renderPage([i]);
    await user.click(await screen.findByRole("button", { name: `Show the details of ${i.release_name}` }));
    return screen.getByRole("list", { name: "Steps of the entry" });
  }

  it.each(["completed", "warning"] as const)("is done for the phase %s without any NZBGet answer", async (phase) => {
    expect(steps(await open(item(1, "sent_to_client", { download_phase: phase })))).toEqual([
      "queued:done", "searching:done", "sending:done", "downloading:done", "done:done",
    ]);
  });

  it.each(["failed", "deleted"] as const)("stops at the download step for the phase %s", async (phase) => {
    expect(steps(await open(item(1, "sent_to_client", { download_phase: phase })))[3]).toBe("downloading:error");
  });
});

describe("details of a sent entry", () => {
  it("shows the last known state notice when the answer is a saved snapshot", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("completed", { saved: true }));
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "completed", download_gone: true })]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    expect(await screen.findByText("Last known state: NZBGet no longer has this download.")).toBeInTheDocument();
  });

  it("shows no such notice for a live answer", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("completed", { saved: false }));
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "completed" })]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    await screen.findByRole("progressbar");
    expect(screen.queryByText(/Last known state/)).toBeNull();
  });

  it("shows the groups in the details, not in the table", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    const row = await rowOf("Release.1");
    expect(screen.queryByRole("columnheader", { name: "Groups" })).toBeNull();
    expect(within(row).queryByText(/alt\.binaries\.example/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show the details of Release.1" }));
    expect(screen.getByRole("heading", { name: "Groups" })).toBeInTheDocument();
    expect(screen.getByText("alt.binaries.example, alt.binaries.other")).toBeInTheDocument();
  });

  it("styles the details row with its own background and a left accent border", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    const details = document.getElementById("queue-details-1")!;
    expect(details).toHaveClass("bg-background");
    expect(details.querySelector("td")).toHaveClass("border-l-4", "border-l-primary");
  });

  it("lightens the open row and edges it with the same accent as its details", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    const row = document.getElementById("queue-item-1")!;
    expect(row).toHaveClass("bg-accent");
    expect(row.querySelector("td")).toHaveClass("border-l-4", "border-l-primary");
  });
});

describe("times cell", () => {
  it("shows the sending time, after the search, as the second time", async () => {
    renderPage([item(1, "sent_to_client")]);
    const row = await rowOf("Release.1");
    const times = Array.from(row.querySelectorAll("dl time")).map((el) => el.getAttribute("datetime"));
    expect(times).toEqual(["2026-12-10T08:00:00Z", "2026-12-10T08:03:00Z", "2026-12-10T08:04:00Z"]);
  });

  it("shows no second time while the search runs", async () => {
    renderPage([item(1, "searching", { sending_at: null, finished_at: null })]);
    const row = await rowOf("Release.1");
    const labels = Array.from(row.querySelectorAll("dl dt")).map((el) => el.textContent);
    expect(labels).toEqual(["Queued"]);
  });

  it("puts each time label on its own line above its date", async () => {
    renderPage([item(1, "sent_to_client")]);
    const row = await rowOf("Release.1");
    const entries = Array.from(row.querySelectorAll("dl > div"));
    expect(entries).toHaveLength(3);
    for (const [index, label] of ["Queued", "Sending", "Finished"].entries()) {
      const entry = entries[index]!;
      expect(entry.querySelector("dt")).toHaveTextContent(label);
      expect(entry.querySelector("dt")).not.toHaveClass("inline");
      expect(entry.querySelector("dd")).toHaveClass("whitespace-nowrap");
      expect(entry.querySelector("dd time")).toBeInTheDocument();
    }
  });
});

describe("row click", () => {
  it("opens the details on a click on the row and closes them on another", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    const row = await rowOf("Release.1");
    await user.click(within(row).getByText("subject-1"));
    expect(document.getElementById("queue-details-1")).not.toBeNull();
    await user.click(within(row).getByText("subject-1"));
    expect(document.getElementById("queue-details-1")).toBeNull();
  });

  it("keeps the details button in sync with a click on the row", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    const row = await rowOf("Release.1");
    await user.click(within(row).getByText("subject-1"));
    expect(screen.getByRole("button", { name: "Show the details of Release.1" })).toHaveAttribute("aria-expanded", "true");
  });

  it("does not toggle the details when an action button of the row is clicked", async () => {
    endpoints.retryQueueItem.mockResolvedValue(item(1, "queued"));
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await user.click(await screen.findByRole("button", { name: "Retry Release.1" }));
    expect(document.getElementById("queue-details-1")).toBeNull();
  });

  it("toggles once, not twice, when the Details button is clicked", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    expect(document.getElementById("queue-details-1")).not.toBeNull();
  });

  it("does not toggle the details when the details row itself is clicked", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await user.click(await screen.findByRole("button", { name: "Show the details of Release.1" }));
    await user.click(screen.getByRole("heading", { name: "Groups" }));
    expect(document.getElementById("queue-details-1")).not.toBeNull();
  });
});

describe("Clear finished", () => {
  const button = () => screen.getByRole("button", { name: "Clear finished" });

  it("is placed before Refresh", async () => {
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    const names = screen.getAllByRole("button").map((b) => b.textContent);
    expect(names.indexOf("Clear finished")).toBeLessThan(names.indexOf("Refresh"));
  });

  it("is disabled while nothing is finished", async () => {
    renderPage([item(1, "queued"), item(2, "sent_to_client", { download_phase: "downloading" })]);
    await screen.findByText("Release.1");
    expect(button()).toBeDisabled();
  });

  it("is enabled when an entry is finished", async () => {
    renderPage([item(1, "queued"), item(2, "sent_to_client", { download_phase: "completed" })]);
    await screen.findByText("Release.1");
    expect(button()).toBeEnabled();
  });

  it("asks for a confirmation and sends nothing before it", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    await user.click(button());
    expect(within(screen.getByRole("dialog")).getByText("Clear the finished entries?")).toBeInTheDocument();
    expect(endpoints.clearQueue).not.toHaveBeenCalled();
  });

  it("does nothing when the confirmation is declined", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    await user.click(button());
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep them" }));
    expect(endpoints.clearQueue).not.toHaveBeenCalled();
  });

  it("clears, reloads the list and reports the number of removed entries", async () => {
    endpoints.clearQueue.mockResolvedValue({ removed: 3 });
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    const before = endpoints.getQueue.mock.calls.length;
    endpoints.getQueue.mockResolvedValue({ items: [] });
    await user.click(button());
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear the list" }));
    expect(await screen.findByText("3 entries removed")).toBeInTheDocument();
    expect(endpoints.clearQueue).toHaveBeenCalledTimes(1);
    expect(endpoints.getQueue.mock.calls.length).toBeGreaterThan(before);
    expect(screen.queryByText("Release.1")).toBeNull();
  });

  it("uses the singular for one removed entry", async () => {
    endpoints.clearQueue.mockResolvedValue({ removed: 1 });
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    await user.click(button());
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear the list" }));
    expect(await screen.findByText("1 entry removed")).toBeInTheDocument();
  });

  it("shows the reason when the request fails", async () => {
    endpoints.clearQueue.mockRejectedValue(new ApiError(0, "network_error", "x"));
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    await user.click(button());
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear the list" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText(/entries removed/)).toBeNull();
  });
});

describe("French rendering of the download tracking", () => {
  beforeEach(() => window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr"));

  it("translates the phase badge, the gone mention and the groups heading", async () => {
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "warning", download_gone: true })]);
    const row = await rowOf("Release.1");
    expect(within(row).getByText("Téléchargé avec avertissements")).toBeInTheDocument();
    expect(within(row).getByText("Plus dans NZBGet")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Afficher le détail de Release.1" }));
    expect(screen.getByRole("heading", { name: "Groupes" })).toBeInTheDocument();
  });

  it("translates the saved snapshot notice", async () => {
    endpoints.getQueueDownload.mockResolvedValue(progress("completed", { saved: true }));
    const user = userEvent.setup();
    renderPage([item(1, "sent_to_client", { download_phase: "completed", download_gone: true })]);
    await user.click(await screen.findByRole("button", { name: "Afficher le détail de Release.1" }));
    expect(await screen.findByText("Dernier état connu : NZBGet n'a plus ce téléchargement.")).toBeInTheDocument();
  });

  it("translates the clear flow", async () => {
    endpoints.clearQueue.mockResolvedValue({ removed: 2 });
    const user = userEvent.setup();
    renderPage([item(1, "error")]);
    await screen.findByText("Release.1");
    await user.click(screen.getByRole("button", { name: "Vider les terminés" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Vider les entrées terminées ?")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Vider la liste" }));
    expect(await screen.findByText("2 entrées retirées")).toBeInTheDocument();
  });
});

describe("polling of a saved snapshot", () => {
  afterEach(() => vi.useRealTimers());

  it("stops polling once the answer is a saved snapshot", async () => {
    vi.useFakeTimers();
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "sent_to_client", { download_phase: "downloading", download_gone: true })] });
    endpoints.getQueueDownload.mockResolvedValue(progress("downloading", { saved: true }));
    render(<I18nProvider><QueueProvider><QueuePage /></QueueProvider></I18nProvider>);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    const toggle = screen.getByRole("button", { name: "Show the details of Release.1" });
    await act(async () => { toggle.click(); await vi.advanceTimersByTimeAsync(0); });
    expect(endpoints.getQueueDownload).toHaveBeenCalledTimes(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(endpoints.getQueueDownload).toHaveBeenCalledTimes(1);
  });
});
