/** Wording of the download progress (NZBGet or SABnzbd): phases, post-processing stages, final
 * statuses. */
import type { DownloadPhase } from "@/lib/api/types";
import type { PlainMessageKey, Translator } from "@/lib/i18n/translate";

export const PHASE_KEYS: Record<DownloadPhase, PlainMessageKey> = {
  queued: "download.phase.queued",
  downloading: "download.phase.downloading",
  paused: "download.phase.paused",
  post_processing: "download.phase.post_processing",
  completed: "download.phase.completed",
  warning: "download.phase.warning",
  failed: "download.phase.failed",
  deleted: "download.phase.deleted",
  unknown: "download.phase.unknown",
};

export type PhaseTone = "neutral" | "active" | "success" | "warning" | "error";

export const PHASE_TONES: Record<DownloadPhase, PhaseTone> = {
  queued: "neutral",
  downloading: "active",
  paused: "warning",
  post_processing: "active",
  completed: "success",
  warning: "warning",
  failed: "error",
  deleted: "error",
  unknown: "neutral",
};

/** Known post-processing stage (NZBGet "UNPACKING", SABnzbd "Extracting"...) in the active language; an unknown stage is shown as received. */
export function stageLabel(stage: string, i18n: Translator): string {
  return i18n.lookup(`download.stage.${stage}`) ?? stage;
}

/**
 * Explanation of a final status (NZBGet "WARNING/PASSWORD", SABnzbd "Failed"). Any "SUCCESS/…" gets the generic
 * success text; an unknown status is shown as received.
 */
export function finalStatusText(status: string, i18n: Translator): string {
  const known = i18n.lookup(`download.final.${status}`);
  if (known !== undefined) return known;
  if (status.startsWith("SUCCESS/")) return i18n.t("download.final.successGeneric");
  return status;
}
