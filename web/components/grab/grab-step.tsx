"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";

import { cn } from "@/lib/utils";

interface GrabStepProps {
  /** Prefix of the element ids (`<id>-title`, `<id>-panel`). */
  id: string;
  step: number;
  title: string;
  /** Intro shown under the title while the step is open. */
  intro: string;
  /** One line shown under the title while the step is closed (what it holds), if any. */
  summary?: string | null;
  open: boolean;
  /** Null: the step cannot be opened yet (nothing to show in it). */
  onOpen: (() => void) | null;
  /** Filled badge and primary edge for the part that ends in the action (the details). */
  emphasis?: boolean;
  /** Visual tone of the part: muted panel (source) or card (details). */
  tone: "muted" | "card";
  children: React.ReactNode;
}

/**
 * One part of the new download page in an accordion (disclosure pattern): a heading holding a
 * button (`aria-expanded`, `aria-controls`) with the round step number, the title and, while
 * closed, a one-line summary. A closed panel stays mounted but `hidden`, so its state is kept.
 * Opening a step is the caller's business (one step open at a time); an open step has no
 * "close" of its own.
 */
export function GrabStep({
  id,
  step,
  title,
  intro,
  summary,
  open,
  onOpen,
  emphasis = false,
  tone,
  children,
}: GrabStepProps) {
  const panelId = `${id}-panel`;
  const titleId = `${id}-title`;
  const buttonId = `${id}-toggle`;
  return (
    <section
      aria-labelledby={titleId}
      data-part={id}
      data-open={open ? "true" : "false"}
      className={cn(
        "flex flex-col gap-4 rounded-xl border p-4 sm:p-5",
        tone === "muted" ? "bg-muted/40" : "bg-card shadow-sm",
        emphasis && "border-primary/50",
      )}
    >
      <h2 className="text-lg leading-7 font-semibold">
        <button
          type="button"
          id={buttonId}
          aria-expanded={open}
          aria-controls={panelId}
          aria-disabled={onOpen === null ? true : undefined}
          onClick={() => {
            if (!open && onOpen) onOpen();
          }}
          className={cn(
            "flex w-full items-start gap-3 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring",
            onOpen === null && !open && "cursor-not-allowed opacity-70",
          )}
        >
          <span
            aria-hidden="true"
            data-testid="step-badge"
            className={cn(
              "flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
              emphasis ? "bg-primary text-primary-foreground" : "border border-primary text-primary",
            )}
          >
            {step}
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-1">
            <span id={titleId}>{title}</span>
            {!open && summary ? (
              <span data-testid="step-summary" className="truncate text-sm font-normal text-muted-foreground">
                {summary}
              </span>
            ) : null}
          </span>
          {!open && onOpen !== null ? (
            <ChevronDown aria-hidden="true" className="mt-1 size-5 shrink-0 text-muted-foreground" />
          ) : null}
        </button>
      </h2>
      <div id={panelId} hidden={!open} className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">{intro}</p>
        {children}
      </div>
    </section>
  );
}
