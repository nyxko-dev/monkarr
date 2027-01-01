import { AppShell } from "@/components/app-shell";
import { GrabStateProvider } from "@/components/grab/grab-state-provider";
import { RequireAuth } from "@/components/auth-provider";
import { QueueProvider } from "@/components/queue/queue-provider";

/** Authenticated area: client-side guard, navigation shell, step 1 of the search kept across pages, and the queue poll. */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <GrabStateProvider>
        <QueueProvider>
          <AppShell>{children}</AppShell>
        </QueueProvider>
      </GrabStateProvider>
    </RequireAuth>
  );
}
