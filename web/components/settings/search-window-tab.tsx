"use client";

import * as React from "react";
import { RotateCcw, Save } from "lucide-react";

import { Field } from "@/components/field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { updateSettings } from "@/lib/api/endpoints";
import { describeProblem } from "@/lib/api/errors";
import type { PublicSettings, SearchWindowSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildSearchWindowUpdate,
  DEFAULT_SEARCH_WINDOW,
  hasSearchWindowErrors,
  MAX_OVERVIEW_RETRIES,
  MAX_OVERVIEW_TIMEOUT,
  MAX_WINDOW_HOURS,
  MIN_OVERVIEW_RETRIES,
  MIN_OVERVIEW_TIMEOUT,
  MIN_HOURS_BACK,
  MIN_HOURS_FORWARD,
  parseHours,
  searchWindowFormFrom,
  validateSearchWindow,
  type SearchWindowField,
  type SearchWindowFormValues,
} from "@/lib/settings/form";

interface SearchWindowTabProps {
  settings: SearchWindowSettings;
  onSaved(settings: PublicSettings): void;
}

const GROUPS = [
  {
    kind: "timestamp",
    back: "timestamp_hours_back",
    forward: "timestamp_hours_forward",
  },
  { kind: "day", back: "day_hours_back", forward: "day_hours_forward" },
] as const;

export function SearchWindowTab({ settings, onSaved }: SearchWindowTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = React.useMemo(() => searchWindowFormFrom(settings), [settings]);
  const [values, setValues] = React.useState<SearchWindowFormValues>(initial);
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

  const errors = validateSearchWindow(values);
  const problem = failure ? describeProblem(failure.error, i18n) : null;
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);

  function edit(next: SearchWindowFormValues) {
    setValues(next);
    setSaved(false);
  }
  // Hours shown in the range explanation: the typed value when valid, else the saved one.
  const shownHours = (field: SearchWindowField) => parseHours(values[field]) ?? settings[field];

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (hasSearchWindowErrors(errors)) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ search_window: buildSearchWindowUpdate(values, settings) }));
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
      aria-label={t("searchWindow.aria")}
      className="flex flex-col gap-6"
    >
      <p className="text-sm text-muted-foreground">{t("searchWindow.intro")}</p>
      {GROUPS.map((group) => {
        const range = { back: shownHours(group.back), forward: shownHours(group.forward) };
        return (
          <SettingsPanel key={group.kind}>
            <fieldset className="flex flex-col gap-3">
              <legend className="text-base font-semibold">
                {group.kind === "timestamp"
                  ? t("searchWindow.timestamp.legend")
                  : t("searchWindow.day.legend")}
              </legend>
              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  id={`sw-${group.back}`}
                  label={t("searchWindow.back.label")}
                  hint={t("searchWindow.back.hint")}
                  error={showErrors && errors[group.back] ? issueMessage(errors[group.back]!, i18n) : null}
                >
                  {(props) => (
                    <Input
                      {...props}
                      type="number"
                      inputMode="numeric"
                      min={MIN_HOURS_BACK}
                      max={MAX_WINDOW_HOURS}
                      step={1}
                      value={values[group.back]}
                      onChange={(e) => edit({ ...values, [group.back]: e.target.value })}
                    />
                  )}
                </Field>
                <Field
                  id={`sw-${group.forward}`}
                  label={t("searchWindow.forward.label")}
                  hint={t("searchWindow.forward.hint")}
                  error={
                    showErrors && errors[group.forward]
                      ? issueMessage(errors[group.forward]!, i18n)
                      : null
                  }
                >
                  {(props) => (
                    <Input
                      {...props}
                      type="number"
                      inputMode="numeric"
                      min={MIN_HOURS_FORWARD}
                      max={MAX_WINDOW_HOURS}
                      step={1}
                      value={values[group.forward]}
                      onChange={(e) => edit({ ...values, [group.forward]: e.target.value })}
                    />
                  )}
                </Field>
              </div>
              <p className="text-sm text-muted-foreground">
                {group.kind === "timestamp"
                  ? t("searchWindow.timestamp.range", range)
                  : t("searchWindow.day.range", range)}
              </p>
            </fieldset>
          </SettingsPanel>
        );
      })}
      <SettingsPanel>
        <fieldset className="flex flex-col gap-3">
          <legend className="text-base font-semibold">{t("searchWindow.overview.legend")}</legend>
          <p className="text-sm text-muted-foreground">{t("searchWindow.overview.intro")}</p>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              id="sw-overview_timeout"
              label={t("searchWindow.overview.timeout.label")}
              hint={t("searchWindow.overview.timeout.hint")}
              error={
                showErrors && errors.overview_timeout
                  ? issueMessage(errors.overview_timeout, i18n)
                  : null
              }
            >
              {(props) => (
                <Input
                  {...props}
                  type="number"
                  inputMode="numeric"
                  min={MIN_OVERVIEW_TIMEOUT}
                  max={MAX_OVERVIEW_TIMEOUT}
                  step={1}
                  value={values.overview_timeout}
                  onChange={(e) => edit({ ...values, overview_timeout: e.target.value })}
                />
              )}
            </Field>
            <Field
              id="sw-overview_retries"
              label={t("searchWindow.overview.retries.label")}
              hint={t("searchWindow.overview.retries.hint")}
              error={
                showErrors && errors.overview_retries
                  ? issueMessage(errors.overview_retries, i18n)
                  : null
              }
            >
              {(props) => (
                <Input
                  {...props}
                  type="number"
                  inputMode="numeric"
                  min={MIN_OVERVIEW_RETRIES}
                  max={MAX_OVERVIEW_RETRIES}
                  step={1}
                  value={values.overview_retries}
                  onChange={(e) => edit({ ...values, overview_retries: e.target.value })}
                />
              )}
            </Field>
          </div>
        </fieldset>
      </SettingsPanel>
      <SettingsPanel>
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-3">
            <Checkbox
              id="sw-post_time_utc"
              checked={values.post_time_utc}
              onCheckedChange={(checked) => edit({ ...values, post_time_utc: checked === true })}
              aria-describedby="sw-post_time_utc-hint"
            />
            <Label htmlFor="sw-post_time_utc">{t("searchWindow.postTimeUtc.label")}</Label>
          </div>
          <p id="sw-post_time_utc-hint" className="text-xs text-muted-foreground">
            {t("searchWindow.postTimeUtc.hint")}
          </p>
        </div>
      </SettingsPanel>
      <div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => edit(searchWindowFormFrom(DEFAULT_SEARCH_WINDOW))}
        >
          <RotateCcw aria-hidden="true" />
          {t("searchWindow.restore")}
        </Button>
      </div>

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
            <AlertDescription>{t("searchWindow.saved")}</AlertDescription>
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
