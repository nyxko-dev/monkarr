"use client";

import * as React from "react";
import { Check } from "lucide-react";

import { useT } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

/** State of a step in the stepper: the one shown, a step behind it, one ahead, or not yet reachable. */
export type StepState = "current" | "done" | "upcoming" | "disabled";

export interface StepperItem {
  /** Prefix of the ids of the step: its panel is `<id>-panel`. */
  id: string;
  title: string;
  /** One line under the title (what the step holds, or what it waits for), if any. */
  summary?: string | null;
  state: StepState;
  /** Null: the step cannot be shown yet. */
  onSelect: (() => void) | null;
}

/**
 * Horizontal stepper of the new download page (ADR 0018): numbered circles joined by a line,
 * each one a button with its title and a one-line summary. The step shown has
 * `aria-current="step"`; a step behind it shows a check; a step not yet reachable is
 * `aria-disabled` (kept focusable so that its summary is read).
 */
export function GrabStepper({ items }: { items: StepperItem[] }) {
  const t = useT();
  return (
    <nav aria-label={t("grab.stepper.aria")}>
      <ol className="flex items-start gap-2">
        {items.map((item, index) => (
          <li key={item.id} className="flex min-w-0 flex-1 items-start gap-2">
            <StepButton item={item} step={index + 1} />
            {index < items.length - 1 ? (
              <span
                aria-hidden="true"
                data-testid="step-connector"
                className={cn(
                  "mt-4 h-0.5 min-w-6 flex-1 rounded-full",
                  item.state === "done" ? "bg-primary" : "bg-border",
                )}
              />
            ) : null}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function StepButton({ item, step }: { item: StepperItem; step: number }) {
  const t = useT();
  const { state } = item;
  const disabled = item.onSelect === null;
  return (
    <button
      type="button"
      id={`${item.id}-step`}
      data-step-state={state}
      aria-current={state === "current" ? "step" : undefined}
      aria-controls={`${item.id}-panel`}
      aria-disabled={disabled ? true : undefined}
      onClick={() => {
        if (state !== "current" && item.onSelect) item.onSelect();
      }}
      className={cn(
        "flex min-w-0 items-start gap-3 rounded-md p-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring",
        disabled && "cursor-not-allowed",
      )}
    >
      <span
        aria-hidden="true"
        data-testid="step-badge"
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full border-2 text-sm font-semibold transition-colors",
          state === "current" && "border-primary bg-primary text-primary-foreground",
          state === "done" && "border-primary bg-primary/15 text-primary",
          state === "upcoming" && "border-primary/60 text-primary",
          state === "disabled" && "border-border text-muted-foreground",
        )}
      >
        {state === "done" ? <Check className="size-4" strokeWidth={3} /> : step}
      </span>
      <span className="flex min-w-0 flex-col">
        <span
          className={cn(
            "text-sm leading-8 font-semibold",
            state === "disabled" ? "text-muted-foreground" : "text-foreground",
          )}
        >
          {item.title}
        </span>
        {item.summary ? (
          <span data-testid="step-summary" className="truncate text-xs text-muted-foreground">
            {item.summary}
          </span>
        ) : null}
        {state === "done" ? <span className="sr-only">{t("grab.stepper.done")}</span> : null}
      </span>
    </button>
  );
}

interface StepPanelProps {
  id: string;
  title: string;
  intro: string;
  shown: boolean;
  /** Visual tone: muted panel (source) or card edged with the primary colour (details). */
  tone: "muted" | "card";
  children: React.ReactNode;
}

/**
 * Content of one step. Only the current step is shown; the other stays mounted but `hidden`,
 * so what it holds is kept and the stepper's `aria-controls` stays valid.
 */
export function StepPanel({ id, title, intro, shown, tone, children }: StepPanelProps) {
  return (
    <section
      id={`${id}-panel`}
      aria-labelledby={`${id}-title`}
      data-part={id}
      hidden={!shown}
      className={cn(
        "flex flex-col gap-4 rounded-xl border p-4 sm:p-5",
        tone === "muted" ? "bg-muted/40" : "border-primary/50 bg-card shadow-sm",
      )}
    >
      <div className="flex flex-col gap-1">
        <h2 id={`${id}-title`} className="text-lg leading-7 font-semibold">
          {title}
        </h2>
        <p className="text-sm text-muted-foreground">{intro}</p>
      </div>
      {children}
    </section>
  );
}
