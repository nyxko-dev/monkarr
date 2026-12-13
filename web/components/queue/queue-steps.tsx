"use client";

import * as React from "react";
import { Ban, Check, ChevronRight, CircleX, Loader } from "lucide-react";

import { useT } from "@/lib/i18n/provider";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import type { EntryStep, StepId, StepState } from "@/lib/queue/steps";
import { cn } from "@/lib/utils";

const STEP_KEYS: Record<StepId, PlainMessageKey> = {
  queued: "queue.step.queued",
  searching: "queue.step.searching",
  sending: "queue.step.sending",
  downloading: "queue.step.downloading",
  done: "queue.step.done",
};

const STATE_KEYS: Record<StepState, PlainMessageKey> = {
  done: "queue.step.state.done",
  current: "queue.step.state.current",
  upcoming: "queue.step.state.upcoming",
  error: "queue.step.state.error",
  cancelled: "queue.step.state.cancelled",
};

interface QueueStepsProps {
  steps: readonly EntryStep[];
  /** The step whose details are shown, or null (none). */
  selected?: StepId | null;
  /** Given: each reached step is a button that shows (or hides) its details. */
  onSelect?(step: StepId | null): void;
  /** Id of the details panel the buttons control. */
  panelId?: string;
}

function StepIcon({ state }: { state: StepState }) {
  return (
    <span aria-hidden="true" className="flex size-5 shrink-0 items-center justify-center">
      {state === "done" ? (
        <Check className="size-4 text-success" />
      ) : state === "current" ? (
        <Loader className="size-4 animate-spin" />
      ) : state === "error" ? (
        <CircleX className="size-4" />
      ) : state === "cancelled" ? (
        <Ban className="size-4" />
      ) : (
        <span className="size-2 rounded-full bg-muted-foreground/40" />
      )}
    </span>
  );
}

/**
 * The steps of one entry as a progress bar (Queued › Searching › Sending › Downloading › Done);
 * the state is also written for screen readers. With `onSelect`, a reached step is a button that
 * opens its details below the bar, one at a time; a step not reached yet has none.
 */
export function QueueSteps({ steps, selected = null, onSelect, panelId }: QueueStepsProps) {
  const t = useT();
  return (
    <ol aria-label={t("queue.steps.aria")} className="flex flex-wrap items-center gap-1">
      {steps.map(({ id, state }, index) => {
        const chosen = selected === id;
        const look = cn(
          "flex min-w-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-sm",
          state === "current" && "border-primary bg-primary/10 font-semibold",
          state === "done" && "bg-card",
          state === "upcoming" && "text-muted-foreground",
          state === "error" && "border-destructive bg-destructive/10 font-semibold text-destructive",
          state === "cancelled" && "border-warning bg-warning/10 font-semibold text-warning",
          chosen && "ring-2 ring-primary",
        );
        const content = (
          <>
            <StepIcon state={state} />
            <span className="min-w-0 truncate">{t(STEP_KEYS[id])}</span>
            <span className="sr-only">{`, ${t(STATE_KEYS[state])}`}</span>
          </>
        );
        return (
          <li
            key={id}
            data-step={id}
            data-state={state}
            aria-current={state === "current" ? "step" : undefined}
            className="flex items-center gap-1"
          >
            {index > 0 ? <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" /> : null}
            {onSelect && state !== "upcoming" ? (
              <button
                type="button"
                aria-expanded={chosen}
                aria-controls={chosen ? panelId : undefined}
                onClick={() => onSelect(chosen ? null : id)}
                className={cn(look, "cursor-pointer hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring")}
              >
                {content}
              </button>
            ) : (
              <span className={look}>{content}</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
