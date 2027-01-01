"use client";

import * as React from "react";
import { Copy, KeyRound, Save } from "lucide-react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { SETTINGS_ASIDE, SETTINGS_PANEL, SettingsPanel } from "@/components/settings/settings-panel";
import { cn } from "@/lib/utils";
import { regenerateApiKey, updateSettings } from "@/lib/api/endpoints";
import type { IndexerSettings, PublicSettings } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  buildIndexerUpdate,
  indexerFormFrom,
  MAX_CACHE_SECONDS,
  MIN_CACHE_SECONDS,
  newznabUrl,
  validateIndexer,
  type IndexerFormValues,
} from "@/lib/settings/indexer";

interface IndexerTabProps {
  settings: IndexerSettings;
  onSaved(settings: PublicSettings): void;
  /** A key now exists (the settings object itself never carries it). */
  onKeyGenerated(): void;
}

/** Writes `text` to the clipboard; false when the browser refuses (the key stays selectable). */
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function IndexerTab({ settings, onSaved, onKeyGenerated }: IndexerTabProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = React.useMemo(() => indexerFormFrom(settings), [settings]);
  const [values, setValues] = React.useState<IndexerFormValues>(initial);
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const [confirming, setConfirming] = React.useState(false);
  const [generating, setGenerating] = React.useState(false);
  const [keyFailure, setKeyFailure] = React.useState<{ error: unknown } | null>(null);
  // The new key lives in this state only: it is shown once and never stored anywhere.
  const [newKey, setNewKey] = React.useState<string | null>(null);
  const [copied, setCopied] = React.useState<"yes" | "no" | null>(null);

  const [seenInitial, setSeenInitial] = React.useState(initial);
  if (JSON.stringify(initial) !== JSON.stringify(seenInitial)) {
    setSeenInitial(initial);
    setValues(initial);
  }

  const errors = validateIndexer(values);
  const dirty = JSON.stringify(values) !== JSON.stringify(initial);
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const url = newznabUrl(errors.publicUrl || values.publicUrl.trim() === "" ? settings.public_url : values.publicUrl.trim(), origin);

  function edit(patch: Partial<IndexerFormValues>) {
    setValues((current) => ({ ...current, ...patch }));
    setSaved(false);
  }

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    if (Object.keys(errors).length > 0) return;
    setBusy(true);
    try {
      onSaved(await updateSettings({ indexer: buildIndexerUpdate(values, settings) }));
      setSaved(true);
    } catch (error) {
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  async function generate() {
    setConfirming(false);
    setGenerating(true);
    setKeyFailure(null);
    setCopied(null);
    try {
      const { api_key } = await regenerateApiKey();
      setNewKey(api_key);
      onKeyGenerated();
    } catch (error) {
      setKeyFailure({ error });
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <p className="text-sm text-muted-foreground">{t("indexer.intro")}</p>

      <section aria-labelledby="indexer-url-title" className={cn(SETTINGS_PANEL, "gap-3")}>
        <h2 id="indexer-url-title" className="text-base font-semibold">
          {t("indexer.url.title")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("indexer.url.help")}</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <Input
            readOnly
            aria-label={t("indexer.url.aria")}
            className="font-mono"
            value={url}
            onFocus={(event) => event.currentTarget.select()}
          />
          <Button variant="outline" onClick={() => void copyText(url)}>
            <Copy aria-hidden="true" />
            {t("indexer.copy")}
          </Button>
        </div>
      </section>

      <section aria-labelledby="indexer-key-title" className={cn(SETTINGS_PANEL, "gap-3")}>
        <h2 id="indexer-key-title" className="text-base font-semibold">
          {t("indexer.key.title")}
        </h2>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">{t("indexer.key.state")}</span>
          {settings.api_key_configured ? (
            <span className="rounded-md border border-success/50 bg-success/10 px-2 py-1 text-xs text-success">
              {t("indexer.key.configured")}
            </span>
          ) : (
            <span className="rounded-md border border-warning/60 bg-warning/10 px-2 py-1 text-xs">
              {t("indexer.key.notConfigured")}
            </span>
          )}
        </p>
        <div>
          <Button
            variant="outline"
            disabled={generating}
            onClick={() => (settings.api_key_configured ? setConfirming(true) : void generate())}
          >
            <KeyRound aria-hidden="true" />
            {generating
              ? t("indexer.key.generating")
              : settings.api_key_configured
                ? t("indexer.key.generate")
                : t("indexer.key.generateFirst")}
          </Button>
        </div>
        {keyFailure ? <ProblemAlert error={keyFailure.error} /> : null}
        {newKey !== null ? (
          <Alert variant="warning" role="status" data-testid="new-api-key">
            <AlertDescription className="flex flex-col gap-2">
              <span className="font-semibold">{t("indexer.key.shownOnce")}</span>
              <span className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <Input
                  readOnly
                  aria-label={t("indexer.key.valueAria")}
                  className="font-mono"
                  value={newKey}
                  onFocus={(event) => event.currentTarget.select()}
                />
                <Button
                  variant="outline"
                  onClick={() => void copyText(newKey).then((ok) => setCopied(ok ? "yes" : "no"))}
                >
                  <Copy aria-hidden="true" />
                  {t("indexer.copy")}
                </Button>
              </span>
              <span role="status" aria-live="polite" className="text-xs">
                {copied === "yes" ? t("indexer.copied") : copied === "no" ? t("indexer.copyFailed") : null}
              </span>
              <span>
                <Button variant="ghost" size="sm" onClick={() => setNewKey(null)}>
                  {t("indexer.key.hide")}
                </Button>
              </span>
            </AlertDescription>
          </Alert>
        ) : null}
      </section>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void onSave();
        }}
        noValidate
        aria-label={t("indexer.form.aria")}
        className="flex flex-col gap-5"
      >
        <SettingsPanel>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              id="indexer-public-url"
              label={t("indexer.publicUrl.label")}
              hint={t("indexer.publicUrl.hint")}
              error={showErrors && errors.publicUrl ? issueMessage(errors.publicUrl, i18n) : null}
            >
              {(props) => (
                <Input
                  {...props}
                  name="indexer-public-url"
                  className="font-mono"
                  inputMode="url"
                  autoComplete="off"
                  spellCheck={false}
                  value={values.publicUrl}
                  onChange={(e) => edit({ publicUrl: e.target.value })}
                />
              )}
            </Field>
            <Field
              id="indexer-cache"
              label={t("indexer.cache.label")}
              hint={t("indexer.cache.hint", { min: String(MIN_CACHE_SECONDS), max: String(MAX_CACHE_SECONDS) })}
              error={showErrors && errors.cacheSeconds ? issueMessage(errors.cacheSeconds, i18n) : null}
            >
              {(props) => (
                <Input
                  {...props}
                  type="number"
                  inputMode="numeric"
                  min={MIN_CACHE_SECONDS}
                  max={MAX_CACHE_SECONDS}
                  step={1}
                  value={values.cacheSeconds}
                  onChange={(e) => edit({ cacheSeconds: e.target.value })}
                />
              )}
            </Field>
          </div>
        </SettingsPanel>
        {failure ? <ProblemAlert error={failure.error} /> : null}
        <div role="status" aria-live="polite">
          {saved ? (
            <Alert variant="success">
              <AlertDescription>{t("indexer.saved")}</AlertDescription>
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

      <section aria-labelledby="indexer-help-title" className={SETTINGS_ASIDE}>
        <h2 id="indexer-help-title" className="text-base font-semibold">
          {t("indexer.help.title")}
        </h2>
        <ul className="flex list-disc flex-col gap-2 pl-5 text-sm">
          <li>{t("indexer.help.prowlarr")}</li>
          <li>{t("indexer.help.blackhole")}</li>
          <li>{t("indexer.help.nzbget")}</li>
        </ul>
      </section>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogTitle>{t("indexer.regenerate.title")}</DialogTitle>
          <DialogDescription>{t("indexer.regenerate.body")}</DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirming(false)}>
              {t("indexer.regenerate.cancel")}
            </Button>
            <Button variant="destructive" onClick={() => void generate()}>
              {t("indexer.regenerate.confirm")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
