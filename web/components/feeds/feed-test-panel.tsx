"use client";

import { CircleCheck, CircleX, Loader, TriangleAlert } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ProblemAlert } from "@/components/problem-alert";
import { SETTINGS_ASIDE } from "@/components/settings/settings-panel";
import { formatBytes, formatLocalDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { describeFeedFailure } from "@/lib/rss/errors";
import type { FeedTestItem, FeedTestResult, MappingField } from "@/lib/api/types";
import { isRequiredField, MAPPING_FIELDS, MAPPING_LABEL_KEYS } from "@/lib/rss/mapping";

export type FeedTestState =
  | { phase: "idle" }
  | { phase: "running" }
  | { phase: "done"; result: FeedTestResult }
  | { phase: "failed"; error: unknown };

/** Outcome of "Test / validate feed": request state, HTTP status, item count and a preview of the first items. */
export function FeedTestPanel({ state, onShowMapping }: { state: FeedTestState; onShowMapping(): void }) {
  const i18n = useI18n();
  const { t, locale } = i18n;

  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-3" data-testid="feed-test">
      {state.phase === "running" ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader aria-hidden="true" className="size-4 animate-spin" />
          {t("feeds.test.running")}
        </p>
      ) : null}
      {state.phase === "failed" ? <ProblemAlert error={state.error} /> : null}
      {state.phase === "done" ? (
        <>
          <Alert variant={state.result.ok ? "success" : "destructive"} role={state.result.ok ? "status" : "alert"}>
            <AlertDescription className="flex items-start gap-2">
              {state.result.ok ? (
                <CircleCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              ) : (
                <CircleX aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              )}
              <span>
                <span className="font-semibold">
                  {state.result.ok ? t("feeds.test.ok") : describeFeedFailure(state.result.error_code, state.result.message, i18n)}
                </span>
                <span className="block text-xs">
                  {state.result.http_status !== null
                    ? t("feeds.test.httpStatus", { status: String(state.result.http_status) })
                    : t("feeds.test.noHttpStatus")}
                  {" · "}
                  {t("feeds.test.itemCount", { count: state.result.item_count })}
                  {state.result.byparr_used ? ` · ${t("feeds.test.byparrUsed")}` : ""}
                </span>
              </span>
            </AlertDescription>
          </Alert>
          {state.result.available_sources.length > 0 ? (
            <p className="text-sm text-muted-foreground" data-testid="feed-test-suggestions">
              {t("feeds.test.useSuggestionsHint", { count: state.result.available_sources.length })}{" "}
              <Button variant="link" className="h-auto p-0" onClick={onShowMapping}>
                {t("feeds.test.useSuggestions")}
              </Button>
            </p>
          ) : null}
          <MissingSummary items={state.result.items} />
          {state.result.items.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border bg-card">
              <table className="w-full min-w-[40rem] text-left text-sm">
                <caption className="sr-only">{t("feeds.test.tableCaption")}</caption>
                <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.release")}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.filename")}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.groups")}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.password")}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.date")}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.col.category")}</th>
                  </tr>
                </thead>
                <tbody>
                  {state.result.items.map((item, index) => (
                    <tr key={`${item.filename}-${index}`} className="border-b align-top">
                      <td className="px-3 py-2 font-mono break-words">{item.release_name}</td>
                      <td className="px-3 py-2 font-mono text-xs break-all">{item.filename}</td>
                      <td className="px-3 py-2 font-mono text-xs break-all">{item.groups.join(", ")}</td>
                      <td className="px-3 py-2">
                        {item.password_set ? t("feeds.test.passwordYes") : t("feeds.test.passwordNo")}
                      </td>
                      <td className="px-3 py-2 text-xs">
                        {item.pub_date ? (
                          <time dateTime={item.pub_date}>{formatLocalDateTime(item.pub_date, locale) ?? item.pub_date}</time>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="px-3 py-2">{item.category_label ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function MissingSummary({ items }: { items: FeedTestItem[] }) {
  const { t } = useI18n();
  const count = items.filter((item) => item.missing.length > 0).length;
  if (count === 0) return null;
  return (
    <Alert variant="destructive" role="alert" data-testid="feed-test-missing-summary">
      <AlertDescription className="flex items-start gap-2">
        <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>{t("feeds.test.missingSummary", { count, total: items.length })}</span>
      </AlertDescription>
    </Alert>
  );
}

const PREVIEW_ITEMS = 5;

/**
 * Mapping preview: one row per field (required mark, source that matched on the first item) and
 * the value found for the first items. A missing required value is flagged with an icon and text;
 * the password is only ever set / not set.
 */
export function MappingPreview({ items }: { items: FeedTestItem[] }) {
  const { t, locale } = useI18n();
  const shown = items.slice(0, PREVIEW_ITEMS);
  const first = shown[0];
  if (!first) return null;

  function valueText(item: FeedTestItem, field: MappingField): string | null {
    const value = item.fields[field];
    if (field === "password") return value === true ? t("feeds.test.passwordSet") : t("feeds.test.passwordNotSet");
    if (Array.isArray(value)) return value.length > 0 ? value.join(", ") : null;
    if (typeof value === "number") return formatBytes(value, locale);
    if (typeof value === "string" && value !== "") return value;
    return null;
  }

  return (
    <section className={SETTINGS_ASIDE} data-testid="feed-test-preview">
      <h3 className="text-sm font-semibold">{t("feeds.test.preview.title")}</h3>
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full min-w-[40rem] text-left text-sm">
          <caption className="sr-only">{t("feeds.test.preview.caption")}</caption>
          <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.preview.field")}</th>
              <th scope="col" className="px-3 py-2 font-medium">{t("feeds.test.preview.source")}</th>
              {shown.map((item, index) => {
                const name = item.release_name || t("feeds.test.itemFallback", { n: index + 1 });
                return (
                  <th key={index} scope="col" title={name} className="max-w-64 truncate px-3 py-2 font-mono font-medium">
                    {name}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {MAPPING_FIELDS.map((field) => {
              const source = first.matched[field] ?? null;
              return (
                <tr key={field} data-field={field} className="border-b align-top">
                  <th scope="row" className="px-3 py-2 font-medium whitespace-nowrap">
                    {t(MAPPING_LABEL_KEYS[field])}
                    {isRequiredField(field) ? (
                      <>
                        <span aria-hidden="true" className="text-destructive"> *</span>
                        <span className="sr-only"> ({t("feeds.mapping.requiredMark")})</span>
                      </>
                    ) : null}
                  </th>
                  <td
                    data-cell="source"
                    title={source ?? t("feeds.test.preview.noSource")}
                    className="max-w-64 truncate px-3 py-2 font-mono text-xs"
                  >
                    {source ?? "—"}
                  </td>
                  {shown.map((item, index) => {
                    const missing = item.missing.includes(field);
                    const text = valueText(item, field);
                    return (
                      <td
                        key={index}
                        data-cell="value"
                        data-missing={missing || undefined}
                        title={text ?? undefined}
                        className="max-w-64 truncate px-3 py-2 font-mono text-xs"
                      >
                        {missing ? (
                          <span className="inline-flex items-center gap-1 font-sans font-medium text-destructive">
                            <TriangleAlert aria-hidden="true" className="size-3.5 shrink-0" />
                            {t("feeds.test.missingBadge")}
                          </span>
                        ) : (
                          (text ?? "—")
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
