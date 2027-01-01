"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { BrushCleaning, ChevronDown, ChevronRight, Download, RefreshCw, RotateCcw, Square, Trash2, X } from "lucide-react";

import { ProblemAlert } from "@/components/problem-alert";
import { QueueDetails } from "@/components/queue/queue-details";
import { useQueue } from "@/components/queue/queue-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { cancelQueueItem, clearQueue, redownloadQueueItem, removeQueueItem, retryQueueItem } from "@/lib/api/endpoints";
import { describeApiError } from "@/lib/api/errors";
import { CLIENT_LABELS, type QueueItem } from "@/lib/api/types";
import { formatLocalDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n/provider";
import type { Translator } from "@/lib/i18n/translate";
import { canCancel, canRedownload, canRemove, canRetry, canStopDownload, isFinished, statusBadge } from "@/lib/queue/status";

/** Error of a failed item: the dictionary text of its code, else the server's fixed message. */
export function queueErrorText(item: QueueItem, i18n: Translator): string | null {
  if (item.error_code === null && item.error_message === null) return null;
  const known = item.error_code === null ? undefined : i18n.lookup(`queue.error.${item.error_code}`);
  return known ?? item.error_message ?? i18n.t("queue.error.unknown");
}

function Time({ label, iso, locale }: { label: string; iso: string | null; locale: string }) {
  if (iso === null) return null;
  return (
    <div>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="whitespace-nowrap">
        <time dateTime={iso}>{formatLocalDateTime(iso, locale) ?? iso}</time>
      </dd>
    </div>
  );
}

interface RowProps {
  item: QueueItem;
  busy: boolean;
  expanded: boolean;
  onToggle(): void;
  onRetry(): void;
  onRedownload(): void;
  onCancel(): void;
  onRemove(): void;
}

function QueueRow({ item, busy, expanded, onToggle, onRetry, onRedownload, onCancel, onRemove }: RowProps) {
  const i18n = useI18n();
  const { t, locale } = i18n;
  const error = queueErrorText(item, i18n);
  const badge = statusBadge(item);
  // A click on the row toggles the details, except on its own buttons and links (they act alone).
  const onRowClick = (event: React.MouseEvent<HTMLTableRowElement>) => {
    if (event.target instanceof Element && event.target.closest("button, a, input, select, textarea")) return;
    onToggle();
  };
  return (
    <>
      {/* The open row and its details read as one block: lighter row, recessed darker details,
          one orange edge along both. Closed rows keep a transparent edge so nothing shifts. */}
      <tr
        id={`queue-item-${item.id}`}
        data-expanded={expanded}
        className={cn(
          "cursor-pointer align-top transition-colors",
          expanded ? "bg-accent" : "border-b hover:bg-muted/50",
        )}
        onClick={onRowClick}
      >
        <td className={cn("border-l-4 px-3 py-3", expanded ? "border-l-primary" : "border-l-transparent")}>
          <div className="flex flex-col items-start gap-1">
            <Badge
              variant={badge.variant}
              data-status={item.status}
              data-phase={item.status === "sent_to_client" ? (item.download_phase ?? undefined) : undefined}
            >
              {t(badge.key)}
            </Badge>
            {item.status === "sent_to_client" && item.download_client !== null ? (
              <span data-client={item.download_client} className="text-xs text-muted-foreground">
                {t("queue.status.in", { client: CLIENT_LABELS[item.download_client] })}
              </span>
            ) : null}
            {item.status === "sent_to_client" && item.download_gone ? (
              <span data-gone="" className="text-xs text-muted-foreground">
                {t("queue.status.gone", { client: CLIENT_LABELS[item.download_client ?? "nzbget"] })}
              </span>
            ) : null}
          </div>
        </td>
        <td className="px-3 py-3 text-sm">
          <div className="flex flex-wrap items-center gap-1">
            {item.source === "rss" ? (
              <Badge variant="default" data-rss="">
                {t("queue.source.rss")}
              </Badge>
            ) : null}
            {/* A long feed name wraps instead of widening the table. */}
            <Badge
              variant={item.source === "rss" ? "secondary" : "outline"}
              data-source={item.source}
              className="max-w-full whitespace-normal [overflow-wrap:anywhere]"
            >
              {item.source === "manual"
                ? t("queue.source.manual")
                : item.source === "nzb"
                  ? t("queue.source.nzb")
                  : (item.feed_name ?? t("queue.feedDeleted"))}
            </Badge>
            {item.priority ? <Badge variant="default" data-priority="">{t("queue.priority")}</Badge> : null}
          </div>
        </td>
        {/* The release column gives way first: its text may break anywhere, so the table fits the
            page on desktop without a horizontal scrollbar. */}
        <td className="min-w-0 px-3 py-3" data-release-cell="">
          <p className="font-mono text-sm [overflow-wrap:anywhere]">{item.release_name}</p>
          <p className="font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">{item.filename}</p>
        </td>
        <td className="px-3 py-3 text-xs">
          <dl className="flex flex-col gap-0.5">
            <Time label={t("queue.time.triggered")} iso={item.triggered_at} locale={locale} />
            {/* After the search, right before the send to the client (an NZB file entry is never searched). */}
            <Time label={t("queue.time.sending")} iso={item.sending_at} locale={locale} />
            <Time label={t("queue.time.finished")} iso={item.finished_at} locale={locale} />
          </dl>
        </td>
        <td className="px-3 py-3 text-sm tabular-nums">{item.attempts}</td>
        <td className="px-3 py-3 text-sm">
          {error ? (
            <span className="text-destructive">
              {error}
              {item.error_code ? (
                <span className="block font-mono text-xs [overflow-wrap:anywhere]">({item.error_code})</span>
              ) : null}
            </span>
          ) : null}
        </td>
        <td className="px-3 py-3">
          <div className="flex flex-wrap gap-1">
            {canRetry(item.status) ? (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={onRetry}
                aria-label={t("queue.action.retryAria", { release: item.release_name })}
              >
                <RotateCcw aria-hidden="true" />
                {t("queue.action.retry")}
              </Button>
            ) : null}
            {canRedownload(item) ? (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={onRedownload}
                aria-label={t("queue.action.redownloadAria", { release: item.release_name })}
              >
                <Download aria-hidden="true" />
                {t("queue.action.redownload")}
              </Button>
            ) : null}
            {canCancel(item.status) ? (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={onCancel}
                aria-label={t("queue.action.cancelAria", { release: item.release_name })}
              >
                <X aria-hidden="true" />
                {t("queue.action.cancel")}
              </Button>
            ) : null}
            {canStopDownload(item) ? (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={onCancel}
                aria-label={t("queue.action.stopAria", { release: item.release_name })}
              >
                <Square aria-hidden="true" />
                {t("queue.action.stop")}
              </Button>
            ) : null}
            {canRemove(item.status) ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={onRemove}
                aria-label={t("queue.action.removeAria", { release: item.release_name })}
              >
                <Trash2 aria-hidden="true" />
                {t("queue.action.remove")}
              </Button>
            ) : null}
            <Button
              size="sm"
              variant="ghost"
              aria-expanded={expanded}
              aria-controls={expanded ? `queue-details-${item.id}` : undefined}
              onClick={onToggle}
              aria-label={t("queue.action.detailsAria", { release: item.release_name })}
            >
              {expanded ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
              {t("queue.action.details")}
            </Button>
          </div>
        </td>
      </tr>
      {expanded ? (
        <tr id={`queue-details-${item.id}`} className="border-b-2 border-b-primary/40 bg-background">
          <td colSpan={7} className="border-l-4 border-l-primary px-4 py-4 shadow-inner">
            {/* Zero intrinsic width: long log lines or groups never widen the table. */}
            <div className="w-0 min-w-full" data-details-box="">
              <QueueDetails item={item} />
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}

export function QueuePage() {
  const i18n = useI18n();
  const { t } = i18n;
  const { items, error, refresh } = useQueue();
  // `?item=<id>` (the redirect after "Launch") opens that entry and scrolls to it.
  const param = Number(useSearchParams()?.get("item"));
  const focusId = Number.isInteger(param) && param > 0 ? param : null;
  const [expanded, setExpanded] = React.useState<ReadonlySet<number>>(
    () => new Set(focusId === null ? [] : [focusId]),
  );
  const [seenFocus, setSeenFocus] = React.useState(focusId);
  if (focusId !== seenFocus) {
    setSeenFocus(focusId);
    if (focusId !== null) setExpanded((current) => new Set(current).add(focusId));
  }
  const scrolledTo = React.useRef<number | null>(null);
  const [busyId, setBusyId] = React.useState<number | null>(null);
  const [actionError, setActionError] = React.useState<{ error: unknown } | null>(null);
  const [cancelling, setCancelling] = React.useState<QueueItem | null>(null);
  // The same route cancels a search and stops a download (ADR 0020); only the dialog differs.
  const stopping = cancelling !== null && cancelling.status === "sent_to_client";
  const [removing, setRemoving] = React.useState<QueueItem | null>(null);
  const [clearing, setClearing] = React.useState(false);
  const [clearBusy, setClearBusy] = React.useState(false);
  const [cleared, setCleared] = React.useState<number | null>(null);

  // Fresh data when the page opens (the provider only polls lightly while nothing is active).
  React.useEffect(() => {
    void refresh();
  }, [refresh]);

  // Scroll to the focused entry once it is in the list (a new entry shows up after a refresh).
  React.useEffect(() => {
    if (focusId === null || scrolledTo.current === focusId || items === null) return;
    const row = document.getElementById(`queue-item-${focusId}`);
    if (row === null) return;
    scrolledTo.current = focusId;
    row.scrollIntoView?.({ block: "center" });
  }, [focusId, items]);

  async function act(item: QueueItem, action: () => Promise<unknown>) {
    setBusyId(item.id);
    setActionError(null);
    try {
      await action();
    } catch (caught) {
      setActionError({ error: caught });
    } finally {
      setBusyId(null);
      await refresh();
    }
  }

  async function clearFinished() {
    setClearing(false);
    setClearBusy(true);
    setActionError(null);
    setCleared(null);
    try {
      const result = await clearQueue();
      await refresh();
      setCleared(result.removed);
    } catch (caught) {
      setActionError({ error: caught });
    } finally {
      setClearBusy(false);
    }
  }

  function toggle(id: number) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{t("queue.title")}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={clearBusy || !(items ?? []).some(isFinished)}
            onClick={() => setClearing(true)}
          >
            <BrushCleaning aria-hidden="true" />
            {t("queue.clear.button")}
          </Button>
          <Button variant="outline" size="sm" onClick={() => void refresh()}>
            <RefreshCw aria-hidden="true" />
            {t("queue.refresh")}
          </Button>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">{t("queue.intro")}</p>

      {error ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            <span>{t("queue.loadError", { error: describeApiError(error.error, i18n) })}</span>
            <Button size="sm" variant="outline" onClick={() => void refresh()}>
              {t("common.tryAgain")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {actionError ? <ProblemAlert error={actionError.error} /> : null}
      {cleared !== null ? (
        <p role="status" className="text-sm text-muted-foreground">
          {cleared === 1 ? t("queue.clear.resultOne") : t("queue.clear.result", { count: cleared })}
        </p>
      ) : null}

      {items === null && !error ? (
        <p role="status" className="text-muted-foreground">
          {t("queue.loading")}
        </p>
      ) : null}
      {items !== null && items.length === 0 ? (
        <p role="status" className="text-muted-foreground">
          {t("queue.empty")}
        </p>
      ) : null}

      {items !== null && items.length > 0 ? (
        <div className="overflow-x-auto rounded-xl border bg-card">
          {/* Below the desktop width the table keeps its minimum width and scrolls inside its
              frame; on desktop it fits the page (no horizontal scrollbar). */}
          <table className="w-full min-w-[56rem] text-left lg:min-w-0" data-queue-table="">
            <caption className="sr-only">{t("queue.tableCaption")}</caption>
            <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.status")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.source")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.release")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.times")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.attempts")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.error")}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t("queue.col.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <QueueRow
                  key={item.id}
                  item={item}
                  busy={busyId === item.id}
                  expanded={expanded.has(item.id)}
                  onToggle={() => toggle(item.id)}
                  onRetry={() => void act(item, () => retryQueueItem(item.id))}
                  onRedownload={() => void act(item, () => redownloadQueueItem(item.id))}
                  onCancel={() => setCancelling(item)}
                  onRemove={() => setRemoving(item)}
                />
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <Dialog open={clearing} onOpenChange={setClearing}>
        <DialogContent>
          <DialogTitle>{t("queue.clear.title")}</DialogTitle>
          <DialogDescription>{t("queue.clear.body")}</DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" onClick={() => setClearing(false)}>
              {t("queue.clear.keep")}
            </Button>
            <Button variant="destructive" onClick={() => void clearFinished()}>
              {t("queue.clear.confirm")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={cancelling !== null} onOpenChange={(open) => (open ? undefined : setCancelling(null))}>
        <DialogContent>
          <DialogTitle>{t(stopping ? "queue.stop.title" : "queue.cancel.title")}</DialogTitle>
          <DialogDescription>
            {t(
              stopping ? "queue.stop.body" : cancelling?.status === "sending" ? "queue.cancel.bodySending" : "queue.cancel.body",
              {
                release: cancelling?.release_name ?? "",
                client: CLIENT_LABELS[cancelling?.download_client ?? "nzbget"],
              },
            )}
          </DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" onClick={() => setCancelling(null)}>
              {t(stopping ? "queue.stop.keep" : "queue.cancel.keep")}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                const item = cancelling;
                setCancelling(null);
                if (item) void act(item, () => cancelQueueItem(item.id));
              }}
            >
              {t(stopping ? "queue.stop.confirm" : "queue.cancel.confirm")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={removing !== null} onOpenChange={(open) => (open ? undefined : setRemoving(null))}>
        <DialogContent>
          <DialogTitle>{t("queue.remove.title")}</DialogTitle>
          <DialogDescription>
            {t("queue.remove.body", { release: removing?.release_name ?? "" })}
          </DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" onClick={() => setRemoving(null)}>
              {t("queue.remove.keep")}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                const item = removing;
                setRemoving(null);
                if (item) void act(item, () => removeQueueItem(item.id));
              }}
            >
              {t("queue.remove.confirm")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
