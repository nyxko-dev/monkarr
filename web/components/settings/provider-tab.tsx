"use client";

import * as React from "react";
import { PlugZap, Save } from "lucide-react";

import { Field } from "@/components/field";
import { ClientProfileField, ClientProfileResult } from "@/components/settings/client-profile";
import { SecretField } from "@/components/settings/secret-field";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { describeDiagnostic, describeProblem } from "@/lib/api/errors";
import { testNzbget, testUsenet, updateSettings } from "@/lib/api/endpoints";
import { CLIENT_LABELS, type ConnectionTestResult, type PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildNzbgetUpdate,
  buildUsenetUpdate,
  validateProvider,
  type ProviderFormValues,
} from "@/lib/settings/form";

export type ProviderKind = "usenet" | "nzbget";

interface ProviderTabProps {
  kind: ProviderKind;
  /** Form values derived from the last saved settings. */
  initial: ProviderFormValues;
  passwordConfigured: boolean;
  onSaved(settings: PublicSettings): void;
}

/** Usenet provider and NZBGet client share the same fields; Usenet adds the connection count.
 * NZBGet is shown inside Settings > Download client (ADR 0021). */
export function ProviderTab({ kind, initial, passwordConfigured, onSaved }: ProviderTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const usenet = kind === "usenet";
  const [values, setValues] = React.useState(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState<"save" | "test" | null>(null);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);
  const [result, setResult] = React.useState<ConnectionTestResult | null>(null);

  // Saved settings changed (after a save): restart from them (reset state during render).
  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (initial !== seenInitial) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const errors = validateProvider(values, { hostRequired: !usenet, withConnections: usenet });
  const problem = failure ? describeProblem(failure.error, i18n) : null;
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);
  const shown = <K extends keyof typeof errors>(key: K) => (showErrors ? errors[key] : undefined);

  function edit(patch: Partial<ProviderFormValues>) {
    setValues((current) => ({ ...current, ...patch }));
    setSaved(false);
    setResult(null);
  }

  async function save(): Promise<boolean> {
    setShowErrors(true);
    setFailure(null);
    if (Object.keys(errors).length > 0) return false;
    setBusy("save");
    try {
      const settings = await updateSettings(
        usenet ? { usenet: buildUsenetUpdate(values) } : { nzbget: buildNzbgetUpdate(values) },
      );
      // The secret input is write-only: never keep what was typed once it is saved.
      setValues((current) => ({ ...current, password: "", clearPassword: false }));
      onSaved(settings);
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
    // The server tests the SAVED settings: unsaved changes are saved first.
    if (dirty && !(await save())) return;
    setBusy("test");
    setResult(null);
    try {
      setResult(await (usenet ? testUsenet() : testNzbget()));
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(null);
    }
  }

  const prefix = kind;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      noValidate
      className="flex max-w-2xl flex-col gap-5"
      aria-label={usenet ? t("settings.tab.usenet") : t("client.settingsTitle", { client: CLIENT_LABELS.nzbget })}
    >
      {usenet ? (
        <Alert variant="warning" role="note">
          <AlertTitle>{t("provider.quotaTitle")}</AlertTitle>
          <AlertDescription>
            {i18n.rich("provider.quotaBody", { strong: (text) => <strong>{text}</strong> })}
          </AlertDescription>
        </Alert>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("provider.nzbgetIntro")}
        </p>
      )}

      <SettingsPanel>
        <div className="grid gap-5 sm:grid-cols-[minmax(0,1fr)_8rem]">
          <Field
            id={`${prefix}-host`}
            label={t("provider.host.label")}
            required={!usenet}
            error={shown("host") ? issueMessage(shown("host")!, i18n) : null}
            hint={t("provider.host.hint")}
          >
            {(props) => (
              <Input
                {...props}
                name={`${prefix}-host`}
                autoComplete="off"
                spellCheck={false}
                value={values.host}
                onChange={(e) => edit({ host: e.target.value })}
              />
            )}
          </Field>
          <Field
            id={`${prefix}-port`}
            label={t("provider.port.label")}
            required
            error={shown("port") ? issueMessage(shown("port")!, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                name={`${prefix}-port`}
                inputMode="numeric"
                autoComplete="off"
                value={values.port}
                onChange={(e) => edit({ port: e.target.value })}
              />
            )}
          </Field>
        </div>

        <div className="flex items-center gap-3">
          <Checkbox
            id={`${prefix}-ssl`}
            checked={values.ssl}
            onCheckedChange={(checked) => edit({ ssl: checked === true })}
          />
          <Label htmlFor={`${prefix}-ssl`}>{t("provider.ssl.label")}</Label>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            id={`${prefix}-username`}
            label={t("provider.username.label")}
            error={shown("username") ? issueMessage(shown("username")!, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                name={`${prefix}-username`}
                autoComplete="off"
                spellCheck={false}
                value={values.username}
                onChange={(e) => edit({ username: e.target.value })}
              />
            )}
          </Field>
          <SecretField
            id={`${prefix}-password`}
            label={t("provider.password.label")}
            configured={passwordConfigured}
            value={values.password}
            onChange={(password) => edit({ password })}
            clear={values.clearPassword}
            onClearChange={(clearPassword) => edit({ clearPassword })}
            error={shown("password")}
          />
        </div>

        {usenet ? (
          <Field
            id="usenet-connections"
            label={t("provider.connections.label")}
            required
            error={shown("connections") ? issueMessage(shown("connections")!, i18n) : null}
            hint={t("provider.connections.hint")}
            className="max-w-40"
          >
            {(props) => (
              <Input
                {...props}
                name="usenet-connections"
                inputMode="numeric"
                autoComplete="off"
                value={values.connections}
                onChange={(e) => edit({ connections: e.target.value })}
              />
            )}
          </Field>
        ) : (
          <ClientProfileField
            kind="nzbget"
            value={values.apiProfile}
            onChange={(apiProfile) => edit({ apiProfile: apiProfile as ProviderFormValues["apiProfile"] })}
          />
        )}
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

      <div role="status" aria-live="polite" className="flex flex-col gap-3">
        {saved ? (
          <Alert variant="success">
            <AlertDescription>{t("provider.saved")}</AlertDescription>
          </Alert>
        ) : null}
        {result ? (
          <Alert variant={result.ok ? "success" : "destructive"}>
            <AlertDescription>
              <p className="font-semibold">{describeDiagnostic(result.diagnostic_code, i18n)}</p>
              {result.ok && result.version ? <p>{t("provider.version", { version: result.version })}</p> : null}
              {usenet ? null : <ClientProfileResult result={result} />}
              <p className="text-xs text-muted-foreground">{t("provider.code", { code: result.diagnostic_code })}</p>
            </AlertDescription>
          </Alert>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={busy !== null || !dirty}>
          <Save aria-hidden="true" />
          {busy === "save" ? t("common.saving") : t("common.save")}
        </Button>
        <Button variant="secondary" onClick={() => void onTest()} disabled={busy !== null}>
          <PlugZap aria-hidden="true" />
          {busy === "test"
            ? t("provider.testing")
            : dirty
              ? t("provider.saveAndTest")
              : usenet
                ? t("provider.testConnection")
                : t("provider.test")}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        {i18n.rich(dirty ? "provider.testNoteDirty" : "provider.testNote", {
          strong: (text) => <strong>{text}</strong>,
        })}
      </p>
    </form>
  );
}
