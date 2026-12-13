"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { GrabForm } from "@/components/grab/grab-form";
import { useGrabState } from "@/components/grab/grab-state-provider";
import { SourceInput } from "@/components/grab/source-input";
import { SourcePanel } from "@/components/grab/source-panel";
import { StepHeading } from "@/components/grab/step-heading";
import { useSearchWindow } from "@/components/grab/use-search-window";
import { createQueueItem } from "@/lib/api/endpoints";
import { useT } from "@/lib/i18n/provider";
import { buildRunRequest } from "@/lib/grab/form";
import type { PasteContent } from "@/lib/grab/paste";

/**
 * "New search" (ADR 0013): the source, the form and the raw source panel. "Launch" creates a
 * queue entry (searched, then sent to NZBGet automatically, without review) and opens the Queue
 * page on it; step 1 is then cleared.
 * Nothing typed here (source text, OCR text, password) is stored anywhere but in React state.
 * Step 1 lives in a provider above this page, so that leaving the page and coming back finds it
 * as it was.
 */
export function GrabPage() {
  const t = useT();
  const router = useRouter();
  const grab = useGrabState();
  const { values, setValues, warnings, parsedSubject, status, rawText, rawKind, previewUrl, parse } = grab;
  const searchWindow = useSearchWindow();
  const [launching, setLaunching] = React.useState(false);
  const [problem, setProblem] = React.useState<{ error: unknown } | null>(null);

  const onContent = React.useCallback(
    (content: PasteContent) => {
      setProblem(null);
      void parse(content);
    },
    [parse],
  );

  async function onSubmit() {
    setLaunching(true);
    setProblem(null);
    try {
      const created = await createQueueItem({ ...buildRunRequest(values), priority: grab.priority });
      // Accepted: the entry holds everything it needs, step 1 starts again from nothing.
      grab.reset();
      router.push(`/queue?item=${created.id}`);
    } catch (error) {
      setProblem({ error });
    } finally {
      setLaunching(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">{t("grab.title")}</h1>
        <p className="max-w-3xl text-sm text-muted-foreground">{t("grab.intro")}</p>
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(20rem,2fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <SourceInput
            status={status}
            text={grab.draftText}
            onTextChange={grab.setDraftText}
            onContent={onContent}
            onRejected={() =>
              grab.setStatus({ phase: "error", kind: "image", failure: { type: "not_image" } })
            }
          />
          <section
            aria-labelledby="form-title"
            data-part="details"
            className="flex flex-col gap-4 rounded-xl border border-primary/50 bg-card p-4 shadow-sm sm:p-5"
          >
            <StepHeading
              id="form-title"
              step={2}
              title={t("grab.searchHeading")}
              intro={t("grab.searchIntro")}
              emphasis
            />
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
            />
          </section>
        </div>
        <SourcePanel rawText={rawText} kind={rawKind} previewUrl={previewUrl} />
      </div>
    </div>
  );
}
