/** The Settings tabs, and the deep link `/settings?tab=<value>` that opens one of them. */

export const SETTINGS_TABS = [
  "usenet",
  "client",
  "categories",
  "search-window",
  "queue",
  "byparr",
  "parsing",
  "indexer",
] as const;

export type SettingsTab = (typeof SETTINGS_TABS)[number];

export const DEFAULT_SETTINGS_TAB: SettingsTab = "usenet";

/** The URL of Settings opened on a tab (a static export: the tab is read client-side). */
export function settingsTabHref(tab: SettingsTab): string {
  return `/settings?tab=${tab}`;
}

/** The tab named by a query string (`?tab=byparr`), or null when absent or not a known tab. */
export function tabFromSearch(search: string): SettingsTab | null {
  const value = new URLSearchParams(search).get("tab");
  return SETTINGS_TABS.find((tab) => tab === value) ?? null;
}
