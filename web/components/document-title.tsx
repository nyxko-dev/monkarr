"use client";

import { usePathname } from "next/navigation";
import * as React from "react";

import { APP_TITLE } from "@/lib/app-title";

/**
 * Keeps the tab title on "Monkarr" after every client-side navigation.
 *
 * The exported HTML already has `<title>Monkarr</title>`, but on a client-side navigation
 * (e.g. login → search) Next.js drops the previous `<title>` and only inserts the new one
 * once the target route's metadata has streamed in, leaving the tab without a title (it
 * shows the URL) for a moment. The title is the same on every page, so it is set right
 * away on each route change; Next.js later writes the same value.
 */
export function DocumentTitle(): null {
  const pathname = usePathname();
  React.useEffect(() => {
    document.title = APP_TITLE;
  }, [pathname]);
  return null;
}
