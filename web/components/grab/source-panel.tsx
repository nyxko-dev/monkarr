"use client";

import * as React from "react";

import { useT } from "@/lib/i18n/provider";

interface SourcePanelProps {
  /** Raw OCR output or pasted text: shown as plain text only, never as HTML. */
  rawText: string | null;
  kind: "text" | "image" | null;
  /** Object URL of the pasted image (revoked by the owner). */
  previewUrl: string | null;
}

/** Side panel: the raw source next to the form, for comparison. Never persisted. */
export function SourcePanel({ rawText, kind, previewUrl }: SourcePanelProps) {
  const t = useT();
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
