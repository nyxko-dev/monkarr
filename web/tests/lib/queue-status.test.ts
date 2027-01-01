import { describe, expect, it } from "vitest";

import type { DownloadPhase, QueueItem } from "@/lib/api/types";
import { canRedownload, canStopDownload, isFinished, statusBadge } from "@/lib/queue/status";

type Input = Pick<QueueItem, "status" | "download_phase" | "download_gone">;
const entry = (patch: Partial<Input>): Input => ({ status: "sent_to_client", download_phase: null, download_gone: false, ...patch });

describe("status badge of a sent entry", () => {
  it.each([
    ["downloading", "queue.status.download.downloading"],
    ["paused", "queue.status.download.paused"],
    ["post_processing", "queue.status.download.post_processing"],
    ["completed", "queue.status.download.completed"],
    ["warning", "queue.status.download.warning"],
    ["failed", "queue.status.download.failed"],
    ["deleted", "queue.status.download.deleted"],
  ] as const)("shows the download phase %s", (phase, key) => {
    expect(statusBadge(entry({ download_phase: phase })).key).toBe(key);
  });

  it.each([null, "queued", "unknown"] as const)("keeps Sent to NZBGet for the phase %s", (phase) => {
    expect(statusBadge(entry({ download_phase: phase as DownloadPhase | null })).key).toBe("queue.status.sent_to_client");
  });

  it("ignores the download phase of an entry that is not sent", () => {
    expect(statusBadge(entry({ status: "error", download_phase: "completed" })).key).toBe("queue.status.error");
  });
});

describe("finished entries cleared by Clear finished", () => {
  it.each(["error", "cancelled"] as const)("counts %s as finished", (status) => {
    expect(isFinished(entry({ status }))).toBe(true);
  });

  it.each(["queued", "searching", "sending"] as const)("keeps %s", (status) => {
    expect(isFinished(entry({ status }))).toBe(false);
  });

  it.each(["completed", "warning", "failed", "deleted"] as const)("counts a sent entry in the final phase %s", (phase) => {
    expect(isFinished(entry({ download_phase: phase }))).toBe(true);
  });

  it.each([null, "downloading", "paused", "post_processing", "queued"] as const)("keeps a sent entry in the phase %s", (phase) => {
    expect(isFinished(entry({ download_phase: phase as DownloadPhase | null }))).toBe(false);
  });

  it("counts a sent entry that NZBGet no longer knows", () => {
    expect(isFinished(entry({ download_phase: "downloading", download_gone: true }))).toBe(true);
  });
});

describe("forced download of a duplicate deleted by NZBGet", () => {
  type Forceable = Pick<QueueItem, "status" | "download_final_status" | "download_client">;
  const sent = (download_final_status: string | null): Forceable => ({ status: "sent_to_client", download_client: "nzbget", download_final_status });

  it.each(["DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD"])("is offered for the NZBGet status %s", (status) => {
    expect(canRedownload(sent(status))).toBe(true);
  });

  it.each(["DELETED/MANUAL", "SUCCESS/ALL", "FAILURE/PAR"])("is not offered for the NZBGet status %s", (status) => {
    expect(canRedownload(sent(status))).toBe(false);
  });

  it("is not offered before NZBGet reported a final status", () => {
    expect(canRedownload(sent(null))).toBe(false);
  });

  it.each(["queued", "error", "cancelled"] as const)("is not offered for an entry %s", (status) => {
    expect(canRedownload({ status, download_client: "nzbget", download_final_status: "DELETED/COPY" })).toBe(false);
  });
});

describe("stop of a download in NZBGet (ADR 0020)", () => {
  type Stoppable = Pick<QueueItem, "status" | "download_id" | "download_phase" | "download_gone">;
  const sent = (patch: Partial<Stoppable>): Stoppable => ({ status: "sent_to_client", download_id: "42", download_phase: null, download_gone: false, ...patch });

  it.each(["queued", "downloading", "paused", "post_processing", "unknown"] as const)("is offered while NZBGet is at the phase %s", (phase) => {
    expect(canStopDownload(sent({ download_phase: phase }))).toBe(true);
  });

  it("is offered before the first NZBGet answer", () => {
    expect(canStopDownload(sent({}))).toBe(true);
  });

  it.each(["completed", "warning", "failed", "deleted"] as const)("is not offered once the download is over (%s)", (phase) => {
    expect(canStopDownload(sent({ download_phase: phase }))).toBe(false);
  });

  it("is not offered once NZBGet forgot the download", () => {
    expect(canStopDownload(sent({ download_gone: true }))).toBe(false);
  });

  it("is not offered without an NZBGet id", () => {
    expect(canStopDownload(sent({ download_id: null }))).toBe(false);
  });

  it.each(["queued", "searching", "sending", "error", "cancelled"] as const)("is not offered for an entry %s", (status) => {
    expect(canStopDownload(sent({ status }))).toBe(false);
  });
});
