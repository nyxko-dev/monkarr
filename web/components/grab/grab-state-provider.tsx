"use client";

import * as React from "react";

import type { SourceStatus } from "@/components/grab/source-input";
import { parseImage, parseText } from "@/lib/api/endpoints";
import type { ParseResponse, ParseWarning } from "@/lib/api/types";
import { applyParsedFields, EMPTY_FORM, type GrabFormValues } from "@/lib/grab/form";
import type { PasteContent } from "@/lib/grab/paste";

export interface GrabState {
  values: GrabFormValues;
  setValues: React.Dispatch<React.SetStateAction<GrabFormValues>>;
  warnings: ParseWarning[];
  parsedSubject: string | null;
  status: SourceStatus;
  setStatus(status: SourceStatus): void;
  rawText: string | null;
  rawKind: "text" | "image" | null;
  /** Forum text typed or pasted in the text area, not parsed yet (kept across pages). */
  draftText: string;
  setDraftText(text: string): void;
  /** Object URL of the pasted screenshot (revoked when replaced, reset or on sign-out). */
  previewUrl: string | null;
  /** Read a new source (text or screenshot) and prefill the form from it. */
  parse(content: PasteContent): Promise<void>;
  /** "Jump the queue" switch of the form (off by default). */
  priority: boolean;
  setPriority(priority: boolean): void;
  /** Forget everything of step 1 (new search). */
  reset(): void;
}

const GrabStateContext = React.createContext<GrabState | null>(null);

export function useGrabState(): GrabState {
  const value = React.useContext(GrabStateContext);
  if (value === null) throw new Error("useGrabState must be used inside <GrabStateProvider>");
  return value;
}

/**
 * Step 1 of the search (form values, parse warnings, source text/OCR, screenshot preview and
 * status), kept above the search page so that visiting another page and coming back finds it as
 * it was. React state only: nothing is written to any storage, and it is dropped when the
 * authenticated area unmounts (sign-out). The reference password stays as it always was: typed
 * by the user, cleared as soon as the launch is accepted (the whole step is reset) or a new source is read.
 */
export function GrabStateProvider({ children }: { children: React.ReactNode }) {
  const [values, setValues] = React.useState<GrabFormValues>(EMPTY_FORM);
  const [warnings, setWarnings] = React.useState<ParseWarning[]>([]);
  const [parsedSubject, setParsedSubject] = React.useState<string | null>(null);
  const [status, setStatus] = React.useState<SourceStatus>({ phase: "idle" });
  const [rawText, setRawText] = React.useState<string | null>(null);
  const [rawKind, setRawKind] = React.useState<"text" | "image" | null>(null);
  const [draftText, setDraftText] = React.useState("");
  const [priority, setPriority] = React.useState(false);
  const [previewUrl, setPreviewUrl] = React.useState<string | null>(null);
  const parseController = React.useRef<AbortController | null>(null);
  const previewUrlRef = React.useRef<string | null>(null);

  // Revoked from a ref (not inside a state updater): it must also happen when the area unmounts.
  const replacePreview = React.useCallback((next: string | null) => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    previewUrlRef.current = next;
    setPreviewUrl(next);
  }, []);

  // Free the screenshot and cancel a pending parse when the whole area goes away.
  React.useEffect(
    () => () => {
      parseController.current?.abort();
    },
    [],
  );
  React.useEffect(() => () => replacePreview(null), [replacePreview]);

  const parse = React.useCallback(
    async (content: PasteContent) => {
      parseController.current?.abort();
      const controller = new AbortController();
      parseController.current = controller;
      const kind = content.kind;
      setStatus({ phase: "parsing", kind });
      let result: ParseResponse;
      try {
        result =
          content.kind === "text" ? await parseText(content.text) : await parseImage(content.file);
      } catch (error) {
        if (controller.signal.aborted) return;
        setStatus({ phase: "error", kind, failure: { type: "api", error } });
        return;
      }
      if (controller.signal.aborted) return; // a newer source replaced this one
      // A new source means a new release: prefill, and never keep an earlier password. The
      // server decides which password to give: the NZBLNK `p` of a text (ADR 0017) or the value
      // of the forum password label, for a text or a screenshot (ADR 0017).
      const linkPassword = result.reference_password ?? "";
      setValues((current) => ({
        ...applyParsedFields(current, result.fields),
        referencePassword: linkPassword,
      }));
      setWarnings(result.fields.warnings);
      setParsedSubject(result.fields.subject ?? "");
      setRawKind(kind);
      setRawText(content.kind === "text" ? content.text : (result.ocr_text ?? ""));
      replacePreview(content.kind === "image" ? URL.createObjectURL(content.file) : null);
      setStatus({ phase: "done", kind });
    },
    [replacePreview],
  );

  const reset = React.useCallback(() => {
    parseController.current?.abort();
    setValues(EMPTY_FORM);
    setWarnings([]);
    setParsedSubject(null);
    setRawText(null);
    setRawKind(null);
    setDraftText("");
    setPriority(false);
    replacePreview(null);
    setStatus({ phase: "idle" });
  }, [replacePreview]);

  const value = React.useMemo<GrabState>(
    () => ({
      values,
      setValues,
      warnings,
      parsedSubject,
      status,
      setStatus,
      rawText,
      rawKind,
      draftText,
      setDraftText,
      priority,
      setPriority,
      previewUrl,
      parse,
      reset,
    }),
    [values, warnings, parsedSubject, status, rawText, rawKind, draftText, priority, previewUrl, parse, reset],
  );
  return <GrabStateContext.Provider value={value}>{children}</GrabStateContext.Provider>;
}
