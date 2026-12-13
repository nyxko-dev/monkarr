"use client";

import * as React from "react";
import { ClipboardPaste, ImageUp, ScanText } from "lucide-react";

import { StepHeading } from "@/components/grab/step-heading";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { describeProblem } from "@/lib/api/errors";
import {
  classifyClipboard,
  isEditableTarget,
  type PasteContent,
} from "@/lib/grab/paste";
import { useI18n } from "@/lib/i18n/provider";
import { checkSourceText, MAX_SOURCE_TEXT_LENGTH } from "@/lib/validation";

/** Why a source could not be read; described in the active language at render time. */
export type SourceFailure = { type: "api"; error: unknown } | { type: "not_image" };

export type SourceStatus =
  | { phase: "idle" }
  | { phase: "parsing"; kind: "text" | "image" }
  | { phase: "done"; kind: "text" | "image" }
  | { phase: "error"; kind: "text" | "image"; failure: SourceFailure };

/**
 * Example of forum text shown in the placeholder. These are the French labels of the forum
 * that Monkarr parses: data, not UI text, so they are the same in every language.
 */
const FORUM_TEXT_EXAMPLE = "Titre : … / Release : … / Nom à chercher dans les groupes : …";

interface SourceInputProps {
  status: SourceStatus;
  /** Forum text of the text area (held by the caller, so "New search" can clear it). */
  text: string;
  onTextChange(text: string): void;
  /** A new source was provided (paste, file or typed text). */
  onContent(content: PasteContent): void;
  /** A file was chosen that is not an image. */
  onRejected(): void;
  disabled?: boolean;
}

export function SourceInput({ status, text, onTextChange, onContent, onRejected, disabled }: SourceInputProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const fileRef = React.useRef<HTMLInputElement>(null);
  const textIssue = text === "" ? null : checkSourceText(text);
  const parsing = status.phase === "parsing";

  function failureText(failure: SourceFailure): string {
    if (failure.type === "not_image") return t("source.notImage");
    const { message, details } = describeProblem(failure.error, i18n);
    return [message, ...details].join(" ");
  }

  // Ctrl+V anywhere on the page, except inside a field (where the native paste applies).
  React.useEffect(() => {
    if (disabled) return;
    function onPaste(event: ClipboardEvent) {
      if (isEditableTarget(event.target) || !event.clipboardData) return;
      const content = classifyClipboard(event.clipboardData);
      if (content === null) return;
      event.preventDefault();
      onContent(content);
    }
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, [disabled, onContent]);

  function onTextareaPaste(event: React.ClipboardEvent<HTMLTextAreaElement>) {
    // Text pastes natively; a clipboard image (ignored by textareas) goes to the OCR.
    const content = classifyClipboard(event.clipboardData);
    if (content?.kind === "image") {
      event.preventDefault();
      onContent(content);
    }
  }

  function onFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // allow choosing the same file again
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      onRejected();
      return;
    }
    onContent({ kind: "image", file });
  }

  return (
    <section
      aria-labelledby="source-title"
      data-part="source"
      className="flex flex-col gap-4 rounded-xl border bg-muted/40 p-4 sm:p-5"
    >
      <StepHeading id="source-title" step={1} title={t("source.title")} intro={t("source.intro")} />

      <div
        tabIndex={disabled ? -1 : 0}
        role="group"
        aria-label={t("source.pasteZoneAria")}
        aria-describedby="paste-zone-help"
        className="flex flex-col items-center gap-2 rounded-xl border-2 border-dashed border-input bg-card/50 px-4 py-6 text-center outline-none focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ClipboardPaste aria-hidden="true" className="size-6 text-primary" />
        <p className="font-medium">{t("source.pasteTitle")}</p>
        <p id="paste-zone-help" className="text-sm text-muted-foreground">
          {i18n.rich("source.pasteHelp", {
            kbd: (text) => <kbd className="rounded border px-1">{text}</kbd>,
          })}
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          <input
            ref={fileRef}
            id="source-file"
            type="file"
            accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
            className="sr-only"
            onChange={onFile}
            disabled={disabled}
            tabIndex={-1}
          />
          <Button variant="outline" size="sm" disabled={disabled} onClick={() => fileRef.current?.click()}>
            <ImageUp aria-hidden="true" />
            {t("source.chooseImage")}
          </Button>
        </div>
      </div>

      <div className="flex flex-col gap-2">
        <Label htmlFor="source-text">{t("source.textLabel")}</Label>
        <Textarea
          id="source-text"
          rows={4}
          spellCheck={false}
          disabled={disabled}
          value={text}
          onChange={(e) => onTextChange(e.target.value)}
          onPaste={onTextareaPaste}
          aria-invalid={textIssue ? true : undefined}
          aria-describedby={textIssue ? "source-text-error" : undefined}
          placeholder={t("source.textPlaceholder", { example: FORUM_TEXT_EXAMPLE })}
        />
        {textIssue ? (
          <p id="source-text-error" className="text-xs font-medium text-destructive">
            {textIssue === "too_long"
              ? t("source.textTooLong", { max: i18n.formatNumber(MAX_SOURCE_TEXT_LENGTH) })
              : t("source.textControlChars")}
          </p>
        ) : null}
        <div>
          <Button
            variant="secondary"
            size="sm"
            disabled={disabled || parsing || text.trim() === "" || textIssue !== null}
            onClick={() => onContent({ kind: "text", text })}
          >
            <ScanText aria-hidden="true" />
            {t("source.parseText")}
          </Button>
        </div>
      </div>

      <div aria-live="polite" aria-atomic="true">
        {status.phase === "parsing" ? (
          <Alert variant="info" role="status">
            <AlertDescription>
              {status.kind === "image" ? t("source.parsingImage") : t("source.parsingText")}
            </AlertDescription>
          </Alert>
        ) : null}
        {status.phase === "done" ? (
          <Alert variant="success" role="status">
            <AlertDescription>
              {status.kind === "image" ? t("source.doneImage") : t("source.doneText")}
            </AlertDescription>
          </Alert>
        ) : null}
      </div>
      {status.phase === "error" ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>
            {failureText(status.failure)}
          </AlertDescription>
        </Alert>
      ) : null}
    </section>
  );
}
