"use client";

import * as React from "react";

import { useQueueLogs } from "@/components/queue/use-queue-logs";
import { describeApiError } from "@/lib/api/errors";
import type { LogLevel } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { cn } from "@/lib/utils";

/** Screen-reader prefix of a log line (the colour alone is not an indication); none for info. */
const LEVEL_PREFIX_KEYS = {
  info: null,
  warning: "queue.log.level.warning",
  error: "queue.log.level.error",
} as const satisfies Record<LogLevel, PlainMessageKey | null>;

/** A line announcing the start of an attempt ("attempt 2"): shown as a separator. */
const ATTEMPT_SEPARATOR = /^\W*attempt\s+\d+\W*$/i;

/** Distance (px) from the bottom under which the user is considered to follow the log. */
const FOLLOW_THRESHOLD = 24;

/**
 * Live log of a queue entry (redacted by the server). Lines are text nodes only, never HTML.
 * It follows the end of the log unless the user scrolled up. It is a `role="log"` region with
 * announcements off: a flood of lines must not be read out.
 */
export function QueueLog({ itemId, active }: { itemId: number; active: boolean }) {
  const i18n = useI18n();
  const { t } = i18n;
  const { lines, error } = useQueueLogs(itemId, active);
  const logRef = React.useRef<HTMLOListElement>(null);
  const stickToBottom = React.useRef(true);

  React.useEffect(() => {
    const el = logRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [lines.length]);

  return (
    <section aria-labelledby={`queue-log-title-${itemId}`} className="flex flex-col gap-2">
      <h3 id={`queue-log-title-${itemId}`} className="text-sm font-semibold">
        {t("queue.log.title")}
      </h3>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {t("queue.log.error", { error: describeApiError(error.error, i18n) })}
        </p>
      ) : null}
      <ol
        ref={logRef}
        role="log"
        aria-label={t("queue.log.aria")}
        aria-live="off"
        tabIndex={0}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < FOLLOW_THRESHOLD;
        }}
        className="relative max-h-80 min-h-24 overflow-auto rounded-md bg-background p-3 font-mono text-xs"
      >
        {lines.length === 0 ? (
          <li className="text-muted-foreground">{t("queue.log.empty")}</li>
        ) : (
          lines.map((line) => {
            const prefixKey = LEVEL_PREFIX_KEYS[line.level];
            const separator = ATTEMPT_SEPARATOR.test(line.message);
            return (
              <li
                key={line.seq}
                data-level={line.level}
                data-separator={separator ? "" : undefined}
                className={cn(
                  "break-words whitespace-pre-wrap",
                  line.level === "error" && "text-destructive",
                  line.level === "warning" && "text-warning",
                  separator && "mt-2 border-t pt-2 font-semibold text-muted-foreground",
                )}
              >
                <span className="sr-only">{prefixKey ? `${t(prefixKey)} ` : ""}</span>
                {line.message}
              </li>
            );
          })
        )}
      </ol>
    </section>
  );
}
