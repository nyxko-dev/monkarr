import { describe, expect, it } from "vitest";

import type { DownloadPhase, QueueItem } from "@/lib/api/types";
import { deriveSteps } from "@/lib/queue/steps";

type Input = Pick<QueueItem, "status" | "started_at" | "error_code">;
const entry = (patch: Partial<Input>): Input => ({ status: "queued", started_at: null, error_code: null, ...patch });
const states = (item: Input, phase: DownloadPhase | null = null) => deriveSteps(item, phase).map((s) => s.state);

describe("entry steps", () => {
  it("lists the five steps in order", () => {
    expect(deriveSteps(entry({}), null).map((s) => s.id)).toEqual(["queued", "searching", "sending", "downloading", "done"]);
  });

  it.each([
    ["queued", ["current", "upcoming", "upcoming", "upcoming", "upcoming"]],
    ["searching", ["done", "current", "upcoming", "upcoming", "upcoming"]],
    ["sending", ["done", "done", "current", "upcoming", "upcoming"]],
  ] as const)("shows the %s status at its own step", (status, expected) => {
    expect(states(entry({ status }))).toEqual(expected);
  });

  it("shows a sent entry as downloading while NZBGet is not finished", () => {
    expect(states(entry({ status: "sent_to_client" }), "downloading")).toEqual(["done", "done", "done", "current", "upcoming"]);
  });

  it("shows a sent entry as downloading before the first NZBGet answer", () => {
    expect(states(entry({ status: "sent_to_client" }), null)).toEqual(["done", "done", "done", "current", "upcoming"]);
  });

  it.each(["queued", "paused", "post_processing", "unknown"] as const)("keeps downloading for the NZBGet phase %s", (phase) => {
    expect(states(entry({ status: "sent_to_client" }), phase)[3]).toBe("current");
  });

  it.each(["completed", "warning"] as const)("shows every step done for the final NZBGet phase %s", (phase) => {
    expect(states(entry({ status: "sent_to_client" }), phase)).toEqual(["done", "done", "done", "done", "done"]);
  });

  it.each(["failed", "deleted"] as const)("stops at the download step for the NZBGet phase %s", (phase) => {
    expect(states(entry({ status: "sent_to_client" }), phase)).toEqual(["done", "done", "done", "error", "upcoming"]);
  });

  it("stops an error at the search step when the search failed", () => {
    expect(states(entry({ status: "error", started_at: "2026-12-10T08:00:00Z", error_code: "nzb_not_found" }))).toEqual([
      "done", "error", "upcoming", "upcoming", "upcoming",
    ]);
  });

  it.each(["client_failed", "client_not_configured"])("stops the error %s at the sending step", (error_code) => {
    expect(states(entry({ status: "error", started_at: "2026-12-10T08:00:00Z", error_code }))).toEqual([
      "done", "done", "error", "upcoming", "upcoming",
    ]);
  });

  it("stops an error of an entry that never started at the queued step", () => {
    expect(states(entry({ status: "error", error_code: "item_invalid" }))[0]).toBe("error");
  });

  it("stops a cancelled entry where it was", () => {
    expect(states(entry({ status: "cancelled", started_at: "2026-12-10T08:00:00Z" }))).toEqual([
      "done", "cancelled", "upcoming", "upcoming", "upcoming",
    ]);
    expect(states(entry({ status: "cancelled" }))[0]).toBe("cancelled");
  });

  it("ignores the NZBGet phase of an entry that was not sent", () => {
    expect(states(entry({ status: "searching" }), "completed")).toEqual(["done", "current", "upcoming", "upcoming", "upcoming"]);
  });
});

describe("steps of an NZB file entry (ADR 0018)", () => {
  const nzb = (patch: Partial<Input>) => ({ ...entry(patch), source: "nzb" as const });
  const nzbStates = (patch: Partial<Input>, phase: DownloadPhase | null = null) =>
    deriveSteps(nzb(patch), phase).map((s) => `${s.id}:${s.state}`);

  it("has no searching step", () => {
    expect(deriveSteps(nzb({}), null).map((s) => s.id)).toEqual(["queued", "sending", "downloading", "done"]);
  });

  it("shows its short searching status on the sending step", () => {
    expect(nzbStates({ status: "searching" })).toEqual(["queued:done", "sending:current", "downloading:upcoming", "done:upcoming"]);
  });

  it("stops on the sending step when NZBGet refused it", () => {
    expect(nzbStates({ status: "error", error_code: "client_failed" })).toEqual([
      "queued:done", "sending:error", "downloading:upcoming", "done:upcoming",
    ]);
  });

  it("stops on the sending step for any other failure once started", () => {
    expect(nzbStates({ status: "error", error_code: "internal_error", started_at: "2026-12-10T08:01:00Z" })).toEqual([
      "queued:done", "sending:error", "downloading:upcoming", "done:upcoming",
    ]);
  });

  it("is done once NZBGet finished", () => {
    expect(nzbStates({ status: "sent_to_client" }, "completed")).toEqual([
      "queued:done", "sending:done", "downloading:done", "done:done",
    ]);
  });
});

describe("steps of an entry cancelled after its search (ADR 0020)", () => {
  type Sent = Pick<QueueItem, "status" | "started_at" | "error_code" | "sending_at" | "download_id">;
  const cancelled = (patch: Partial<Sent>): Sent => ({
    status: "cancelled", started_at: "2026-12-10T08:00:00Z", error_code: null, sending_at: null, download_id: null, ...patch,
  });
  const at = (item: Sent) => deriveSteps(item, null).map((s) => s.state);

  it("stops at sending when it was cancelled while it was sent", () => {
    expect(at(cancelled({ sending_at: "2026-12-10T08:02:00Z" }))).toEqual(["done", "done", "cancelled", "upcoming", "upcoming"]);
  });

  it("stops at downloading when its download was stopped in NZBGet", () => {
    expect(at(cancelled({ sending_at: "2026-12-10T08:02:00Z", download_id: "42" }))).toEqual(["done", "done", "done", "cancelled", "upcoming"]);
  });
});
