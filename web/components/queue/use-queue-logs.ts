"use client";

import * as React from "react";

import { getQueueLogs } from "@/lib/api/endpoints";
import type { QueueLogLine } from "@/lib/api/types";

/** Delay between two reads of the log while the entry is active. */
export const LOG_POLL_MS = 2000;
/** Slow delay after several failed reads in a row. */
export const LOG_BACKOFF_MS = 10_000;
export const LOG_BACKOFF_AFTER_FAILURES = 3;
/** Lines kept in memory (the server keeps at most 2000 per attempt). */
export const MAX_CLIENT_LOG_LINES = 5000;

export interface QueueLogState {
  lines: QueueLogLine[];
  /** Error of the latest read, cleared by the next success. */
  error: { error: unknown } | null;
}

/**
 * Reads the log of one queue entry (the component is mounted once per entry): once at mount (the
 * history), then every 2 s from the last `seq` until the server says the entry is done; paused
 * while the document is hidden, stopped on unmount. When `active` changes (an entry retried, or
 * finished) the log is read again at once. Lines are deduplicated by `seq`.
 */
export function useQueueLogs(itemId: number, active: boolean): QueueLogState {
  const [state, setState] = React.useState<QueueLogState>({ lines: [], error: null });
  // `seq` starts at 1 on the server and `after` must be >= 0: 0 reads the whole log.
  const lastSeq = React.useRef(0);
  React.useEffect(() => {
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
        const answer = await getQueueLogs(itemId, lastSeq.current, controller.signal);
        if (stopped) return;
        failures = 0;
        const fresh = answer.lines.filter((line) => line.seq > lastSeq.current);
        if (fresh.length > 0) {
          lastSeq.current = fresh[fresh.length - 1]!.seq;
          setState((current) => ({
            lines: [...current.lines, ...fresh].slice(-MAX_CLIENT_LOG_LINES),
            error: null,
          }));
        } else {
          setState((current) => (current.error === null ? current : { ...current, error: null }));
        }
        if (!answer.done) schedule(LOG_POLL_MS);
      } catch (error) {
        if (stopped) return;
        failures += 1;
        setState((current) => ({ lines: current.lines, error: { error } }));
        schedule(failures >= LOG_BACKOFF_AFTER_FAILURES ? LOG_BACKOFF_MS : LOG_POLL_MS);
      }
    }

    function onVisibility() {
      if (!document.hidden && paused && !stopped) {
        paused = false;
        void tick();
      }
    }

    document.addEventListener("visibilitychange", onVisibility);
    // Every run of the effect reads once at once: at mount (the history of a finished entry), when
    // the entry becomes active (retry) and when it stops being active (its last lines).
    void tick();
    return () => {
      stopped = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [itemId, active]);

  return state;
}
