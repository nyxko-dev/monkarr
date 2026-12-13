"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, Plus, RotateCcw, Save, Trash2 } from "lucide-react";

import { Field } from "@/components/field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { describeProblem } from "@/lib/api/errors";
import { updateSettings } from "@/lib/api/endpoints";
import type { CategorySettings, CategoryTarget, PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildCategoriesUpdate,
  categoriesFormFrom,
  hasCategoryErrors,
  MAX_RULES,
  newRuleKey,
  validateCategories,
  type CategoriesFormValues,
  type RuleFormValues,
} from "@/lib/settings/form";

const TARGETS: readonly CategoryTarget[] = ["sonarr", "radarr", "none"];

/** Forum category pattern shown as an example: a French forum label, i.e. data. */
const FORUM_PATTERN_EXAMPLE = "*Séries*";

interface CategoriesTabProps {
  settings: CategorySettings;
  onSaved(settings: PublicSettings): void;
}

/** Initial rules (R5.1) restored by the "Restore default rules" button. */
const DEFAULT_RULES: CategorySettings["rules"] = [
  { pattern: "*Séries*", target: "sonarr", nzbget_category: null },
  { pattern: "*Films*", target: "radarr", nzbget_category: null },
];

export function CategoriesTab({ settings, onSaved }: CategoriesTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = React.useMemo(() => categoriesFormFrom(settings), [settings]);
  const [values, setValues] = React.useState<CategoriesFormValues>(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  // Saved settings changed (after a save): restart from them (reset state during render).
  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (initial !== seenInitial) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const targetLabels: Record<CategoryTarget, string> = {
    sonarr: "Sonarr",
    radarr: "Radarr",
    none: t("common.categoryNone"),
  };
  const errors = validateCategories(values);
  const problem = failure ? describeProblem(failure.error, i18n) : null;
  const strip = (v: CategoriesFormValues) => JSON.stringify({ ...v, rules: v.rules.map(({ key: _key, ...r }) => r) });
  const dirty = strip(values) !== strip(initial);

  function edit(next: CategoriesFormValues) {
    setValues(next);
    setSaved(false);
  }
  function updateRule(key: string, patch: Partial<RuleFormValues>) {
    edit({ ...values, rules: values.rules.map((r) => (r.key === key ? { ...r, ...patch } : r)) });
  }
  function move(index: number, delta: -1 | 1) {
    const rules = [...values.rules];
    const target = index + delta;
    const a = rules[index];
    const b = rules[target];
    if (!a || !b) return;
    rules[index] = b;
    rules[target] = a;
    edit({ ...values, rules });
  }

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (hasCategoryErrors(errors)) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ categories: buildCategoriesUpdate(values) }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void onSave();
      }}
      noValidate
      aria-label={t("categories.aria")}
      className="flex flex-col gap-6"
    >
      <SettingsPanel>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            id="cat-sonarr"
            label={t("categories.sonarr.label")}
            hint={t("categories.sonarr.hint")}
            error={showErrors && errors.sonarr ? issueMessage(errors.sonarr, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                autoComplete="off"
                spellCheck={false}
                value={values.sonarr}
                onChange={(e) => edit({ ...values, sonarr: e.target.value })}
              />
            )}
          </Field>
          <Field
            id="cat-radarr"
            label={t("categories.radarr.label")}
            error={showErrors && errors.radarr ? issueMessage(errors.radarr, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                autoComplete="off"
                spellCheck={false}
                value={values.radarr}
                onChange={(e) => edit({ ...values, radarr: e.target.value })}
              />
            )}
          </Field>
        </div>
      </SettingsPanel>

      <SettingsPanel>
        <fieldset className="flex flex-col gap-3">
          <legend className="text-base font-semibold">{t("categories.rules.legend")}</legend>
          <p className="text-sm text-muted-foreground">
            {i18n.rich("categories.rules.intro", { code: (text) => <code>{text}</code> })}
          </p>
          {values.rules.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("categories.rules.none")}</p>
          ) : null}
          <ul className="flex flex-col gap-3">
            {values.rules.map((rule, index) => {
              const ruleErrors = showErrors ? errors.rule[rule.key] : undefined;
              const n = index + 1;
              return (
                <li key={rule.key} className="rounded-lg border bg-muted/40 p-3">
                  <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_9rem_minmax(0,14rem)_auto] md:items-start">
                    <Field
                      id={`rule-${rule.key}-pattern`}
                      label={t("categories.rule.pattern", { n })}
                      required
                      error={ruleErrors?.pattern ? issueMessage(ruleErrors.pattern, i18n) : null}
                    >
                      {(props) => (
                        <Input
                          {...props}
                          autoComplete="off"
                          spellCheck={false}
                          placeholder={FORUM_PATTERN_EXAMPLE}
                          value={rule.pattern}
                          onChange={(e) => updateRule(rule.key, { pattern: e.target.value })}
                        />
                      )}
                    </Field>
                    <Field id={`rule-${rule.key}-target`} label={t("categories.rule.target", { n })}>
                      {(props) => (
                        <NativeSelect
                          {...props}
                          value={rule.target}
                          onChange={(e) =>
                            updateRule(rule.key, { target: e.target.value as CategoryTarget })
                          }
                        >
                          {TARGETS.map((target) => (
                            <option key={target} value={target}>
                              {targetLabels[target]}
                            </option>
                          ))}
                        </NativeSelect>
                      )}
                    </Field>
                    <Field
                      id={`rule-${rule.key}-nzbget`}
                      label={t("categories.rule.nzbget", { n })}
                      error={
                        ruleErrors?.nzbgetCategory ? issueMessage(ruleErrors.nzbgetCategory, i18n) : null
                      }
                    >
                      {(props) => (
                        <Input
                          {...props}
                          autoComplete="off"
                          spellCheck={false}
                          placeholder={t("categories.rule.nzbgetPlaceholder")}
                          value={rule.nzbgetCategory}
                          onChange={(e) => updateRule(rule.key, { nzbgetCategory: e.target.value })}
                        />
                      )}
                    </Field>
                    <div className="flex gap-1 md:mt-6">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("categories.rule.up", { n })}
                        disabled={index === 0}
                        onClick={() => move(index, -1)}
                      >
                        <ArrowUp aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("categories.rule.down", { n })}
                        disabled={index === values.rules.length - 1}
                        onClick={() => move(index, 1)}
                      >
                        <ArrowDown aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("categories.rule.delete", { n })}
                        onClick={() => edit({ ...values, rules: values.rules.filter((r) => r.key !== rule.key) })}
                      >
                        <Trash2 aria-hidden="true" />
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
          {showErrors && errors.rules ? (
            <p role="alert" className="text-xs font-medium text-destructive">
              {issueMessage(errors.rules, i18n)}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={values.rules.length >= MAX_RULES}
              onClick={() =>
                edit({
                  ...values,
                  rules: [
                    ...values.rules,
                    { key: newRuleKey(), pattern: "", target: "sonarr", nzbgetCategory: "" },
                  ],
                })
              }
            >
              <Plus aria-hidden="true" />
              {t("categories.add")}
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                edit({
                  ...values,
                  rules: DEFAULT_RULES.map((r) => ({
                    key: newRuleKey(),
                    pattern: r.pattern,
                    target: r.target,
                    nzbgetCategory: r.nzbget_category ?? "",
                  })),
                })
              }
            >
              <RotateCcw aria-hidden="true" />
              {t("categories.restore")}
            </Button>
          </div>
        </fieldset>
      </SettingsPanel>

      {problem ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>
            <p className="font-semibold">{problem.message}</p>
            {problem.details.length > 0 ? (
              <ul className="mt-1 list-disc pl-5">
                {problem.details.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : null}
          </AlertDescription>
        </Alert>
      ) : null}
      <div role="status" aria-live="polite">
        {saved ? (
          <Alert variant="success">
            <AlertDescription>{t("categories.saved")}</AlertDescription>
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
