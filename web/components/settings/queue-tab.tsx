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
import type { PublicSettings, QueueSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildQueueUpdate,
  MAX_HISTORY_DAYS,
  MIN_HISTORY_DAYS,
  queueFormFrom,
  validateQueueSettings,
  type QueueFormValues,
} from "@/lib/settings/queue";

interface QueueTabProps {
  settings: QueueSettings;
  onSaved(settings: PublicSettings): void;
}

/** Settings > Queue: history duration of the finished entries (and of their logs). */
export function QueueTab({ settings, onSaved }: QueueTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = React.useMemo(() => queueFormFrom(settings), [settings]);
  const [values, setValues] = React.useState<QueueFormValues>(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (JSON.stringify(initial) !== JSON.stringify(seenInitial)) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const errors = validateQueueSettings(values);
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (Object.keys(errors).length > 0) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ queue: buildQueueUpdate(values, settings) }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted-foreground">{t("queueSettings.intro")}</p>
      <form
        noValidate
        aria-label={t("queueSettings.form.aria")}
        className="flex max-w-xl flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          void onSave();
        }}
      >
        <SettingsPanel>
          <Field
            id="queue-history-days"
            label={t("queueSettings.history.label")}
            hint={t("queueSettings.history.hint", { min: String(MIN_HISTORY_DAYS), max: String(MAX_HISTORY_DAYS) })}
            error={showErrors && errors.historyDays ? issueMessage(errors.historyDays, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                type="number"
                inputMode="numeric"
                min={MIN_HISTORY_DAYS}
                max={MAX_HISTORY_DAYS}
                step={1}
                value={values.historyDays}
                onChange={(e) => {
                  setValues({ historyDays: e.target.value });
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
              <AlertDescription>{t("queueSettings.saved")}</AlertDescription>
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
