import { Suspense } from "react";

import { QueuePage } from "@/components/queue/queue-page";

/** The page reads `?item=<id>` on the client: Suspense is required by the static export. */
export default function Page() {
  return (
    <Suspense>
      <QueuePage />
    </Suspense>
  );
}
