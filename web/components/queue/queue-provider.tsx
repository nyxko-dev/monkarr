"use client";

import * as React from "react";

import { getQueue } from "@/lib/api/endpoints";
import type { QueueItem } from "@/lib/api/types";
import { activeCount as countActive } from "@/lib/queue/status";

/** Poll interval while an item is queued, searching or sending. */
export const ACTIVE_POLL_MS = 5000;
/** Light poll otherwise: keeps the top bar badge right when something is queued from outside. */
export const IDLE_POLL_MS = 30_000;

interface QueueContextValue {
  /** Newest first; `null` until the first answer. */
  items: QueueItem[] | null;
  /** Error of the latest poll (the previous items stay shown). */
  error: { error: unknown } | null;
  /** Items queued, searching or sending: the badge of the "Queue" link. */
  activeCount: number;
  refresh(): Promise<void>;
}

// Outside the provider (isolated tests of the shell) there is no queue and no request.
const QueueContext = React.createContext<QueueContextValue>({
  items: null,
  error: null,
  activeCount: 0,
  refresh: async () => undefined,
});

export function useQueue(): QueueContextValue {
  return React.useContext(QueueContext);
}

/**
 * The single poller of the download queue, shared by the "Queue" page and the top bar badge.
 * Every 5 s while an item is active, every 30 s otherwise, paused while the tab is hidden
 * (and refreshed at once when it is shown again).
 */
export function QueueProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = React.useState<QueueItem[] | null>(null);
  const [error, setError] = React.useState<{ error: unknown } | null>(null);
  const mounted = React.useRef(true);

  const refresh = React.useCallback(
    () =>
      getQueue().then(
        (list) => {
          if (!mounted.current) return;
          if (Array.isArray(list?.items)) setItems(list.items);
          setError(null);
        },
        (caught: unknown) => {
          if (mounted.current) setError({ error: caught });
        },
      ),
    [],
  );

  React.useEffect(() => {
    mounted.current = true;
    void refresh();
    return () => {
      mounted.current = false;
    };
  }, [refresh]);

  const active = items === null ? 0 : countActive(items);
  const delay = active > 0 ? ACTIVE_POLL_MS : IDLE_POLL_MS;

  // The loop restarts when the delay changes (an item became active, or none is left).
  React.useEffect(() => {
    let stopped = false;
    let paused = false;
    let timer: number | undefined;

    const schedule = () => {
      timer = window.setTimeout(() => void tick(), delay);
    };
    async function tick() {
      timer = undefined;
      if (stopped) return;
      if (document.hidden) {
        paused = true; // resumed by the visibilitychange listener
        return;
      }
      await refresh();
      if (!stopped) schedule();
    }
    function onVisibility() {
      if (!document.hidden && paused && !stopped) {
        paused = false;
        void tick();
      }
    }

    document.addEventListener("visibilitychange", onVisibility);
    schedule();
    return () => {
      stopped = true;
      if (timer !== undefined) window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [delay, refresh]);

  const value = React.useMemo(
    () => ({ items, error, activeCount: active, refresh }),
    [items, error, active, refresh],
  );
  return <QueueContext.Provider value={value}>{children}</QueueContext.Provider>;
}
