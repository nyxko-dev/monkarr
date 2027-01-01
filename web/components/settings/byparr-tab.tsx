"use client";

import * as React from "react";
import { Save } from "lucide-react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { updateSettings } from "@/lib/api/endpoints";
import type { ByparrSettings, PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildByparrUpdate,
  byparrFormFrom,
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
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (JSON.stringify(initial) !== JSON.stringify(seenInitial)) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const errors = validateByparrSettings(values);
  const dirty = values.url.trim() !== initial.url;

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (Object.keys(errors).length > 0) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ byparr: buildByparrUpdate(values, settings) }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted-foreground">{t("byparrSettings.intro")}</p>
      <form
        noValidate
        aria-label={t("byparrSettings.form.aria")}
        className="flex max-w-xl flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          void onSave();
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
                  setValues({ url: e.target.value });
                  setSaved(false);
                }}
              />
            )}
          </Field>
        </SettingsPanel>
        {failure ? <ProblemAlert error={failure.error} /> : null}
        <div role="status" aria-live="polite">
          {saved ? (
            <Alert variant="success">
              <AlertDescription>{t("byparrSettings.saved")}</AlertDescription>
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
    </div>
  );
}
