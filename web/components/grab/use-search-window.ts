"use client";

import * as React from "react";

import { getSettings } from "@/lib/api/endpoints";
import type { SearchWindowSettings } from "@/lib/api/types";
import { DEFAULT_SEARCH_WINDOW } from "@/lib/settings/form";

/**
 * Saved search window margins and UTC default, for the post time field and its hint. Falls back to the defaults
 * while loading and when the settings cannot be read: the hint is informative only, the API
 * applies the saved values at launch time.
 */
export function useSearchWindow(): SearchWindowSettings {
  const [value, setValue] = React.useState<SearchWindowSettings>(DEFAULT_SEARCH_WINDOW);
  React.useEffect(() => {
    let cancelled = false;
    try {
      getSettings()
        .then((settings) => {
          if (!cancelled && settings.search_window) setValue({ ...DEFAULT_SEARCH_WINDOW, ...settings.search_window });
        })
        .catch(() => undefined);
    } catch {
      // Settings unreadable: keep the defaults.
    }
    return () => {
      cancelled = true;
    };
  }, []);
  return value;
}
