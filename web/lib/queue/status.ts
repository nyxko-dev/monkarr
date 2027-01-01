/** Queue item states (ADR 0012): labels, tones and which actions each state allows. */
import type { DownloadPhase, QueueItem, QueueStatus } from "@/lib/api/types";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { canForceDuplicates } from "@/lib/settings/download-client";

export const STATUS_KEYS: Record<QueueStatus, PlainMessageKey> = {
  queued: "queue.status.queued",
  searching: "queue.status.searching",
  sending: "queue.status.sending",
  sent_to_client: "queue.status.sent_to_client",
  error: "queue.status.error",
  cancelled: "queue.status.cancelled",
};

export const STATUS_VARIANTS: Record<QueueStatus, "secondary" | "outline" | "success" | "warning" | "destructive"> = {
  queued: "secondary",
  searching: "outline",
  sending: "outline",
  sent_to_client: "success",
  error: "destructive",
  cancelled: "warning",
};

const ACTIVE: readonly QueueStatus[] = ["queued", "searching", "sending"];

/** Waiting or in progress: the queue changes by itself while there is one. */
export function isActive(status: QueueStatus): boolean {
  return ACTIVE.includes(status);
}

export function activeCount(items: readonly QueueItem[]): number {
  return items.filter((item) => isActive(item.status)).length;
}

export const canRetry = (status: QueueStatus): boolean => status === "error" || status === "cancelled";
export const canCancel = isActive;

/**
 * A sent entry whose download is not over: "Stop" deletes it in its client and cancels the
 * entry (ADR 0020). Unknown phase (before the client's first answer) counts as not over.
 */
export function canStopDownload(
  item: Pick<QueueItem, "status" | "download_id" | "download_phase" | "download_gone">,
): boolean {
  return (
    item.status === "sent_to_client" &&
    item.download_id !== null &&
    !item.download_gone &&
    (item.download_phase === null || !SETTLED_PHASES.includes(item.download_phase))
  );
}
export const canRemove = (status: QueueStatus): boolean =>
  status === "sent_to_client" || status === "error" || status === "cancelled";

/** NZBGet history statuses of an NZB its duplicate check deleted (ADR 0019). */
export const DUPLICATE_DELETIONS: readonly string[] = ["DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD"];

/**
 * A sent entry whose NZB NZBGet deleted as a duplicate: its download can be forced (ADR 0019).
 * Never for SABnzbd, whose duplicate detection cannot be bypassed (ADR 0022).
 */
export function canRedownload(
  item: Pick<QueueItem, "status" | "download_final_status" | "download_client">,
): boolean {
  return (
    item.status === "sent_to_client" &&
    canForceDuplicates(item.download_client) &&
    item.download_final_status !== null &&
    DUPLICATE_DELETIONS.includes(item.download_final_status)
  );
}

/** Final phases: the download is over (ADR 0014). */
const SETTLED_PHASES: readonly DownloadPhase[] = ["completed", "warning", "failed", "deleted"];

/** Badge text key of a download phase, for a sent entry (ADR 0014 §3); other phases keep "Sent". */
const DOWNLOAD_STATUS_KEYS: Partial<Record<DownloadPhase, PlainMessageKey>> = {
  downloading: "queue.status.download.downloading",
  paused: "queue.status.download.paused",
  post_processing: "queue.status.download.post_processing",
  completed: "queue.status.download.completed",
  warning: "queue.status.download.warning",
  failed: "queue.status.download.failed",
  deleted: "queue.status.download.deleted",
};

const DOWNLOAD_STATUS_VARIANTS: Partial<Record<DownloadPhase, "secondary" | "outline" | "success" | "warning" | "destructive">> = {
  downloading: "outline",
  paused: "warning",
  post_processing: "outline",
  completed: "success",
  warning: "warning",
  failed: "destructive",
  deleted: "destructive",
};

/**
 * Badge of an entry: its status, except a sent entry whose download phase is known, which shows
 * that phase (ADR 0014 §3).
 */
export function statusBadge(item: Pick<QueueItem, "status" | "download_phase">): {
  key: PlainMessageKey;
  variant: (typeof STATUS_VARIANTS)[QueueStatus];
} {
  const phase = item.status === "sent_to_client" ? item.download_phase : null;
  const key = phase === null ? undefined : DOWNLOAD_STATUS_KEYS[phase];
  if (phase === null || key === undefined) return { key: STATUS_KEYS[item.status], variant: STATUS_VARIANTS[item.status] };
  return { key, variant: DOWNLOAD_STATUS_VARIANTS[phase] ?? "secondary" };
}

/** Finished entry that "Clear finished" hides: error, cancelled, or sent with a settled download. */
export function isFinished(item: Pick<QueueItem, "status" | "download_phase" | "download_gone">): boolean {
  if (item.status === "error" || item.status === "cancelled") return true;
  if (item.status !== "sent_to_client") return false;
  return item.download_gone || (item.download_phase !== null && SETTLED_PHASES.includes(item.download_phase));
}
