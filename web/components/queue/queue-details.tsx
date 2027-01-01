"use client";

import * as React from "react";

import { DownloadProgressPanel } from "@/components/grab/download-progress";
import { QueueLog } from "@/components/queue/queue-log";
import { useQueueDownload } from "@/components/queue/queue-download";
import { QueueSteps } from "@/components/queue/queue-steps";
import { useT } from "@/lib/i18n/provider";
import type { QueueItem } from "@/lib/api/types";
import { isActive } from "@/lib/queue/status";
import { deriveSteps, type EntryStep, type StepId } from "@/lib/queue/steps";

/** What each step shows when clicked. */
type Panel = "log" | "download";
const STEP_PANELS: Record<StepId, Panel> = {
  queued: "log",
  searching: "log",
  sending: "log",
  downloading: "download",
  done: "download",
};

/** The step an entry is at: the running or stopped one, else the last one reached. */
function stepInProgress(steps: readonly EntryStep[]): StepId | null {
  const stopped = steps.find((step) => step.state !== "done" && step.state !== "upcoming");
  if (stopped) return stopped.id;
  return steps.filter((step) => step.state === "done").at(-1)?.id ?? null;
}

/**
 * Expanded entry: the progress bar of its steps, with the details of the step in progress open;
 * a click on another reached step shows its details instead, one
 * at a time (queued, searching and sending: the nzb-monkey-go log; downloading and done: the
 * progress in the entry's download client). The groups searched stay above the bar. The log polls only while shown.
 */
export function QueueDetails({ item }: { item: QueueItem }) {
  const sent = item.status === "sent_to_client";
  // A download stopped by a cancellation (ADR 0020) still shows where its client left it.
  const received = sent || (item.status === "cancelled" && item.download_id !== null);
  const download = useQueueDownload(received ? item.id : null);
  // The live (or saved) answer first, else the phase the list already carries (ADR 0014 §3).
  const steps = deriveSteps(item, sent ? (download.progress?.phase ?? item.download_phase) : null);
  // Follows the step in progress until the user picks one (or closes it).
  const [picked, setPicked] = React.useState<{ step: StepId | null } | null>(null);
  const selected = picked === null ? stepInProgress(steps) : picked.step;
  const t = useT();
  const panelId = `queue-step-panel-${item.id}`;
  const panel = selected === null ? null : STEP_PANELS[selected];

  return (
    <div className="flex flex-col gap-3">
      <section aria-labelledby={`queue-groups-${item.id}`} className="flex flex-col gap-1">
        <h3 id={`queue-groups-${item.id}`} className="text-sm font-semibold">
          {t("queue.details.groups")}
        </h3>
        <p className="break-all font-mono text-xs" data-groups="">
          {item.groups.length > 0 ? item.groups.join(", ") : t("queue.details.noGroups")}
        </p>
      </section>
      <QueueSteps steps={steps} selected={selected} onSelect={(step) => setPicked({ step })} panelId={panelId} />
      {panel === null ? (
        <p className="text-xs text-muted-foreground">{t("queue.steps.hint")}</p>
      ) : (
        <div id={panelId} className="rounded-xl border bg-muted/40 p-4">
          {panel === "log" ? (
            <QueueLog itemId={item.id} active={isActive(item.status)} />
          ) : received ? (
            <DownloadProgressPanel state={download} client={item.download_client ?? "nzbget"} />
          ) : (
            <p className="text-sm text-muted-foreground">{t("queue.details.notSent")}</p>
          )}
        </div>
      )}
    </div>
  );
}
