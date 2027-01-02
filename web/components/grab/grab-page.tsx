"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { GrabForm } from "@/components/grab/grab-form";
import { useGrabState } from "@/components/grab/grab-state-provider";
import { GrabStepper, StepPanel, type StepState } from "@/components/grab/grab-stepper";
import { NzbForm } from "@/components/grab/nzb-form";
import { SourceInput } from "@/components/grab/source-input";
import { SourcePanel } from "@/components/grab/source-panel";
import { useSearchWindow } from "@/components/grab/use-search-window";
import { createNzbQueueItem, createQueueItem } from "@/lib/api/endpoints";
import type { QueueItem } from "@/lib/api/types";
import { useT } from "@/lib/i18n/provider";
import { buildRunRequest } from "@/lib/grab/form";
import { buildNzbRequest } from "@/lib/grab/nzb";
import type { PasteContent } from "@/lib/grab/paste";

/**
 * "New download" (ADRs 0013, 0018): a stepper ① Source › ② Details, one step shown at a time.
 * Reading a source (screenshot, forum text, NZBLNK, NZB file) or choosing to type the fields
 * moves to ② (① then shows a check and a one-line summary), whose fields depend on the source: the search
 * fields, those to fix or check first, or only what an NZB file needs. "Add to queue" creates the
 * queue entry and opens the Queue page on it; everything is then cleared.
 * Nothing typed here (source text, OCR text, password, NZB) is stored anywhere but in React
 * state, kept above this page so that leaving it and coming back finds it as it was.
 */
export function GrabPage() {
  const t = useT();
  const router = useRouter();
  const grab = useGrabState();
  const { mode, values, setValues, warnings, parsedSubject, status, rawText, rawKind, previewUrl, parse } = grab;
  const searchWindow = useSearchWindow();
  const [launching, setLaunching] = React.useState(false);
  const [problem, setProblem] = React.useState<{ error: unknown } | null>(null);

  const onContent = React.useCallback(
    (content: PasteContent) => {
      setProblem(null);
      void parse(content, searchWindow.post_time_utc);
    },
    [parse, searchWindow.post_time_utc],
  );
  const { loadNzb, startManual } = grab;
  const onNzbFile = React.useCallback(
    (file: File) => {
      setProblem(null);
      void loadNzb(file);
    },
    [loadNzb],
  );

  async function onSubmit() {
    setLaunching(true);
    setProblem(null);
    try {
      let created: QueueItem;
      if (mode === "nzb" && grab.nzb && grab.nzbValues) {
        created = await createNzbQueueItem(buildNzbRequest(grab.nzbValues, grab.nzb, grab.priority));
      } else {
        created = await createQueueItem({ ...buildRunRequest(values, searchWindow.post_time_utc), priority: grab.priority });
      }
      // Accepted: the entry holds everything it needs, the page starts again from nothing.
      grab.reset();
      router.push(`/queue?item=${created.id}`);
    } catch (error) {
      setProblem({ error });
    } finally {
      setLaunching(false);
    }
  }

  const sourceSummary =
    mode === "nzb"
      ? t("grab.summary.nzb", { name: grab.nzb?.filename ?? t("grab.summary.noName") })
      : mode === "manual"
        ? t("grab.summary.manual")
        : mode === "search"
          ? rawKind === "image"
            ? t("grab.summary.image", { count: grab.detected.length })
            : t("grab.summary.text", { count: grab.detected.length })
          : null;
  const detailsName = mode === "nzb" ? (grab.nzbValues?.title ?? "") : values.subject;
  const detailsSummary =
    mode === "none" ? t("grab.summary.waiting") : detailsName !== "" ? detailsName : null;
  const current = grab.openStep === 2 && mode !== "none" ? 2 : 1;
  const sourceState: StepState = current === 1 ? "current" : "done";
  const detailsState: StepState = current === 2 ? "current" : mode === "none" ? "disabled" : "upcoming";
  const detailsTitle = mode === "nzb" ? t("grab.nzbHeading") : t("grab.searchHeading");
  const panelNzb = mode === "nzb" && grab.nzb ? { filename: grab.nzb.filename, summary: grab.nzb.inspection.summary } : null;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">{t("grab.title")}</h1>
        <p className="max-w-3xl text-sm text-muted-foreground">{t("grab.intro")}</p>
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(20rem,2fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <GrabStepper
            items={[
              {
                id: "source",
                title: t("source.title"),
                summary: sourceSummary,
                state: sourceState,
                onSelect: () => grab.setOpenStep(1),
              },
              {
                id: "details",
                title: detailsTitle,
                summary: detailsSummary,
                state: detailsState,
                onSelect: mode === "none" ? null : () => grab.setOpenStep(2),
              },
            ]}
          />
          <StepPanel id="source" title={t("source.title")} intro={t("source.intro")} shown={current === 1} tone="muted">
            <SourceInput
              status={status}
              text={grab.draftText}
              onTextChange={grab.setDraftText}
              onContent={onContent}
              onNzbFile={onNzbFile}
              onRejected={() =>
                grab.setStatus({ phase: "error", kind: "image", failure: { type: "not_supported" } })
              }
              onManual={() => {
                setProblem(null);
                startManual();
              }}
            />
          </StepPanel>
          <StepPanel
            id="details"
            title={detailsTitle}
            intro={mode === "nzb" ? t("grab.nzbIntro") : t("grab.searchIntro")}
            shown={current === 2}
            tone="card"
          >
            {mode === "nzb" && grab.nzb && grab.nzbValues ? (
              <NzbForm
                inspection={grab.nzb.inspection}
                values={grab.nzbValues}
                onChange={grab.setNzbValues}
                launching={launching}
                priority={grab.priority}
                onPriorityChange={grab.setPriority}
                problem={problem}
                onSubmit={() => void onSubmit()}
              />
            ) : mode === "search" || mode === "manual" ? (
              <GrabForm
                values={values}
                onChange={setValues}
                warnings={warnings}
                fromScreenshot={rawKind === "image"}
                parsedSubject={parsedSubject}
                launching={launching}
                blocked={status.phase === "parsing"}
                priority={grab.priority}
                onPriorityChange={grab.setPriority}
                problem={problem}
                searchWindow={searchWindow}
                onSubmit={() => void onSubmit()}
                layout={mode === "search" ? { first: grab.firstBlocks, detected: grab.detected } : null}
                emptiedFields={grab.emptiedFields}
              />
            ) : null}
          </StepPanel>
        </div>
        <SourcePanel rawText={rawText} kind={rawKind} previewUrl={previewUrl} nzb={panelNzb} />
      </div>
    </div>
  );
}
