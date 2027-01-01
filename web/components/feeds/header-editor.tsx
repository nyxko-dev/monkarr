"use client";

import { Plus, Trash2, Undo2 } from "lucide-react";

import { Field } from "@/components/field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import { newHeaderRow, type FeedErrors, type HeaderRow } from "@/lib/rss/form";

interface HeaderEditorProps {
  rows: HeaderRow[];
  onChange(rows: HeaderRow[]): void;
  errors: FeedErrors | null;
}

/**
 * Custom request headers. A stored value is write-only like a secret: the row shows
 * "••••• configured"; leaving the input empty keeps it, typing replaces it, "Remove" deletes it.
 */
export function HeaderEditor({ rows, onChange, errors }: HeaderEditorProps) {
  const i18n = useI18n();
  const { t } = i18n;

  function update(key: string, patch: Partial<HeaderRow>) {
    onChange(rows.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="text-base font-semibold">{t("feeds.headers.legend")}</legend>
      <p className="text-sm text-muted-foreground">{t("feeds.headers.intro")}</p>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">{t("feeds.headers.none")}</p> : null}
      <ul className="flex flex-col gap-3">
        {rows.map((row, index) => {
          const issues = errors?.headers[row.key];
          const position = index + 1;
          return (
            <li key={row.key} data-removed={row.removed || undefined} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto] sm:items-start">
              {row.stored ? (
                <div className="flex flex-col gap-1.5">
                  <span className="text-sm font-medium">{t("feeds.headers.name")}</span>
                  <span className="flex h-10 items-center font-mono text-sm break-all">{row.name}</span>
                </div>
              ) : (
                <Field
                  id={`header-name-${row.key}`}
                  label={t("feeds.headers.name")}
                  error={issues?.name ? issueMessage(issues.name, i18n) : null}
                >
                  {(props) => (
                    <Input
                      {...props}
                      name={`header-name-${position}`}
                      className="font-mono"
                      autoComplete="off"
                      spellCheck={false}
                      value={row.name}
                      onChange={(e) => update(row.key, { name: e.target.value })}
                    />
                  )}
                </Field>
              )}
              <Field
                id={`header-value-${row.key}`}
                label={t("feeds.headers.value")}
                hint={
                  row.removed
                    ? t("feeds.headers.hintRemove")
                    : row.stored
                      ? row.value === ""
                        ? t("feeds.headers.hintKeep")
                        : t("feeds.headers.hintReplace")
                      : null
                }
                error={issues?.value ? issueMessage(issues.value, i18n) : null}
              >
                {(props) => (
                  <div className="flex items-center gap-2">
                    <Input
                      {...props}
                      name={`header-value-${position}`}
                      type="password"
                      className="font-mono"
                      autoComplete="new-password"
                      spellCheck={false}
                      disabled={row.removed}
                      placeholder={row.stored && !row.removed ? t("secret.configured") : ""}
                      value={row.value}
                      onChange={(e) => update(row.key, { value: e.target.value })}
                    />
                    {row.stored && !row.removed && row.value === "" ? (
                      <span className="rounded-md border border-success/50 bg-success/10 px-2 py-1 text-xs whitespace-nowrap text-success">
                        {t("secret.configured")}
                      </span>
                    ) : null}
                  </div>
                )}
              </Field>
              <div className="sm:pt-[1.625rem]">
                {row.stored && row.removed ? (
                  <Button variant="outline" size="sm" onClick={() => update(row.key, { removed: false })}>
                    <Undo2 aria-hidden="true" />
                    {t("secret.cancelClear")}
                  </Button>
                ) : (
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={t("feeds.headers.removeAria", { name: row.name || String(position) })}
                    onClick={() =>
                      row.stored
                        ? update(row.key, { removed: true, value: "" })
                        : onChange(rows.filter((other) => other.key !== row.key))
                    }
                  >
                    <Trash2 aria-hidden="true" />
                    {t("feeds.headers.remove")}
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {errors?.headerCount ? (
        <p role="alert" className="text-sm text-destructive">
          {issueMessage(errors.headerCount, i18n)}
        </p>
      ) : null}
      <div>
        <Button variant="outline" size="sm" onClick={() => onChange([...rows, newHeaderRow()])}>
          <Plus aria-hidden="true" />
          {t("feeds.headers.add")}
        </Button>
      </div>
    </fieldset>
  );
}
