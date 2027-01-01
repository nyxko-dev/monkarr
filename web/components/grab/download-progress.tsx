"use client";

import { useId, type ReactNode } from "react";
import { CircleAlert, CircleCheck, CircleX, Loader } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { DownloadProgressState } from "@/components/grab/use-download-progress";
import { describeApiError, describeClientReason } from "@/lib/api/errors";
import { CLIENT_LABELS, type ClientKind, type DownloadProgress } from "@/lib/api/types";
import { formatBytes, formatLocalDateTime, formatDuration, formatPermille, formatRate } from "@/lib/format";
import { finalStatusText, PHASE_KEYS, PHASE_TONES, stageLabel, type PhaseTone } from "@/lib/grab/download";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

const BADGE_VARIANTS = {
  neutral: "secondary",
  active: "outline",
  success: "success",
  warning: "warning",
  error: "destructive",
} as const satisfies Record<PhaseTone, "secondary" | "outline" | "success" | "warning" | "destructive">;

interface BarProps {
  /** 0 to 100, or null for an indeterminate bar. */
  percent: number | null;
  label: string;
}

/** Native progress element (no inline style, which the CSP refuses); indeterminate without a value. */
function Bar({ percent, label }: BarProps) {
  const value = percent === null ? undefined : Math.min(100, Math.max(0, percent));
  return (
    <progress
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value === undefined ? undefined : Math.round(value * 10) / 10}
      max={100}
      value={value}
      className={cn(
        "block h-2.5 w-full appearance-none overflow-hidden rounded-full bg-muted",
        "[&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary",
        "[&::-moz-progress-bar]:bg-primary",
        value === undefined && "animate-pulse",
      )}
    />
  );
}

function Stat({ label, children, alert }: { label: string; children: ReactNode; alert?: boolean }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className={cn("text-sm", alert && "font-semibold text-warning")}>{children}</dd>
    </div>
  );
}

/** Final outcome message once the download client is done with the item. */
function Outcome({ progress }: { progress: DownloadProgress }) {
  const i18n = useI18n();
  const { t } = i18n;
  const { phase, final_status: status } = progress;
  const client = CLIENT_LABELS[progress.client];
  if (phase === "completed") {
    return (
      <Alert variant="success">
        <AlertDescription className="flex items-start gap-2">
          <CircleCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            <span className="font-semibold">{t("download.outcome.completed")}</span>
            {status ? (
              <span className="block">
                {finalStatusText(status, i18n)} <span className="font-mono text-xs">({status})</span>
              </span>
            ) : null}
          </span>
        </AlertDescription>
      </Alert>
    );
  }
  if (phase !== "warning" && phase !== "failed" && phase !== "deleted") return null;
  const variant = phase === "warning" ? "warning" : "destructive";
  const headline =
    phase === "warning"
      ? t("download.outcome.warning", { client })
      : phase === "failed"
        ? t("download.outcome.failed")
        : t("download.outcome.deleted", { client });
  const Icon = phase === "warning" ? CircleAlert : CircleX;
  return (
    <Alert variant={variant} role={phase === "warning" ? "status" : "alert"} data-outcome={phase}>
      <AlertDescription className="flex items-start gap-2">
        <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>
          <span className="font-semibold">{headline}</span>
          {status ? (
            <span className="block">
              {finalStatusText(status, i18n)} <span className="font-mono text-xs">({status})</span>
            </span>
          ) : null}
        </span>
      </AlertDescription>
    </Alert>
  );
}

const MESSAGE_STYLES = {
  error: "border-destructive bg-destructive/10",
  warning: "border-warning bg-warning/10",
  info: "border-border bg-muted/40",
} as const;
const MESSAGE_BADGES = { error: "destructive", warning: "warning", info: "secondary" } as const;

function Messages({ messages, client }: { messages: DownloadProgress["messages"]; client: string }) {
  const { t, locale } = useI18n();
  const titleId = useId();
  if (messages.length === 0) return null;
  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-2">
      <h3 id={titleId} className="text-sm font-semibold">
        {t("download.messages.title", { client })}
      </h3>
      <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto rounded-lg border p-2">
        {messages.map((message, index) => (
          <li
            key={`${message.time}-${index}`}
            data-kind={message.kind}
            className={cn(
              "flex flex-wrap items-baseline gap-x-2 rounded-md border-l-4 px-2 py-1 text-sm",
              MESSAGE_STYLES[message.kind],
            )}
          >
            <Badge variant={MESSAGE_BADGES[message.kind]}>
              {message.kind === "error"
                ? t("download.messages.error")
                : message.kind === "warning"
                  ? t("download.messages.warning")
                  : t("download.messages.info")}
            </Badge>
            <time dateTime={message.time} className="text-xs text-muted-foreground">
              {formatLocalDateTime(message.time, locale) ?? message.time}
            </time>
            <span className="min-w-0 break-words font-mono">{message.text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * Live progress of the sent NZB in its download client (`client`: the one the entry was sent to,
 * until the first answer names it). The state comes from the single poller of the search
 * process provider (see `useDownloadProgress`): the panel itself never polls.
 */
export function DownloadProgressPanel({ state, client: expected }: { state: DownloadProgressState; client: ClientKind }) {
  const i18n = useI18n();
  const { t, locale } = i18n;
  const { progress, error } = state;
  const client = CLIENT_LABELS[progress?.client ?? expected];
  const titleId = useId(); // several panels can be on one page (queue)

  const notice = error
    ? (describeClientReason(error.error, i18n) ?? describeApiError(error.error, i18n))
    : null;

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-3">
      <h3 id={titleId} className="text-base font-semibold">
        {t("download.progress.title")}
      </h3>

      {progress === null ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          {error ? null : <Loader aria-hidden="true" className="size-4 animate-spin" />}
          {error ? t("download.progress.unavailable") : t("download.progress.loading", { client })}
        </p>
      ) : (
        <>
          {progress.saved ? (
            <Alert variant="warning" role="status" data-saved="">
              <AlertDescription>{t("download.saved", { client })}</AlertDescription>
            </Alert>
          ) : null}
          {/* Only the phase is announced: the numbers change every poll and would flood a reader. */}
          <p role="status" aria-live="polite" className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted-foreground">{t("download.phase.label")}</span>
            <Badge variant={BADGE_VARIANTS[PHASE_TONES[progress.phase]]} data-phase={progress.phase}>
              {t(PHASE_KEYS[progress.phase])}
            </Badge>
          </p>

          <div className="flex flex-col gap-1">
            <Bar percent={progress.percent} label={t("download.progress.aria")} />
            {progress.percent !== null ? (
              <p className="text-xs text-muted-foreground">
                {new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(
                  Math.min(100, Math.max(0, progress.percent)) / 100,
                )}
              </p>
            ) : null}
          </div>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
            {progress.downloaded_bytes !== null ? (
              <Stat label={t("download.stat.downloaded")}>
                {progress.total_bytes !== null
                  ? t("download.stat.downloadedOf", {
                      done: formatBytes(progress.downloaded_bytes, locale),
                      total: formatBytes(progress.total_bytes, locale),
                    })
                  : formatBytes(progress.downloaded_bytes, locale)}
              </Stat>
            ) : null}
            {progress.download_rate_bps !== null && progress.phase === "downloading" ? (
              <Stat label={t("download.stat.speed")}>{formatRate(progress.download_rate_bps, locale)}</Stat>
            ) : null}
            {progress.eta_seconds !== null && progress.phase === "downloading" ? (
              <Stat label={t("download.stat.eta")}>{formatDuration(progress.eta_seconds, locale)}</Stat>
            ) : null}
            {progress.health_permille !== null ? (
              <Stat label={t("download.stat.health")} alert={progress.health_permille < 1000}>
                {formatPermille(progress.health_permille, locale)}
              </Stat>
            ) : null}
          </dl>

          {progress.post_stage !== null || progress.post_info ? (
            <div className="flex flex-col gap-1 rounded-lg border p-3">
              {progress.post_stage !== null ? (
                <p className="text-sm">
                  <span className="text-muted-foreground">{t("download.stat.stage")} </span>
                  <span className="font-medium">{stageLabel(progress.post_stage, i18n)}</span>
                </p>
              ) : null}
              {progress.post_stage_progress_permille !== null ? (
                <>
                  <Bar
                    percent={progress.post_stage_progress_permille / 10}
                    label={t("download.stage.progressAria")}
                  />
                  <p className="text-xs text-muted-foreground">
                    {formatPermille(progress.post_stage_progress_permille, locale)}
                  </p>
                </>
              ) : null}
              {progress.post_info ? (
                <p className="min-w-0 break-words font-mono text-xs text-muted-foreground">
                  {progress.post_info}
                </p>
              ) : null}
            </div>
          ) : null}

          <Outcome progress={progress} />
          <Messages messages={progress.messages} client={client} />
        </>
      )}

      {notice ? (
        <Alert variant="warning" role="status" data-testid="download-poll-error">
          <AlertDescription>{t("download.progress.pollFailed", { reason: notice })}</AlertDescription>
        </Alert>
      ) : null}
    </section>
  );
}
