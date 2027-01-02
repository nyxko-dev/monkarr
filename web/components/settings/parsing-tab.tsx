"use client";

import * as React from "react";
import { RotateCcw, Save } from "lucide-react";

import { AliasListEditor } from "@/components/settings/alias-list-editor";
import { ExclusionListEditor } from "@/components/settings/exclusion-list-editor";
import { ParsingTestBox } from "@/components/settings/parsing-test-box";
import { ProblemAlert } from "@/components/problem-alert";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SETTINGS_PANEL } from "@/components/settings/settings-panel";
import { cn } from "@/lib/utils";
import { updateSettings } from "@/lib/api/endpoints";
import type { ExclusionSettings, LabelFieldName, LabelSettings, PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { issueMessage } from "@/lib/issue-messages";
import {
  aliasItemsFrom,
  buildExclusions,
  buildLabels,
  DEFAULT_LABELS,
  exclusionsFormFrom,
  fieldListId,
  fieldsFormFrom,
  hasParsingErrors,
  LABEL_FIELDS,
  MAX_ALIASES_PER_FIELD,
  MAX_IGNORED_LABELS,
  newParsingKey,
  parsingFormFrom,
  parsingSnapshot,
  REQUIRED_LABEL_FIELDS,
  validateParsing,
  type AliasItem,
  type ParsingFormValues,
} from "@/lib/settings/parsing";

const FIELD_NAMES: Record<LabelFieldName, PlainMessageKey> = {
  release: "parsing.field.release",
  subject: "parsing.field.subject",
  category: "parsing.field.category",
  languages: "parsing.field.languages",
  poster: "parsing.field.poster",
  post_age: "parsing.field.post_age",
  post_date: "parsing.field.post_date",
  groups: "parsing.field.groups",
  password: "parsing.field.password",
};

interface ParsingTabProps {
  labels: LabelSettings;
  exclusions: ExclusionSettings;
  onSaved(settings: PublicSettings): void;
}

const newAlias = (): AliasItem => ({ key: newParsingKey(), text: "" });

/** Settings > Parsing / Analyse: forum labels (ADR 0017), exclusions (ADR 0016) and a test box. */
export function ParsingTab({ labels, exclusions, onSaved }: ParsingTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const savedKey = JSON.stringify({ labels, exclusions });
  const [values, setValues] = React.useState<ParsingFormValues>(() => parsingFormFrom(labels, exclusions));
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  // The saved settings changed (after a save): restart from them (reset state during render).
  const [seenKey, setSeenKey] = React.useState(savedKey);
  if (savedKey !== seenKey) {
    setSeenKey(savedKey);
    setValues(parsingFormFrom(labels, exclusions));
  }

  const errors = validateParsing(values);
  const savedSnapshot = React.useMemo(
    () => parsingSnapshot(parsingFormFrom(labels, exclusions)),
    [labels, exclusions],
  );
  const dirty = parsingSnapshot(values) !== savedSnapshot;

  function edit(next: ParsingFormValues) {
    setValues(next);
    setSaved(false);
  }

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (hasParsingErrors(errors)) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ labels: buildLabels(values), exclusions: buildExclusions(values) }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  function prepareTest() {
    if (hasParsingErrors(errors)) {
      setShowErrors(true);
      return null;
    }
    return { labels: buildLabels(values), exclusions: buildExclusions(values) };
  }

  const listError = (id: string) => (showErrors && errors.lists[id] ? issueMessage(errors.lists[id], i18n) : null);
  const itemErrors = (items: AliasItem[]): Record<string, string> =>
    Object.fromEntries(
      items.flatMap((item) => {
        const issue = showErrors ? errors.items[item.key] : undefined;
        return issue ? [[item.key, issueMessage(issue, i18n)]] : [];
      }),
    );

  return (
    <form
      noValidate
      aria-label={t("parsing.form.aria")}
      className="flex flex-col gap-8"
      onSubmit={(event) => {
        event.preventDefault();
        void onSave();
      }}
    >
      <p className="text-sm text-muted-foreground">{t("parsing.intro")}</p>

      <section className={SETTINGS_PANEL} aria-labelledby="parsing-labels-title">
        <h2 id="parsing-labels-title" className="text-base font-semibold">
          {t("parsing.labels.legend")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("parsing.labels.intro")}</p>
        <div className="grid gap-4 md:grid-cols-2">
          {LABEL_FIELDS.map((name) => {
            const field = t(FIELD_NAMES[name]);
            const required = REQUIRED_LABEL_FIELDS.has(name);
            const items = values.fields[name];
            return (
              <fieldset key={name} className="flex flex-col gap-2 rounded-lg border bg-muted/40 p-3">
                <legend className="px-1 text-sm font-medium">
                  {field}
                  {required ? (
                    <>
                      <span aria-hidden="true" className="text-destructive">
                        {" *"}
                      </span>
                      <span className="sr-only"> ({t("parsing.required")})</span>
                    </>
                  ) : null}
                </legend>
                {name === "password" ? (
                  <p className="text-xs text-muted-foreground">{t("parsing.passwordNote")}</p>
                ) : null}
                <AliasListEditor
                  id={`label-${name}`}
                  items={items}
                  onChange={(next) => edit({ ...values, fields: { ...values.fields, [name]: next } })}
                  rowLabel={(n) => t("parsing.alias.aria", { field, n })}
                  removeLabel={(n) => t("parsing.alias.remove", { field, n })}
                  addLabel={t("parsing.alias.add", { field })}
                  addText={t("parsing.alias.addShort")}
                  emptyText={required ? null : t("parsing.alias.none")}
                  max={MAX_ALIASES_PER_FIELD}
                  itemErrors={itemErrors(items)}
                  listError={listError(fieldListId(name))}
                  newItem={newAlias}
                  moveLabels={{
                    up: (n) => t("parsing.alias.up", { field, n }),
                    down: (n) => t("parsing.alias.down", { field, n }),
                  }}
                  hint={t("parsing.alias.priority")}
                />
              </fieldset>
            );
          })}
        </div>
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => edit({ ...values, fields: fieldsFormFrom(DEFAULT_LABELS) })}
          >
            <RotateCcw aria-hidden="true" />
            {t("parsing.labels.reset")}
          </Button>
        </div>
      </section>

      <section className={cn(SETTINGS_PANEL, "gap-3")} aria-labelledby="parsing-ignored-title">
        <h2 id="parsing-ignored-title" className="text-base font-semibold">
          {t("parsing.ignored.legend")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("parsing.ignored.intro")}</p>
        <AliasListEditor
          id="label-ignored"
          items={values.ignored}
          onChange={(next) => edit({ ...values, ignored: next })}
          rowLabel={(n) => t("parsing.ignored.aria", { n })}
          removeLabel={(n) => t("parsing.ignored.remove", { n })}
          addLabel={t("parsing.ignored.add")}
          addText={t("parsing.ignored.add")}
          emptyText={t("parsing.ignored.none")}
          max={MAX_IGNORED_LABELS}
          itemErrors={itemErrors(values.ignored)}
          listError={listError("ignored")}
          newItem={newAlias}
        />
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => edit({ ...values, ignored: aliasItemsFrom(DEFAULT_LABELS.ignored) })}
          >
            <RotateCcw aria-hidden="true" />
            {t("parsing.ignored.reset")}
          </Button>
        </div>
      </section>

      <section className={cn(SETTINGS_PANEL, "gap-3")} aria-labelledby="parsing-exclusions-title">
        <h2 id="parsing-exclusions-title" className="text-base font-semibold">
          {t("parsing.exclusions.legend")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("parsing.exclusions.intro")}</p>
        <ExclusionListEditor
          items={values.exclusions}
          onChange={(next) => edit({ ...values, exclusions: next })}
          errors={errors}
          showErrors={showErrors}
        />
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => edit({ ...values, exclusions: exclusionsFormFrom({ entries: [] }) })}
          >
            <RotateCcw aria-hidden="true" />
            {t("parsing.exclusions.reset")}
          </Button>
        </div>
      </section>

      <ParsingTestBox prepare={prepareTest} />

      {failure ? <ProblemAlert error={failure.error} /> : null}
      <div role="status" aria-live="polite">
        {saved ? (
          <Alert variant="success">
            <AlertDescription>{t("parsing.saved")}</AlertDescription>
          </Alert>
        ) : null}
      </div>
      <div>
        <Button type="submit" disabled={busy || !dirty}>
          <Save aria-hidden="true" />
          {busy ? t("common.saving") : t("common.save")}
        </Button>
      </div>
    </form>
  );
}
