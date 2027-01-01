"use client";

import * as React from "react";
import { PlugZap, Save } from "lucide-react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { testByparr, updateSettings } from "@/lib/api/endpoints";
import { describeDiagnostic } from "@/lib/api/errors";
import type { ByparrSettings, ConnectionTestResult, PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  BYPARR_REPO_URL,
  buildByparrUpdate,
  byparrFormFrom,
  MAX_BYPARR_TIMEOUT_SECONDS,
  MIN_BYPARR_TIMEOUT_SECONDS,
  validateByparrSettings,
  type ByparrFormValues,
} from "@/lib/settings/byparr";

interface ByparrTabProps {
  settings: ByparrSettings;
  onSaved(settings: PublicSettings): void;
}

/** Settings > Byparr: the URL of the Byparr instance; each feed then chooses to use it or not. */
export function ByparrTab({ settings, onSaved }: ByparrTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = React.useMemo(() => byparrFormFrom(settings), [settings]);
  const [values, setValues] = React.useState<ByparrFormValues>(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState<"save" | "test" | null>(null);
  const [result, setResult] = React.useState<ConnectionTestResult | null>(null);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (JSON.stringify(initial) !== JSON.stringify(seenInitial)) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const errors = validateByparrSettings(values);
  const dirty = values.url.trim() !== initial.url || values.timeoutSeconds.trim() !== initial.timeoutSeconds;

  /** Saves the typed URL; false when it is invalid or the save failed. */
  async function save(): Promise<boolean> {
    setShowErrors(true);
    setFailure(null);
    setResult(null);
    if (Object.keys(errors).length > 0) return false;
    setBusy("save");
    try {
      onSaved(await updateSettings({ byparr: buildByparrUpdate(values, settings) }));
      setSaved(true);
      return true;
    } catch (error) {
      setFailure({ error });
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function onTest() {
    // The server tests the SAVED URL: unsaved changes are saved first.
    if (dirty && !(await save())) return;
    setBusy("test");
    setResult(null);
    setFailure(null);
    try {
      setResult(await testByparr());
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted-foreground">
        {i18n.rich("byparrSettings.intro", {
          repo: (text) => (
            <a
              href={BYPARR_REPO_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-4"
            >
              {text}
            </a>
          ),
        })}
      </p>
      <form
        noValidate
        aria-label={t("byparrSettings.form.aria")}
        className="flex max-w-xl flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <SettingsPanel>
          <Field
            id="byparr-url"
            label={t("byparrSettings.url.label")}
            hint={t("byparrSettings.url.hint")}
            error={showErrors && errors.url ? issueMessage(errors.url, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                className="font-mono"
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                value={values.url}
                onChange={(e) => {
                  setValues((current) => ({ ...current, url: e.target.value }));
                  setSaved(false);
                  setResult(null);
                }}
              />
            )}
          </Field>
          <Field
            id="byparr-timeout"
            label={t("byparrSettings.timeout.label")}
            hint={t("byparrSettings.timeout.hint", { min: MIN_BYPARR_TIMEOUT_SECONDS, max: MAX_BYPARR_TIMEOUT_SECONDS })}
            error={showErrors && errors.timeoutSeconds ? issueMessage(errors.timeoutSeconds, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                className="max-w-32"
                inputMode="numeric"
                autoComplete="off"
                value={values.timeoutSeconds}
                onChange={(e) => {
                  setValues((current) => ({ ...current, timeoutSeconds: e.target.value }));
                  setSaved(false);
                  setResult(null);
                }}
              />
            )}
          </Field>
        </SettingsPanel>
        {failure ? <ProblemAlert error={failure.error} /> : null}
        <div role="status" aria-live="polite" className="flex flex-col gap-3">
          {saved ? (
            <Alert variant="success">
              <AlertDescription>{t("byparrSettings.saved")}</AlertDescription>
            </Alert>
          ) : null}
          {result ? (
            <Alert variant={result.ok ? "success" : "destructive"}>
              <AlertDescription>
                <p className="font-semibold">{describeDiagnostic(result.diagnostic_code, i18n)}</p>
                {result.ok && result.version ? (
                  <p>{t("provider.version", { version: result.version })}</p>
                ) : null}
                <p className="text-xs text-muted-foreground">
                  {t("provider.code", { code: result.diagnostic_code })}
                </p>
              </AlertDescription>
            </Alert>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={busy !== null || !dirty}>
            <Save aria-hidden="true" />
            {busy === "save" ? t("common.saving") : t("common.save")}
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => void onTest()}
            disabled={busy !== null}
          >
            <PlugZap aria-hidden="true" />
            {busy === "test"
              ? t("provider.testing")
              : dirty
                ? t("provider.saveAndTest")
                : t("provider.test")}
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">
          {i18n.rich(dirty ? "provider.testNoteDirty" : "provider.testNote", {
            strong: (text) => <strong>{text}</strong>,
          })}
        </p>
      </form>
    </div>
  );
}
