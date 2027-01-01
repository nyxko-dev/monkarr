"use client";

import * as React from "react";
import { Check } from "lucide-react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { ProviderTab } from "@/components/settings/provider-tab";
import { SabnzbdTab } from "@/components/settings/sabnzbd-tab";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { updateSettings } from "@/lib/api/endpoints";
import { CLIENT_LABELS, type ClientKind, type PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { CLIENT_KINDS, isClientKind, sabnzbdFormFrom } from "@/lib/settings/download-client";
import { nzbgetFormFrom } from "@/lib/settings/form";

interface DownloadClientTabProps {
  settings: PublicSettings;
  onSaved(settings: PublicSettings): void;
}

/**
 * Settings > Download client (ADR 0022): which client receives the new NZBs (NZBGet by default),
 * then the settings of the client chosen in the list, so it can be set up before it is applied.
 */
export function DownloadClientTab({ settings, onSaved }: DownloadClientTabProps) {
  const { t } = useI18n();
  const active = settings.download_client.active;
  const [chosen, setChosen] = React.useState<ClientKind>(active);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const nzbgetInitial = React.useMemo(() => nzbgetFormFrom(settings.nzbget), [settings.nzbget]);
  const sabnzbdInitial = React.useMemo(() => sabnzbdFormFrom(settings.sabnzbd), [settings.sabnzbd]);

  async function apply() {
    setFailure(null);
    setBusy(true);
    try {
      onSaved(await updateSettings({ download_client: { active: chosen } }));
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
      <form
        noValidate
        aria-label={t("client.active.label")}
        className="flex max-w-2xl flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void apply();
        }}
      >
        <SettingsPanel>
          <Field id="download-client-active" label={t("client.active.label")} hint={t("client.active.hint")}>
            {(props) => (
              <NativeSelect
                {...props}
                name="download-client-active"
                value={chosen}
                onChange={(e) => {
                  if (isClientKind(e.target.value)) setChosen(e.target.value);
                  setSaved(false);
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
        <div role="status" aria-live="polite">
          {saved ? (
            <Alert variant="success">
              <AlertDescription>{t("client.active.saved", { client: CLIENT_LABELS[active] })}</AlertDescription>
            </Alert>
          ) : chosen !== active ? (
            <Alert variant="warning" data-pending="">
              <AlertDescription>
                {t("client.active.pending", { client: CLIENT_LABELS[chosen], active: CLIENT_LABELS[active] })}
              </AlertDescription>
            </Alert>
          ) : null}
        </div>
        <div>
          <Button type="submit" disabled={busy || chosen === active}>
            <Check aria-hidden="true" />
            {busy ? t("common.saving") : t("client.active.save")}
          </Button>
        </div>
      </form>

      <section className="flex flex-col gap-4" aria-label={t("client.settingsTitle", { client: CLIENT_LABELS[chosen] })}>
        <h2 className="text-lg font-semibold">{t("client.settingsTitle", { client: CLIENT_LABELS[chosen] })}</h2>
        {chosen === "nzbget" ? (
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
