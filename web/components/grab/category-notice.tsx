"use client";

import { TriangleAlert } from "lucide-react";

import { useT } from "@/lib/i18n/provider";

/**
 * Small notice under the destination of step 2 when the source gave no category (ADR 0018):
 * the user is asked to choose it. Its id is appended to the select's `aria-describedby`.
 */
export function CategoryNotice({ id }: { id: string }) {
  const t = useT();
  return (
    <div
      id={id}
      data-testid="category-notice"
      className="flex items-start gap-2 rounded-md border border-warning/60 bg-warning/10 px-3 py-2 text-sm"
    >
      <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
      <p>
        <span className="font-semibold">{t("grab.form.categoryUnknown.title")}</span>{" "}
        <span className="text-muted-foreground">{t("grab.form.categoryUnknown.text")}</span>
      </p>
    </div>
  );
}
