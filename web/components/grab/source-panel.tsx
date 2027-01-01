"use client";

import * as React from "react";

import type { NzbSummary } from "@/lib/api/types";
import { formatBytes, formatLocalDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

interface SourcePanelProps {
  /** Raw OCR output or pasted text: shown as plain text only, never as HTML. */
  rawText: string | null;
  kind: "text" | "image" | null;
  /** Object URL of the pasted image (revoked by the owner). */
  previewUrl: string | null;
  /** The NZB file read in step 1 (ADR 0018): its name and summary, shown instead of a text. */
  nzb?: { filename: string | null; summary: NzbSummary } | null;
}

/** Side panel: the raw source next to the form, for comparison. Never persisted. */
export function SourcePanel({ rawText, kind, previewUrl, nzb = null }: SourcePanelProps) {
  const { t } = useI18n();
  if (nzb) return <NzbSummaryPanel nzb={nzb} />;
  return (
    <aside
      aria-labelledby="raw-title"
      className="flex flex-col gap-3 rounded-xl border bg-card p-4 lg:sticky lg:top-4"
    >
      <h2 id="raw-title" className="text-lg font-semibold">
        {kind === "image" ? t("sourcePanel.titleImage") : t("sourcePanel.titleText")}
      </h2>
      {previewUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- local blob preview, not optimizable
        <img
          src={previewUrl}
          alt={t("sourcePanel.previewAlt")}
          className="max-h-48 w-full rounded-md border object-contain"
        />
      ) : null}
      {rawText !== null ? (
        <pre
          tabIndex={0}
          aria-label={t("sourcePanel.rawAria")}
          className="max-h-96 overflow-auto rounded-md bg-background p-3 font-mono text-xs break-words whitespace-pre-wrap"
        >
          {rawText}
        </pre>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("sourcePanel.empty")}
        </p>
      )}
    </aside>
  );
}

/** Summary of an NZB file: what it holds, read by the server (display only). */
function NzbSummaryPanel({ nzb }: { nzb: { filename: string | null; summary: NzbSummary } }) {
  const { t, locale, formatNumber } = useI18n();
  const summary = nzb.summary;
  const posted = summary.posted_at ? formatLocalDateTime(summary.posted_at, locale) : null;
  return (
    <aside
      aria-labelledby="raw-title"
      className="flex flex-col gap-3 rounded-xl border bg-card p-4 lg:sticky lg:top-4"
    >
      <h2 id="raw-title" className="text-lg font-semibold">
        {t("sourcePanel.titleNzb")}
      </h2>
      {nzb.filename ? <p className="font-mono text-sm break-all">{nzb.filename}</p> : null}
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.files")}</dt>
        <dd>{formatNumber(summary.file_count)}</dd>
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.size")}</dt>
        <dd>{formatBytes(summary.total_bytes, locale)}</dd>
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.segments")}</dt>
        <dd>{formatNumber(summary.segment_count)}</dd>
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.posted")}</dt>
        <dd>{posted ?? t("sourcePanel.nzb.unknown")}</dd>
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.par2")}</dt>
        <dd>{summary.has_par2 ? t("sourcePanel.nzb.yes") : t("sourcePanel.nzb.no")}</dd>
        <dt className="text-muted-foreground">{t("sourcePanel.nzb.groups")}</dt>
        <dd>
          <ul className="flex flex-col gap-1 font-mono text-xs break-all">
            {summary.groups.map((group) => (
              <li key={group}>{group}</li>
            ))}
          </ul>
        </dd>
        {summary.posters.length > 0 ? (
          <>
            <dt className="text-muted-foreground">{t("sourcePanel.nzb.posters")}</dt>
            <dd>
              <ul className="flex flex-col gap-1 font-mono text-xs break-all">
                {summary.posters.map((poster) => (
                  <li key={poster}>{poster}</li>
                ))}
              </ul>
            </dd>
          </>
        ) : null}
      </dl>
      <p className="text-xs text-muted-foreground">{t("sourcePanel.nzb.note")}</p>
    </aside>
  );
}
