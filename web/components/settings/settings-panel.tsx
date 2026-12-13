import * as React from "react";

import { cn } from "@/lib/utils";

/**
 * Frame of a group of settings, the same as "Post details" on the new download page: the
 * fields to fill sit inside it, the informative texts and alerts of the tab stay outside.
 */
export const SETTINGS_PANEL =
  "flex flex-col gap-5 rounded-xl border border-primary/50 bg-card p-4 shadow-sm sm:p-5";

/** Frame of an informative or test area (help, test box), the same as "Source" on that page. */
export const SETTINGS_ASIDE =
  "flex flex-col gap-3 rounded-xl border bg-muted/40 p-4 sm:p-5";

export function SettingsPanel({
  className,
  ...props
}: React.ComponentProps<"div">) {
  return (
    <div
      data-settings-panel=""
      className={cn(SETTINGS_PANEL, className)}
      {...props}
    />
  );
}
