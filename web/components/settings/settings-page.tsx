"use client";

import * as React from "react";

import { ByparrTab } from "@/components/settings/byparr-tab";
import { IndexerTab } from "@/components/settings/indexer-tab";
import { CategoriesTab } from "@/components/settings/categories-tab";
import { DownloadClientTab } from "@/components/settings/download-client-tab";
import { ParsingTab } from "@/components/settings/parsing-tab";
import { QueueTab } from "@/components/settings/queue-tab";
import { ProviderTab } from "@/components/settings/provider-tab";
import { SearchWindowTab } from "@/components/settings/search-window-tab";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { getSettings } from "@/lib/api/endpoints";
import { describeApiError } from "@/lib/api/errors";
import type { PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { usenetFormFrom } from "@/lib/settings/form";
import { DEFAULT_SETTINGS_TAB, tabFromSearch, type SettingsTab } from "@/lib/settings/tabs";

/**
 * Below the `sm` breakpoint the tabs become one row of pill badges that scrolls horizontally
 * (no wrapping, hidden scrollbar, snap to each pill); from `sm` up the segmented look is kept.
 */
const MOBILE_TAB_LIST =
  "max-sm:flex-nowrap max-sm:justify-start max-sm:gap-2 max-sm:overflow-x-auto max-sm:rounded-none max-sm:bg-transparent max-sm:px-0.5 max-sm:py-1 max-sm:snap-x max-sm:snap-mandatory [scrollbar-width:none] [&::-webkit-scrollbar]:hidden";
const MOBILE_TAB =
  "max-sm:h-8 max-sm:flex-none max-sm:snap-start max-sm:rounded-full max-sm:border max-sm:border-border max-sm:bg-card max-sm:px-3 max-sm:text-xs max-sm:data-[state=active]:border-primary max-sm:data-[state=active]:bg-primary max-sm:data-[state=active]:text-primary-foreground";

/** Scrolls the newly active pill into view in the horizontal tab row (mobile). */
function revealActiveTab(list: HTMLDivElement | null) {
  requestAnimationFrame(() => {
    const active = list?.querySelector<HTMLElement>('[role="tab"][data-state="active"]');
    active?.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "smooth" });
  });
}

export function SettingsPage() {
  const i18n = useI18n();
  const { t } = i18n;
  const [settings, setSettings] = React.useState<PublicSettings | null>(null);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);
  const [attempt, setAttempt] = React.useState(0);
  const tabListRef = React.useRef<HTMLDivElement>(null);
  // Static export: the deep link `?tab=<value>` is read in the browser; an unknown value keeps
  // the default tab. The tabs only render after the settings load, so there is no hydration gap.
  const [tab, setTab] = React.useState<SettingsTab>(() =>
    typeof window === "undefined"
      ? DEFAULT_SETTINGS_TAB
      : (tabFromSearch(window.location.search) ?? DEFAULT_SETTINGS_TAB),
  );

  // Once the new tab is active (also after a deep link), bring its pill into view.
  React.useEffect(() => {
    revealActiveTab(tabListRef.current);
  }, [tab, settings]);

  React.useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((value) => {
        if (!cancelled) {
          setSettings(value);
          setFailure(null);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) setFailure({ error: caught });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const usenetInitial = React.useMemo(
    () => (settings ? usenetFormFrom(settings.usenet) : null),
    [settings],
  );

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">{t("settings.title")}</h1>
      {failure ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            <span>
              {t("settings.loadError", { error: describeApiError(failure.error, i18n) })}
            </span>
            <Button size="sm" variant="outline" onClick={() => setAttempt((n) => n + 1)}>
              {t("common.tryAgain")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {settings === null && !failure ? (
        <p role="status" className="text-muted-foreground">
          {t("settings.loading")}
        </p>
      ) : null}
      {settings && usenetInitial ? (
        <Tabs
          value={tab}
          onValueChange={(value) => setTab(value as SettingsTab)}
        >
          <TabsList ref={tabListRef} aria-label={t("settings.sectionsAria")} className={MOBILE_TAB_LIST}>
            <TabsTrigger value="usenet" className={MOBILE_TAB}>{t("settings.tab.usenet")}</TabsTrigger>
            <TabsTrigger value="client" className={MOBILE_TAB}>{t("settings.tab.client")}</TabsTrigger>
            <TabsTrigger value="categories" className={MOBILE_TAB}>{t("settings.tab.categories")}</TabsTrigger>
            <TabsTrigger value="search-window" className={MOBILE_TAB}>{t("settings.tab.searchWindow")}</TabsTrigger>
            <TabsTrigger value="queue" className={MOBILE_TAB}>{t("settings.tab.queue")}</TabsTrigger>
            <TabsTrigger value="byparr" className={MOBILE_TAB}>{t("settings.tab.byparr")}</TabsTrigger>
            <TabsTrigger value="parsing" className={MOBILE_TAB}>{t("settings.tab.parsing")}</TabsTrigger>
            <TabsTrigger value="indexer" className={MOBILE_TAB}>{t("settings.tab.indexer")}</TabsTrigger>
          </TabsList>
          <TabsContent value="usenet">
            <ProviderTab
              kind="usenet"
              initial={usenetInitial}
              passwordConfigured={settings.usenet.password.configured}
              onSaved={setSettings}
            />
          </TabsContent>
          <TabsContent value="client">
            <DownloadClientTab settings={settings} onSaved={setSettings} />
          </TabsContent>
          <TabsContent value="categories">
            <CategoriesTab settings={settings.categories} onSaved={setSettings} />
          </TabsContent>
          <TabsContent value="search-window">
            <SearchWindowTab settings={settings.search_window} onSaved={setSettings} />
          </TabsContent>
          <TabsContent value="queue">
            <QueueTab settings={settings.queue} onSaved={setSettings} />
          </TabsContent>
          <TabsContent value="parsing">
            <ParsingTab labels={settings.labels} exclusions={settings.exclusions} onSaved={setSettings} />
          </TabsContent>
          <TabsContent value="indexer">
            <IndexerTab
              settings={settings.indexer}
              onSaved={setSettings}
              onKeyGenerated={() =>
                setSettings((current) =>
                  current ? { ...current, indexer: { ...current.indexer, api_key_configured: true } } : current,
                )
              }
            />
          </TabsContent>
          <TabsContent value="byparr">
            <ByparrTab settings={settings.byparr} onSaved={setSettings} />
          </TabsContent>
        </Tabs>
      ) : null}
    </div>
  );
}
