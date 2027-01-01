/**
 * The search page and the shell as they run in the app: inside the provider of the authenticated
 * layout that keeps step 1 across pages. Tests that render the search page also mock
 * `next/navigation` (the page redirects to the Queue page after a launch).
 */
import type { ComponentProps } from "react";

import { AppShell as RealAppShell } from "@/components/app-shell";
import { GrabPage as RealGrabPage } from "@/components/grab/grab-page";
import { GrabStateProvider } from "@/components/grab/grab-state-provider";

export function GrabPage() {
  return (
    <GrabStateProvider>
      <RealGrabPage />
    </GrabStateProvider>
  );
}

export function AppShell(props: ComponentProps<typeof RealAppShell>) {
  return (
    <GrabStateProvider>
      <RealAppShell {...props} />
    </GrabStateProvider>
  );
}
