"use client";

import * as React from "react";
import { PlugZap, Save } from "lucide-react";

import { Field } from "@/components/field";
import { ClientProfileField, ClientProfileResult } from "@/components/settings/client-profile";
import { SecretField } from "@/components/settings/secret-field";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { describeDiagnostic, describeProblem } from "@/lib/api/errors";
import { testSabnzbd, updateSettings } from "@/lib/api/endpoints";
import { CLIENT_LABELS, type ConnectionTestResult, type PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildSabnzbdUpdate,
  validateSabnzbd,
  type SabnzbdFormValues,
} from "@/lib/settings/download-client";

interface SabnzbdTabProps {
  /** Form values derived from the last saved settings. */
  initial: SabnzbdFormValues;
  apiKeyConfigured: boolean;
  onSaved(settings: PublicSettings): void;
}

/** SABnzbd settings (ADR 0022): host, port, SSL, URL base and the write-only API key, with a test. */
export function SabnzbdTab({ initial, apiKeyConfigured, onSaved }: SabnzbdTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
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

  const errors = validateSabnzbd(values);
  const problem = failure ? describeProblem(failure.error, i18n) : null;
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);
  const shown = <K extends keyof typeof errors>(key: K) => (showErrors ? errors[key] : undefined);

  function edit(patch: Partial<SabnzbdFormValues>) {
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
      const settings = await updateSettings({ sabnzbd: buildSabnzbdUpdate(values) });
      // The key input is write-only: never keep what was typed once it is saved.
      setValues((current) => ({ ...current, apiKey: "", clearApiKey: false }));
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
      setResult(await testSabnzbd());
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(null);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      noValidate
      className="flex max-w-2xl flex-col gap-5"
      aria-label={t("client.settingsTitle", { client: CLIENT_LABELS.sabnzbd })}
    >
      <p className="text-sm text-muted-foreground">{t("client.sabnzbdIntro")}</p>

      <SettingsPanel>
        <div className="grid gap-5 sm:grid-cols-[minmax(0,1fr)_8rem]">
          <Field
            id="sabnzbd-host"
            label={t("provider.host.label")}
            required
            error={shown("host") ? issueMessage(shown("host")!, i18n) : null}
            hint={t("provider.host.hint")}
          >
            {(props) => (
              <Input
                {...props}
                name="sabnzbd-host"
                autoComplete="off"
                spellCheck={false}
                value={values.host}
                onChange={(e) => edit({ host: e.target.value })}
              />
            )}
          </Field>
          <Field
            id="sabnzbd-port"
            label={t("provider.port.label")}
            required
            error={shown("port") ? issueMessage(shown("port")!, i18n) : null}
          >
            {(props) => (
              <Input
                {...props}
                name="sabnzbd-port"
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
            id="sabnzbd-ssl"
            checked={values.ssl}
            onCheckedChange={(checked) => edit({ ssl: checked === true })}
          />
          <Label htmlFor="sabnzbd-ssl">{t("provider.ssl.label")}</Label>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            id="sabnzbd-url-base"
            label={t("provider.urlBase.label")}
            error={shown("urlBase") ? issueMessage(shown("urlBase")!, i18n) : null}
            hint={t("provider.urlBase.hint")}
          >
            {(props) => (
              <Input
                {...props}
                name="sabnzbd-url-base"
                autoComplete="off"
                spellCheck={false}
                value={values.urlBase}
                onChange={(e) => edit({ urlBase: e.target.value })}
              />
            )}
          </Field>
          <SecretField
            id="sabnzbd-api-key"
            label={t("provider.apiKey.label")}
            secret="apiKey"
            configured={apiKeyConfigured}
            value={values.apiKey}
            onChange={(apiKey) => edit({ apiKey })}
            clear={values.clearApiKey}
            onClearChange={(clearApiKey) => edit({ clearApiKey })}
            error={shown("apiKey")}
          />
        </div>
        <p className="text-xs text-muted-foreground">{t("provider.apiKey.hint")}</p>
        <ClientProfileField
          kind="sabnzbd"
          value={values.apiProfile}
          onChange={(apiProfile) => edit({ apiProfile: apiProfile as SabnzbdFormValues["apiProfile"] })}
        />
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
              <ClientProfileResult result={result} />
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
          {busy === "test" ? t("provider.testing") : dirty ? t("provider.saveAndTest") : t("provider.test")}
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
