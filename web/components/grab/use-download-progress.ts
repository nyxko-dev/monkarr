"use client";

import * as React from "react";

import { TERMINAL_DOWNLOAD_PHASES, type DownloadProgress } from "@/lib/api/types";

export const POLL_INTERVAL_MS = 2000;
export const BACKOFF_INTERVAL_MS = 10_000;
/** Consecutive failed polls before the slow interval applies. */
export const BACKOFF_AFTER_FAILURES = 3;

/** Reads the progress of one download by the key given to the hook (a queue item id). */
export type ProgressLoader = (key: string, signal: AbortSignal) => Promise<DownloadProgress>;

export interface DownloadProgressState {
  /** Last good response (kept while polls fail). */
  progress: DownloadProgress | null;
  /** Error of the latest poll, cleared by the next success. */
  error: { error: unknown } | null;
}

/**
 * Polls the download progress of a sent queue entry (none while `key` is null): every 2 s, every 10 s after 3 consecutive errors,
 * paused while the tab is hidden, stopped on a terminal phase and on unmount. The last good
 * response is kept when a poll fails.
 */
export function useDownloadProgress(
  key: string | null,
  load: ProgressLoader,
): DownloadProgressState {
  // The loader is read at poll time: a new function identity never restarts the polling.
  const loadRef = React.useRef(load);
  React.useEffect(() => {
    loadRef.current = load;
  });
  const [state, setState] = React.useState<DownloadProgressState>({ progress: null, error: null });
  const [forRun, setForRun] = React.useState(key);

  // Another entry (or none) means another download: forget the previous progress.
  if (forRun !== key) {
    setForRun(key);
    setState({ progress: null, error: null });
  }

  React.useEffect(() => {
    if (key === null) return;
    const id = key;
    let stopped = false;
    let paused = false;
    let failures = 0;
    let timer: number | undefined;
    let controller: AbortController | null = null;

    const schedule = (delay: number) => {
      timer = window.setTimeout(() => void tick(), delay);
    };

    async function tick() {
      timer = undefined;
      if (stopped) return;
      if (document.hidden) {
        paused = true; // resumed by the visibilitychange listener
        return;
      }
      controller = new AbortController();
      try {
        const progress = await loadRef.current(id, controller.signal);
        if (stopped) return;
        failures = 0;
        setState({ progress, error: null });
        // A saved snapshot (the client forgot the NZB, ADR 0014) will not change: no more polls.
        if (!progress.saved && !TERMINAL_DOWNLOAD_PHASES.includes(progress.phase)) schedule(POLL_INTERVAL_MS);
      } catch (error) {
        if (stopped) return;
        failures += 1;
        setState((current) => ({ progress: current.progress, error: { error } }));
        schedule(failures >= BACKOFF_AFTER_FAILURES ? BACKOFF_INTERVAL_MS : POLL_INTERVAL_MS);
      }
    }

    function onVisibility() {
      if (!document.hidden && paused && !stopped) {
        paused = false;
        void tick();
      }
    }

    document.addEventListener("visibilitychange", onVisibility);
    void tick();
    return () => {
      stopped = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [key]);

  return state;
}
