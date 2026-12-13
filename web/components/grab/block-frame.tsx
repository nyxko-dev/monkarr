"use client";

import * as React from "react";
import { CircleAlert, CircleCheck, Eye } from "lucide-react";

import { useT } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

/**
 * Mark of a block of step 2 (ADR 0018): a value to fix (missing or invalid), a value to check
 * (a parse warning concerns it), a value the source filled, or nothing.
 */
export type BlockState = "fix" | "check" | "detected" | null;

const MARK_KEYS = {
  fix: "grab.form.mark.fix",
  check: "grab.form.mark.check",
  detected: "grab.form.mark.detected",
} as const;

/** One block of fields of step 2, edged and marked according to its state. */
export function BlockFrame({
  block,
  state,
  children,
}: {
  block: string;
  state: BlockState;
  children: React.ReactNode;
}) {
  const t = useT();
  return (
    <div
      data-block={block}
      data-state={state ?? "none"}
      className={cn(
        "flex min-w-0 flex-col gap-2",
        state === "fix" && "border-l-2 border-destructive pl-3",
        state === "check" && "border-l-2 border-warning pl-3",
      )}
    >
      {state ? (
        <span
          data-testid="block-mark"
          className={cn(
            "inline-flex w-fit items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
            state === "fix" && "bg-destructive/10 text-destructive",
            state === "check" && "bg-warning/15 text-foreground",
            state === "detected" && "bg-primary/10 text-primary",
          )}
        >
          {state === "fix" ? <CircleAlert aria-hidden="true" className="size-3.5" /> : null}
          {state === "check" ? <Eye aria-hidden="true" className="size-3.5" /> : null}
          {state === "detected" ? <CircleCheck aria-hidden="true" className="size-3.5" /> : null}
          {t(MARK_KEYS[state])}
        </span>
      ) : null}
      {children}
    </div>
  );
}
