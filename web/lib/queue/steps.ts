/**
 * Steps of a queue entry as the UI shows them (ADR 0013 §6):
 * queued, searching, sending, downloading in the download client, done; an entry that failed or was
 * cancelled stops at the step where it was (a cancelled entry that its client received stops at
 * downloading, one cancelled while it was sent at sending; ADR 0020).
 */
import type { DownloadPhase, QueueItem } from "@/lib/api/types";

export const STEP_IDS = ["queued", "searching", "sending", "downloading", "done"] as const;
export type StepId = (typeof STEP_IDS)[number];

export type StepState = "done" | "current" | "upcoming" | "error" | "cancelled";

export interface EntryStep {
  id: StepId;
  state: StepState;
}

/** Error codes raised while sending the NZB (the rest of the failures happen while searching). */
const SENDING_ERRORS: readonly string[] = ["client_failed", "client_not_configured"];

/** Final phases of a download that did not end well. */
const FAILED_PHASES: readonly DownloadPhase[] = ["failed", "deleted"];
/** Final phases after which the download is over and fine ("warning" is a done download). */
const FINISHED_PHASES: readonly DownloadPhase[] = ["completed", "warning"];

/** Fields that tell where an entry stopped; the send fields are optional for older callers. */
type StopFields = Pick<QueueItem, "started_at" | "error_code"> & Partial<Pick<QueueItem, "sending_at" | "download_id">>;

/** Index (in `STEP_IDS`) of the step an entry that is not running any more stopped at. */
function stoppedAt(item: StopFields): number {
  if (item.error_code !== null && SENDING_ERRORS.includes(item.error_code)) return STEP_IDS.indexOf("sending");
  if (item.download_id != null) return STEP_IDS.indexOf("downloading");
  if (item.sending_at != null) return STEP_IDS.indexOf("sending");
  if (item.started_at === null) return STEP_IDS.indexOf("queued");
  return STEP_IDS.indexOf("searching");
}

/**
 * The steps of an entry. `phase` is the download phase of a sent entry (null while unknown or
 * not sent): it tells downloading from done, or a failed download. An NZB file entry (ADR 0018)
 * is never searched: it has no "searching" step, and its short `searching` status (or a stop
 * there) shows on "sending".
 */
export function deriveSteps(
  item: Pick<QueueItem, "status"> & StopFields & { source?: QueueItem["source"] },
  phase: DownloadPhase | null,
): EntryStep[] {
  const steps = searchSteps(item, phase);
  if (item.source !== "nzb") return steps;
  const searching = steps.find((step) => step.id === "searching");
  return steps
    .filter((step) => step.id !== "searching")
    .map((step) =>
      step.id === "sending" && step.state === "upcoming" && searching && searching.state !== "done" && searching.state !== "upcoming"
        ? { id: step.id, state: searching.state }
        : step,
    );
}

/** The five steps of an entry that goes through a search. */
function searchSteps(
  item: Pick<QueueItem, "status"> & StopFields,
  phase: DownloadPhase | null,
): EntryStep[] {
  let index: number;
  let stopped: "error" | "cancelled" | null = null;
  switch (item.status) {
    case "queued":
      index = 0;
      break;
    case "searching":
      index = 1;
      break;
    case "sending":
      index = 2;
      break;
    case "sent_to_client":
      if (phase !== null && FINISHED_PHASES.includes(phase)) index = STEP_IDS.length; // everything done
      else {
        index = 3;
        if (phase !== null && FAILED_PHASES.includes(phase)) stopped = "error";
      }
      break;
    case "error":
      index = stoppedAt(item);
      stopped = "error";
      break;
    case "cancelled":
      index = stoppedAt(item);
      stopped = "cancelled";
      break;
  }
  return STEP_IDS.map((id, position) => {
    if (position < index) return { id, state: "done" };
    if (position === index) return { id, state: stopped ?? "current" };
    return { id, state: "upcoming" };
  });
}
