"use client";

import * as React from "react";

import type { SourceStatus } from "@/components/grab/source-input";
import { inspectNzb, parseImage, parseText } from "@/lib/api/endpoints";
import type { EmptiedField, NzbInspection, ParseResponse, ParseWarning } from "@/lib/api/types";
import { blockAttention, categoryUndetermined, detectedBlocks, orderBlocks, type FormBlock } from "@/lib/grab/attention";
import { applyParsedFields, EMPTY_FORM, validateForm, type GrabFormValues } from "@/lib/grab/form";
import { nzbFormFrom, readNzbFile, type NzbFormValues } from "@/lib/grab/nzb";
import type { PasteContent } from "@/lib/grab/paste";

/**
 * What step 2 shows: nothing yet, the search form filled from a source (`search`), the empty
 * search form (`manual`), or the form of an NZB file (`nzb`).
 */
export type GrabMode = "none" | "search" | "manual" | "nzb";

/** An NZB file read in step 1: its bytes (base64, memory only), its name and what it prefilled. */
export interface LoadedNzb {
  base64: string;
  filename: string | null;
  inspection: NzbInspection;
}

export interface GrabState {
  mode: GrabMode;
  /** Current step of the stepper: 1 (source) or 2 (details); one shown at a time. */
  openStep: 1 | 2;
  setOpenStep(step: 1 | 2): void;
  values: GrabFormValues;
  setValues: React.Dispatch<React.SetStateAction<GrabFormValues>>;
  warnings: ParseWarning[];
  emptiedFields: EmptiedField[];
  /** Blocks the source filled, and the blocks listed first (fixed when the source was read). */
  detected: FormBlock[];
  firstBlocks: FormBlock[];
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
  /**
   * Read a new source (text or screenshot) and prefill the search form from it; `utcDefault` is
   * the saved default of the "Time is in UTC" box, the zone a prefilled time is written in.
   */
  parse(content: PasteContent, utcDefault?: boolean): Promise<void>;
  /** Read an NZB file and prefill the NZB form from it (ADR 0018). */
  loadNzb(file: File): Promise<void>;
  nzb: LoadedNzb | null;
  nzbValues: NzbFormValues | null;
  setNzbValues(values: NzbFormValues): void;
  /** Open an empty search form, without any source. */
  startManual(): void;
  /** "Jump the queue" switch of the form (off by default). */
  priority: boolean;
  setPriority(priority: boolean): void;
  /** Forget everything of step 1 (new download). */
  reset(): void;
}

const GrabStateContext = React.createContext<GrabState | null>(null);

export function useGrabState(): GrabState {
  const value = React.useContext(GrabStateContext);
  if (value === null) throw new Error("useGrabState must be used inside <GrabStateProvider>");
  return value;
}

/**
 * State of the new download page (source, current step, form values, parse warnings, source
 * text/OCR, screenshot preview, NZB file), kept above the page so that visiting another page and
 * coming back finds it as it was. React state only: nothing is written to any storage, and it is
 * dropped when the authenticated area unmounts (sign-out). A new source replaces the previous one
 * entirely, its password included; a successful "Add to queue" resets everything.
 */
export function GrabStateProvider({ children }: { children: React.ReactNode }) {
  const [mode, setMode] = React.useState<GrabMode>("none");
  const [openStep, setOpenStep] = React.useState<1 | 2>(1);
  const [values, setValues] = React.useState<GrabFormValues>(EMPTY_FORM);
  const [warnings, setWarnings] = React.useState<ParseWarning[]>([]);
  const [emptiedFields, setEmptiedFields] = React.useState<EmptiedField[]>([]);
  const [detected, setDetected] = React.useState<FormBlock[]>([]);
  const [firstBlocks, setFirstBlocks] = React.useState<FormBlock[]>([]);
  const [parsedSubject, setParsedSubject] = React.useState<string | null>(null);
  const [status, setStatus] = React.useState<SourceStatus>({ phase: "idle" });
  const [rawText, setRawText] = React.useState<string | null>(null);
  const [rawKind, setRawKind] = React.useState<"text" | "image" | null>(null);
  const [draftText, setDraftText] = React.useState("");
  const [priority, setPriority] = React.useState(false);
  const [previewUrl, setPreviewUrl] = React.useState<string | null>(null);
  const [nzb, setNzb] = React.useState<LoadedNzb | null>(null);
  const [nzbValues, setNzbValues] = React.useState<NzbFormValues | null>(null);
  const parseController = React.useRef<AbortController | null>(null);
  const previewUrlRef = React.useRef<string | null>(null);

  // Revoked from a ref (not inside a state updater): it must also happen when the area unmounts.
  const replacePreview = React.useCallback((next: string | null) => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    previewUrlRef.current = next;
    setPreviewUrl(next);
  }, []);

  // Free the screenshot and cancel a pending read when the whole area goes away.
  React.useEffect(
    () => () => {
      parseController.current?.abort();
    },
    [],
  );
  React.useEffect(() => () => replacePreview(null), [replacePreview]);

  /** A new read replaces any pending one; returns its controller. */
  const begin = React.useCallback(() => {
    parseController.current?.abort();
    const controller = new AbortController();
    parseController.current = controller;
    return controller;
  }, []);

  /** Forget the source-specific state of the previous source (search or NZB). */
  const clearSource = React.useCallback(() => {
    setWarnings([]);
    setEmptiedFields([]);
    setDetected([]);
    setFirstBlocks([]);
    setParsedSubject(null);
    setRawText(null);
    setRawKind(null);
    setNzb(null);
    setNzbValues(null);
    replacePreview(null);
  }, [replacePreview]);

  const parse = React.useCallback(
    async (content: PasteContent, utcDefault = false) => {
      const controller = begin();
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
      clearSource();
      // A new source means a new release: prefill, and never keep an earlier password. The
      // server decides which password to give: the NZBLNK `p` of a text or the value of the
      // forum password label, for a text or a screenshot (ADR 0017).
      const next: GrabFormValues = {
        ...applyParsedFields(EMPTY_FORM, result.fields, utcDefault),
        referencePassword: result.reference_password ?? "",
      };
      const emptied = result.fields.emptied_fields ?? [];
      setValues(next);
      setWarnings(result.fields.warnings);
      setEmptiedFields(emptied);
      const detected = detectedBlocks(result);
      setDetected(detected);
      // The order is decided once, here: a block does not jump while the user fixes it.
      const attention = blockAttention(
        validateForm(next, new Date()),
        result.fields.warnings,
        emptied,
        categoryUndetermined(detected, next.categoryTarget),
      );
      setFirstBlocks(orderBlocks(attention).first);
      setParsedSubject(result.fields.subject ?? "");
      setRawKind(kind);
      setRawText(content.kind === "text" ? content.text : (result.ocr_text ?? ""));
      replacePreview(content.kind === "image" ? URL.createObjectURL(content.file) : null);
      setMode("search");
      setOpenStep(2);
      setStatus({ phase: "done", kind });
    },
    [begin, clearSource, replacePreview],
  );

  const loadNzb = React.useCallback(
    async (file: File) => {
      const controller = begin();
      setStatus({ phase: "parsing", kind: "nzb" });
      let loaded: LoadedNzb;
      try {
        const read = await readNzbFile(file);
        if ("issue" in read) {
          if (!controller.signal.aborted) {
            setStatus({ phase: "error", kind: "nzb", failure: { type: "nzb_file", issue: read.issue } });
          }
          return;
        }
        const filename = file.name || null;
        const inspection = await inspectNzb(read.base64, filename);
        loaded = { base64: read.base64, filename, inspection };
      } catch (error) {
        if (controller.signal.aborted) return;
        setStatus({ phase: "error", kind: "nzb", failure: { type: "api", error } });
        return;
      }
      if (controller.signal.aborted) return;
      clearSource();
      setValues(EMPTY_FORM);
      setNzb(loaded);
      setNzbValues(nzbFormFrom(loaded.inspection));
      setMode("nzb");
      setOpenStep(2);
      setStatus({ phase: "done", kind: "nzb" });
    },
    [begin, clearSource],
  );

  const startManual = React.useCallback(() => {
    parseController.current?.abort();
    clearSource();
    setValues(EMPTY_FORM);
    setStatus({ phase: "idle" });
    setMode("manual");
    setOpenStep(2);
  }, [clearSource]);

  const reset = React.useCallback(() => {
    parseController.current?.abort();
    clearSource();
    setValues(EMPTY_FORM);
    setDraftText("");
    setPriority(false);
    setStatus({ phase: "idle" });
    setMode("none");
    setOpenStep(1);
  }, [clearSource]);

  const value = React.useMemo<GrabState>(
    () => ({
      mode,
      openStep,
      setOpenStep,
      values,
      setValues,
      warnings,
      emptiedFields,
      detected,
      firstBlocks,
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
      loadNzb,
      nzb,
      nzbValues,
      setNzbValues,
      startManual,
      reset,
    }),
    [
      mode, openStep, values, warnings, emptiedFields, detected, firstBlocks, parsedSubject, status,
      rawText, rawKind, draftText, priority, previewUrl, parse, loadNzb, nzb, nzbValues, startManual,
      reset,
    ],
  );
  return <GrabStateContext.Provider value={value}>{children}</GrabStateContext.Provider>;
}
