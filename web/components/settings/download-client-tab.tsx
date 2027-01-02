"use client";

import * as React from "react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { ProviderTab } from "@/components/settings/provider-tab";
import { SabnzbdTab } from "@/components/settings/sabnzbd-tab";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { NativeSelect } from "@/components/ui/native-select";
import { updateSettings } from "@/lib/api/endpoints";
import { CLIENT_LABELS, type ClientKind, type PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { CLIENT_KINDS, clientConfigured, isClientKind, sabnzbdFormFrom } from "@/lib/settings/download-client";
import { nzbgetFormFrom } from "@/lib/settings/form";

interface DownloadClientTabProps {
  settings: PublicSettings;
  onSaved(settings: PublicSettings): void;
}

/**
 * Settings > Download client (ADR 0021): which client receives the new NZBs (NZBGet by default;
 * choosing one in the list makes it active at once), then the settings of the active client.
 */
export function DownloadClientTab({ settings, onSaved }: DownloadClientTabProps) {
  const { t } = useI18n();
  const active = settings.download_client.active;
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const nzbgetInitial = React.useMemo(() => nzbgetFormFrom(settings.nzbget), [settings.nzbget]);
  const sabnzbdInitial = React.useMemo(() => sabnzbdFormFrom(settings.sabnzbd), [settings.sabnzbd]);
  const configured = clientConfigured(settings, active);

  /** Choosing a client in the list makes it the active one at once (no separate apply). */
  async function choose(kind: ClientKind) {
    if (kind === active) return;
    setFailure(null);
    setSaved(false);
    setBusy(true);
    try {
      onSaved(await updateSettings({ download_client: { active: kind } }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <p className="max-w-2xl text-sm text-muted-foreground">{t("client.intro")}</p>
      <div className="flex max-w-2xl flex-col gap-4">
        <SettingsPanel>
          <Field id="download-client-active" label={t("client.active.label")} hint={t("client.active.hint")}>
            {(props) => (
              <NativeSelect
                {...props}
                name="download-client-active"
                value={active}
                disabled={busy}
                onChange={(e) => {
                  if (isClientKind(e.target.value)) void choose(e.target.value);
                }}
                className="max-w-60"
              >
                {CLIENT_KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {CLIENT_LABELS[kind]}
                  </option>
                ))}
              </NativeSelect>
            )}
          </Field>
        </SettingsPanel>
        {failure ? <ProblemAlert error={failure.error} /> : null}
        <div role="status" aria-live="polite" className="flex flex-col gap-3">
          {saved ? (
            <Alert variant="success">
              <AlertDescription>{t("client.active.saved", { client: CLIENT_LABELS[active] })}</AlertDescription>
            </Alert>
          ) : null}
          {!configured ? (
            <Alert variant="warning" data-not-configured="">
              <AlertDescription>{t("client.active.notConfigured", { client: CLIENT_LABELS[active] })}</AlertDescription>
            </Alert>
          ) : null}
        </div>
      </div>

      <section className="flex flex-col gap-4" aria-label={t("client.settingsTitle", { client: CLIENT_LABELS[active] })}>
        <h2 className="text-lg font-semibold">{t("client.settingsTitle", { client: CLIENT_LABELS[active] })}</h2>
        {active === "nzbget" ? (
          <ProviderTab
            kind="nzbget"
            initial={nzbgetInitial}
            passwordConfigured={settings.nzbget.password.configured}
            onSaved={onSaved}
          />
        ) : (
          <SabnzbdTab
            initial={sabnzbdInitial}
            apiKeyConfigured={settings.sabnzbd.api_key.configured}
            onSaved={onSaved}
          />
        )}
      </section>
    </div>
  );
}
