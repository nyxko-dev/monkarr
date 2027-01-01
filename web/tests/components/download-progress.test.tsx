import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DownloadProgressPanel } from "@/components/grab/download-progress";
import { useDownloadProgress } from "@/components/grab/use-download-progress";
import { ApiError } from "@/lib/api/client";
import type { DownloadProgress } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const endpoints = vi.hoisted(() => ({
  getDownloadProgress: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const MB = 1024 ** 2;
const GB = 1024 ** 3;

function progress(over: Partial<DownloadProgress> = {}): DownloadProgress {
  return {
    client: "nzbget", download_id: "42",
    phase: "downloading",
    client_status: "DOWNLOADING",
    total_bytes: 4 * GB,
    downloaded_bytes: 1.5 * GB,
    remaining_bytes: 2.5 * GB,
    percent: 37.5,
    download_rate_bps: 12.4 * MB,
    eta_seconds: 3723,
    health_permille: 1000,
    post_stage: null,
    post_stage_progress_permille: null,
    post_info: null,
    final_status: null,
    messages: [],
    checked_at: "2026-01-01T10:00:00Z",
    ...over,
  };
}

const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

const loadProgress = (key: string, signal: AbortSignal) => endpoints.getDownloadProgress(key, signal) as Promise<DownloadProgress>;

/** The panel next to its poller, as the queue entry details mount them. */
function PanelWithPoller() {
  return <DownloadProgressPanel state={useDownloadProgress("r1", loadProgress)} client="nzbget" />;
}

function renderPanel() {
  return render(
    <I18nProvider>
      <PanelWithPoller />
    </I18nProvider>,
  );
}

async function show(data: Partial<DownloadProgress>) {
  endpoints.getDownloadProgress.mockResolvedValue(progress(data));
  const view = renderPanel();
  await flush();
  return view;
}

let hidden = false;

beforeEach(() => {
  vi.useFakeTimers();
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  hidden = false;
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
});

afterEach(() => {
  vi.useRealTimers();
  delete (document as unknown as Record<string, unknown>).hidden;
});

describe("download polling", () => {
  it("asks for the progress of the run right away", async () => {
    await show({});
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(1);
    expect(endpoints.getDownloadProgress.mock.calls[0]![0]).toBe("r1");
  });

  it("polls every 2 seconds while downloading, not sooner", async () => {
    await show({});
    await advance(1999);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(2);
    await advance(2000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(3);
  });

  it.each(["completed", "failed", "deleted", "warning"] as const)(
    "stops polling on the terminal phase %s",
    async (phase) => {
      await show({ phase });
      await advance(30_000);
      expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(1);
    },
  );

  it("keeps polling on the phases that can still change", async () => {
    await show({ phase: "post_processing" });
    await advance(2000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(2);
  });

  it("backs off to 10 seconds after 3 consecutive errors", async () => {
    endpoints.getDownloadProgress.mockRejectedValue(new ApiError(502, "client_failed", "x"));
    renderPanel();
    await flush();
    await advance(2000);
    await advance(2000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(3);
    await advance(9999);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(3);
    await advance(1);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(4);
  });

  it("goes back to 2 seconds after a success", async () => {
    endpoints.getDownloadProgress
      .mockRejectedValueOnce(new ApiError(502, "client_failed", "x"))
      .mockRejectedValueOnce(new ApiError(502, "client_failed", "x"))
      .mockRejectedValueOnce(new ApiError(502, "client_failed", "x"))
      .mockResolvedValue(progress());
    renderPanel();
    await flush();
    await advance(2000);
    await advance(2000);
    await advance(10_000); // 4th call succeeds
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(4);
    await advance(2000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(5);
  });

  it("pauses while the page is hidden and resumes at once when it is shown again", async () => {
    await show({});
    hidden = true;
    await advance(10_000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(1);
    hidden = false;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(2);
    await advance(2000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(3);
  });

  it("stops polling when the panel is unmounted", async () => {
    const view = await show({});
    view.unmount();
    await advance(30_000);
    expect(endpoints.getDownloadProgress).toHaveBeenCalledTimes(1);
  });
});

describe("progress display", () => {
  it("shows a determinate bar with aria-valuenow", async () => {
    await show({ percent: 37.5 });
    const bar = screen.getByRole("progressbar", { name: "Download progress" });
    expect(bar).toHaveAttribute("aria-valuenow", "37.5");
    expect(bar).toHaveAttribute("aria-valuemin", "0");
    expect(bar).toHaveAttribute("aria-valuemax", "100");
    expect(screen.getByText("37.5%")).toBeInTheDocument();
  });

  it("shows an indeterminate bar when the percentage is unknown", async () => {
    await show({ percent: null });
    const bar = screen.getByRole("progressbar", { name: "Download progress" });
    expect(bar).not.toHaveAttribute("aria-valuenow");
    expect(bar).not.toHaveAttribute("value");
  });

  it("clamps an out-of-range percentage", async () => {
    await show({ percent: 130 });
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
  });

  it("shows downloaded over total, speed and ETA in English", async () => {
    await show({});
    expect(screen.getByText("1.5 GB of 4 GB")).toBeInTheDocument();
    expect(screen.getByText("12.4 MB/s")).toBeInTheDocument();
    expect(screen.getByText("1h 2m 3s")).toBeInTheDocument();
  });

  it("shows speed, ETA and sizes in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await show({});
    const text = document.body.textContent!.replace(/\s/g, " ");
    expect(text).toContain("1,5 Go sur 4 Go");
    expect(text).toContain("12,4 Mo/s");
    expect(text).toMatch(/1\s?h 2\s?min 3\s?s/);
    expect(screen.getByText("Téléchargement en cours")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Progression du téléchargement" })).toBeInTheDocument();
  });

  it("hides speed and ETA when nothing is being downloaded", async () => {
    await show({ phase: "paused", download_rate_bps: 0, eta_seconds: null });
    expect(screen.queryByText("Speed")).toBeNull();
    expect(screen.queryByText("Time remaining")).toBeNull();
  });

  it("highlights a health below 100%", async () => {
    await show({ health_permille: 987 });
    const value = screen.getByText("98.7%");
    expect(value).toHaveClass("text-warning");
  });

  it("does not highlight a health of 100%", async () => {
    await show({ health_permille: 1000 });
    expect(screen.getByText("100%")).not.toHaveClass("text-warning");
  });

  it("announces the phase politely and only the phase", async () => {
    await show({});
    const live = screen.getByRole("status");
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveTextContent("Downloading");
    expect(live).not.toHaveTextContent("MB/s");
  });

  it.each([
    ["queued", "Queued"],
    ["paused", "Paused"],
    ["post_processing", "Post-processing"],
    ["unknown", "Unknown"],
  ] as const)("labels the phase %s", async (phase, label) => {
    await show({ phase });
    expect(screen.getByRole("status")).toHaveTextContent(label);
  });
});

describe("post-processing", () => {
  it("translates a known stage and shows its own progress", async () => {
    await show({ phase: "post_processing", post_stage: "UNPACKING", post_stage_progress_permille: 450 });
    expect(screen.getByText("Unpacking")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar", { name: "Post-processing progress" });
    expect(bar).toHaveAttribute("aria-valuenow", "45");
    expect(screen.getByText("45%")).toBeInTheDocument();
  });

  it("translates the stage in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await show({ phase: "post_processing", post_stage: "REPAIRING", post_stage_progress_permille: 100 });
    expect(screen.getByText("Réparation")).toBeInTheDocument();
  });

  it("shows an unknown stage as received", async () => {
    await show({ phase: "post_processing", post_stage: "SOME_NEW_STAGE" });
    expect(screen.getByText("SOME_NEW_STAGE")).toBeInTheDocument();
  });

  it("shows the post-processing info text", async () => {
    await show({ phase: "post_processing", post_stage: "UNPACKING", post_info: "Unpacking part01.rar" });
    expect(screen.getByText("Unpacking part01.rar")).toBeInTheDocument();
  });

  it("shows no stage block outside post-processing", async () => {
    await show({});
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
  });
});

describe("final statuses", () => {
  it("shows a success message when completed", async () => {
    await show({ phase: "completed", final_status: "SUCCESS/ALL", percent: 100 });
    expect(screen.getByText(/Download complete/)).toBeInTheDocument();
  });

  it.each([
    ["warning", "WARNING/PASSWORD", "Wrong or missing archive password."],
    ["failed", "FAILURE/UNPACK", "Unpacking failed."],
    ["deleted", "DELETED/MANUAL", "Deleted manually in NZBGet."],
    ["completed", "SUCCESS/ALL", "Everything downloaded, checked and unpacked successfully."],
  ] as const)("explains %s / %s", async (phase, finalStatus, text) => {
    await show({ phase, final_status: finalStatus });
    expect(screen.getByText(new RegExp(text.replace(/[.]/g, "\\.")))).toBeInTheDocument();
    expect(screen.getByText(`(${finalStatus})`)).toBeInTheDocument();
  });

  it("gives any other SUCCESS status the generic success text", async () => {
    await show({ phase: "completed", final_status: "SUCCESS/MARK" });
    expect(screen.getByText(/Completed successfully\./)).toBeInTheDocument();
  });

  it("shows an unknown final status as received", async () => {
    await show({ phase: "failed", final_status: "FAILURE/NEW_THING" });
    expect(screen.getAllByText(/FAILURE\/NEW_THING/).length).toBeGreaterThan(0);
  });

  it("styles a failed download as an error alert", async () => {
    await show({ phase: "failed", final_status: "FAILURE/PAR" });
    expect(screen.getByRole("alert")).toHaveTextContent("The download failed.");
  });

  it("styles a warning as a non-alert status", async () => {
    await show({ phase: "warning", final_status: "WARNING/PASSWORD" });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.querySelector('[data-outcome="warning"]')).not.toBeNull();
  });

  it("explains the final status in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await show({ phase: "warning", final_status: "WARNING/PASSWORD" });
    expect(screen.getByText(/Mot de passe d’archive erroné ou manquant/)).toBeInTheDocument();
  });
});

describe("NZBGet messages", () => {
  const MESSAGES = [
    { kind: "warning" as const, time: "2026-01-01T10:00:05Z", text: "Article missing: <abc@example.invalid>" },
    { kind: "error" as const, time: "2026-01-01T10:00:09Z", text: "Unpack failed: wrong password" },
  ];

  it("lists the messages with their text in the mono font", async () => {
    await show({ messages: MESSAGES });
    const list = screen.getByRole("list");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Unpack failed: wrong password")).toHaveClass("font-mono");
    expect(screen.getByRole("heading", { name: "NZBGet messages" })).toBeInTheDocument();
  });

  it("shows the time of a message in the locale", async () => {
    await show({ messages: MESSAGES });
    expect(screen.getAllByText(/Jan 1, 2026/).length).toBe(2);
  });

  it("styles an error differently from a warning", async () => {
    await show({ messages: MESSAGES });
    const error = document.querySelector('li[data-kind="error"]')!;
    const warning = document.querySelector('li[data-kind="warning"]')!;
    expect(error).toHaveClass("border-destructive");
    expect(warning).toHaveClass("border-warning");
    expect(within(error as HTMLElement).getByText("Error")).toBeInTheDocument();
    expect(within(warning as HTMLElement).getByText("Warning")).toBeInTheDocument();
  });

  it("shows no list when there is no message", async () => {
    await show({ messages: [] });
    expect(screen.queryByRole("heading", { name: "NZBGet messages" })).toBeNull();
  });

  it("titles the list in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await show({ messages: MESSAGES });
    expect(screen.getByRole("heading", { name: "Messages de NZBGet" })).toBeInTheDocument();
    expect(screen.getByText("Erreur")).toBeInTheDocument();
  });
});

describe("polling errors", () => {
  it("shows the diagnostic of a 502 without removing the last data", async () => {
    endpoints.getDownloadProgress
      .mockResolvedValueOnce(progress({ percent: 61 }))
      .mockRejectedValue(new ApiError(502, "client_failed", "x", { diagnostic: "timeout" }));
    renderPanel();
    await flush();
    await advance(2000);
    expect(screen.getByTestId("download-poll-error")).toHaveTextContent(
      "Could not refresh the progress: Timed out: the server is not responding.",
    );
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "61");
    expect(screen.getByText("Downloading")).toBeInTheDocument();
  });

  it("clears the notice at the next success", async () => {
    endpoints.getDownloadProgress
      .mockResolvedValueOnce(progress())
      .mockRejectedValueOnce(new ApiError(502, "client_failed", "x", { diagnostic: "timeout" }))
      .mockResolvedValue(progress());
    renderPanel();
    await flush();
    await advance(2000);
    expect(screen.getByTestId("download-poll-error")).toBeInTheDocument();
    await advance(2000);
    expect(screen.queryByTestId("download-poll-error")).toBeNull();
  });

  it("describes a 404 in the active language", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    endpoints.getDownloadProgress.mockRejectedValue(new ApiError(404, "download_not_found", "x"));
    renderPanel();
    await flush();
    expect(screen.getByTestId("download-poll-error")).toHaveTextContent(
      "Le client de téléchargement ne connaît pas (encore) ce téléchargement.",
    );
  });

  it("shows no data and a neutral text when the first poll fails", async () => {
    endpoints.getDownloadProgress.mockRejectedValue(new ApiError(502, "client_failed", "x", { diagnostic: "auth_failed" }));
    renderPanel();
    await flush();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.getByText("Progress is not available yet.")).toBeInTheDocument();
  });
});
