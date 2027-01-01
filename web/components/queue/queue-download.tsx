"use client";

import { useDownloadProgress, type DownloadProgressState } from "@/components/grab/use-download-progress";
import { getQueueDownload } from "@/lib/api/endpoints";

const loadQueueDownload = (key: string, signal: AbortSignal) => getQueueDownload(Number(key), signal);

/**
 * Live progress, in its download client, of a sent queue entry (none while `itemId` is null). Polls only while the
 * entry is expanded: the hook is mounted with the details.
 */
export function useQueueDownload(itemId: number | null): DownloadProgressState {
  return useDownloadProgress(itemId === null ? null : String(itemId), loadQueueDownload);
}
