"use client";

import * as React from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";

import { FeedForm } from "@/components/feeds/feed-form";
import { ProblemAlert } from "@/components/problem-alert";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { deleteFeed, getFeeds, getSettings, updateFeed } from "@/lib/api/endpoints";
import { describeApiError } from "@/lib/api/errors";
import type { Feed } from "@/lib/api/types";
import { formatLocalDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { describeFeedFailure } from "@/lib/rss/errors";
import { MEDIA_LABELS } from "@/lib/rss/form";

type Editing = { feed: Feed | null } | null;

function LastCheck({ feed }: { feed: Feed }) {
  const i18n = useI18n();
  const { t, locale } = i18n;
  if (feed.last_checked_at === null) return <span className="text-muted-foreground">{t("feeds.lastCheck.never")}</span>;
  const status = feed.last_status;
  return (
    <div className="flex flex-col items-start gap-1">
      <time dateTime={feed.last_checked_at} className="text-xs whitespace-nowrap">
        {formatLocalDateTime(feed.last_checked_at, locale) ?? feed.last_checked_at}
      </time>
      {status === null ? null : status.ok ? (
        <Badge variant="success">
          {status.item_count !== null ? t("feeds.lastCheck.okCount", { count: status.item_count }) : t("feeds.lastCheck.ok")}
        </Badge>
      ) : (
        <>
          <Badge variant="destructive">{t("feeds.lastCheck.error")}</Badge>
          <span className="text-xs text-destructive">
            {describeFeedFailure(status.error_code, status.message, i18n)}
          </span>
        </>
      )}
    </div>
  );
}

const STAGES = ["indexed", "active", "sent", "failed"] as const;

/** How many entries of the feed the database holds, then the non-empty stages. */
function ItemStats({ feed }: { feed: Feed }) {
  const { t } = useI18n();
  const stats = feed.item_stats;
  const stages = STAGES.filter((stage) => stats[stage] > 0);
  return (
    <div className="flex flex-col items-start gap-1" aria-label={t("feeds.entries.aria", { name: feed.name })} role="group">
      <span className="text-sm whitespace-nowrap" data-stat="total">
        {t("feeds.entries.total", { count: stats.total })}
      </span>
      {stages.map((stage) => (
        <span key={stage} className="text-xs whitespace-nowrap text-muted-foreground" data-stat={stage}>
          {t(`feeds.entries.${stage}`, { count: stats[stage] })}
        </span>
      ))}
    </div>
  );
}

export function FeedsPage() {
  const i18n = useI18n();
  const { t } = i18n;
  const [feeds, setFeeds] = React.useState<Feed[] | null>(null);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);
  const [attempt, setAttempt] = React.useState(0);
  const [editing, setEditing] = React.useState<Editing>(null);
  const [deleting, setDeleting] = React.useState<Feed | null>(null);
  const [busyId, setBusyId] = React.useState<number | null>(null);
  const [actionError, setActionError] = React.useState<{ error: unknown } | null>(null);
  const formRef = React.useRef<HTMLDivElement>(null);
  // Settings > Byparr URL: undefined while unknown (a failed read leaves it to the server).
  const [byparrUrl, setByparrUrl] = React.useState<string | null | undefined>(undefined);

  React.useEffect(() => {
    if (editing === null) return;
    let cancelled = false;
    getSettings()
      .then((settings) => {
        if (!cancelled) setByparrUrl(settings.byparr.url);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [editing]);

  React.useEffect(() => {
    const controller = new AbortController();
    getFeeds(controller.signal)
      .then((list) => {
        setFeeds(list);
        setFailure(null);
      })
      .catch((caught: unknown) => {
        if (!controller.signal.aborted) setFailure({ error: caught });
      });
    return () => controller.abort();
  }, [attempt]);

  // Bring the form into view when it opens.
  React.useEffect(() => {
    if (editing !== null) formRef.current?.scrollIntoView?.({ block: "start" });
  }, [editing]);

  function replace(feed: Feed) {
    setFeeds((current) => (current === null ? [feed] : current.map((other) => (other.id === feed.id ? feed : other))));
  }

  function onSaved(feed: Feed) {
    setFeeds((current) => {
      const list = current ?? [];
      return list.some((other) => other.id === feed.id)
        ? list.map((other) => (other.id === feed.id ? feed : other))
        : [...list, feed];
    });
    setEditing(null);
  }

  async function onToggle(feed: Feed, enabled: boolean) {
    setBusyId(feed.id);
    setActionError(null);
    try {
      replace(await updateFeed(feed.id, { enabled }));
    } catch (error) {
      setActionError({ error });
    } finally {
      setBusyId(null);
    }
  }

  async function onDelete(feed: Feed) {
    setDeleting(null);
    setBusyId(feed.id);
    setActionError(null);
    try {
      await deleteFeed(feed.id);
      setFeeds((current) => current?.filter((other) => other.id !== feed.id) ?? null);
      setEditing((current) => (current?.feed?.id === feed.id ? null : current));
    } catch (error) {
      setActionError({ error });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{t("feeds.title")}</h1>
        <Button onClick={() => setEditing({ feed: null })} disabled={editing !== null && editing.feed === null}>
          <Plus aria-hidden="true" />
          {t("feeds.add")}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">{t("feeds.intro")}</p>

      {failure ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            <span>{t("feeds.loadError", { error: describeApiError(failure.error, i18n) })}</span>
            <Button size="sm" variant="outline" onClick={() => setAttempt((n) => n + 1)}>
              {t("common.tryAgain")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {actionError ? <ProblemAlert error={actionError.error} /> : null}
      {feeds === null && !failure ? (
        <p role="status" className="text-muted-foreground">
          {t("feeds.loading")}
        </p>
      ) : null}
      {feeds !== null && feeds.length === 0 ? (
        <p role="status" className="text-muted-foreground">
          {t("feeds.empty")}
        </p>
      ) : null}

      {feeds !== null && feeds.length > 0 ? (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full min-w-[64rem] text-left">
            <caption className="sr-only">{t("feeds.tableCaption")}</caption>
            <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.name")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.url")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.type")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.category")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.target")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.enabled")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.entries")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.lastCheck")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("feeds.col.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {feeds.map((feed) => (
                <tr key={feed.id} className="border-b align-top">
                  <td className="px-3 py-3 text-sm font-medium">{feed.name}</td>
                  <td className="px-3 py-3 font-mono text-xs break-all">{feed.url}</td>
                  <td className="px-3 py-3 text-sm">{t(MEDIA_LABELS[feed.media_type])}</td>
                  <td className="px-3 py-3 font-mono text-sm">{feed.newznab_category}</td>
                  <td className="px-3 py-3 text-sm">
                    {feed.category_target === "sonarr"
                      ? "Sonarr"
                      : feed.category_target === "radarr"
                        ? "Radarr"
                        : t("common.categoryNone")}
                  </td>
                  <td className="px-3 py-3">
                    <Checkbox
                      checked={feed.enabled}
                      disabled={busyId === feed.id}
                      aria-label={t("feeds.toggleAria", { name: feed.name })}
                      onCheckedChange={(checked) => void onToggle(feed, checked === true)}
                    />
                  </td>
                  <td className="px-3 py-3">
                    <ItemStats feed={feed} />
                  </td>
                  <td className="px-3 py-3">
                    <LastCheck feed={feed} />
                  </td>
                  <td className="px-3 py-3">
                    {/* Icon buttons: the action is named on hover (title) and to assistive technology
                        (aria-label), which leaves the width to the last check column. */}
                    <div className="flex gap-1">
                      <Button
                        size="icon"
                        variant="outline"
                        className="size-8"
                        title={t("feeds.edit")}
                        aria-label={t("feeds.editAria", { name: feed.name })}
                        onClick={() => setEditing({ feed })}
                      >
                        <Pencil aria-hidden="true" />
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        className="size-8"
                        disabled={busyId === feed.id}
                        title={t("feeds.deleteLabel")}
                        aria-label={t("feeds.deleteAria", { name: feed.name })}
                        onClick={() => setDeleting(feed)}
                      >
                        <Trash2 aria-hidden="true" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {editing !== null ? (
        <div ref={formRef}>
          <FeedForm
            key={editing.feed?.id ?? "new"}
            feed={editing.feed}
            byparrUrl={byparrUrl}
            onSaved={onSaved}
            onCancel={() => setEditing(null)}
          />
        </div>
      ) : null}

      <Dialog open={deleting !== null} onOpenChange={(open) => (open ? undefined : setDeleting(null))}>
        <DialogContent>
          <DialogTitle>{t("feeds.delete.title")}</DialogTitle>
          <DialogDescription>{t("feeds.delete.body", { name: deleting?.name ?? "", count: deleting?.item_stats.total ?? 0 })}</DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" onClick={() => setDeleting(null)}>
              {t("feeds.delete.keep")}
            </Button>
            <Button variant="destructive" onClick={() => deleting && void onDelete(deleting)}>
              {t("feeds.delete.confirm")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
