"use client";

import * as React from "react";
import Link from "next/link";
import { FlaskConical, Save } from "lucide-react";

import { Field } from "@/components/field";
import { HeaderEditor } from "@/components/feeds/header-editor";
import { MappingEditor } from "@/components/feeds/mapping-editor";
import { FeedTestPanel, MappingPreview, type FeedTestState } from "@/components/feeds/feed-test-panel";
import { ProblemAlert } from "@/components/problem-alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { SettingsPanel } from "@/components/settings/settings-panel";
import { createFeed, testFeed, updateFeed } from "@/lib/api/endpoints";
import type { CategoryTarget, Feed, MediaType } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import { settingsTabHref } from "@/lib/settings/tabs";
import {
  buildFeedTest,
  buildFeedWrite,
  emptyFeedForm,
  feedFormFrom,
  hasFeedErrors,
  MEDIA_LABELS,
  MEDIA_TYPES,
  validateFeed,
  withMediaType,
  type FeedFormValues,
} from "@/lib/rss/form";
import {
  defaultMappingText,
  mappingErrorsFromServer,
  MAPPING_SECTION_ID,
  withoutMappingDetails,
  type MappingErrors,
  type MappingField,
} from "@/lib/rss/mapping";

const TARGETS: readonly CategoryTarget[] = ["sonarr", "radarr", "none"];

interface FeedFormProps {
  /** The feed being edited, `null` to create one. */
  feed: Feed | null;
  /**
   * URL of Settings > Byparr: a string when set, `null` when not set, `undefined` while unknown
   * (not loaded or failed: the server still refuses to turn Byparr on without it).
   */
  byparrUrl?: string | null;
  onSaved(feed: Feed): void;
  onCancel(): void;
}

export function FeedForm({ feed, byparrUrl, onSaved, onCancel }: FeedFormProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [values, setValues] = React.useState<FeedFormValues>(() => (feed ? feedFormFrom(feed) : emptyFeedForm()));
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);
  const [serverMapping, setServerMapping] = React.useState<MappingErrors>({});
  const [test, setTest] = React.useState<FeedTestState>({ phase: "idle" });
  const testSeq = React.useRef(0);

  const errors = validateFeed(values);
  const shown = showErrors ? errors : null;
  const feedId = feed?.id ?? null;

  function edit(patch: Partial<FeedFormValues>) {
    setValues((current) => ({ ...current, ...patch }));
  }

  function editMapping(field: MappingField, text: string) {
    setValues((current) => ({ ...current, mapping: { ...current.mapping, [field]: text } }));
    setServerMapping((current) => {
      if (!current[field]) return current;
      const rest = { ...current };
      delete rest[field];
      return rest;
    });
  }

  function resetMapping() {
    setValues((current) => ({ ...current, mapping: defaultMappingText() }));
    setServerMapping({});
  }

  function showMapping() {
    document.getElementById(MAPPING_SECTION_ID)?.scrollIntoView?.({ block: "start" });
  }

  async function onSave() {
    setShowErrors(true);
    setFailure(null);
    setServerMapping({});
    if (hasFeedErrors(errors)) {
      return;
    }
    setBusy(true);
    try {
      const body = buildFeedWrite(values);
      onSaved(feedId === null ? await createFeed(body) : await updateFeed(feedId, body));
    } catch (error) {
      const located = mappingErrorsFromServer(error);
      if (Object.keys(located).length > 0) {
        setServerMapping(located);
      }
      setFailure({ error: withoutMappingDetails(error) });
      setBusy(false);
    }
  }

  async function onTest() {
    setShowErrors(true);
    if (hasFeedErrors(errors)) {
      return;
    }
    const seq = (testSeq.current += 1);
    setTest({ phase: "running" });
    try {
      const result = await testFeed(buildFeedTest(values, feedId));
      if (seq === testSeq.current) setTest({ phase: "done", result });
    } catch (error) {
      if (seq === testSeq.current) setTest({ phase: "failed", error });
    }
  }

  const fieldError = (field: keyof typeof errors.fields) =>
    shown?.fields[field] ? issueMessage(shown.fields[field]!, i18n) : null;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void onSave();
      }}
      noValidate
      aria-label={feed ? t("feeds.form.editAria") : t("feeds.form.createAria")}
      className="flex flex-col gap-6"
    >
      <h2 className="text-lg font-semibold">{feed ? t("feeds.form.editTitle") : t("feeds.form.createTitle")}</h2>

      <SettingsPanel>
        <div className="grid gap-5 lg:grid-cols-2">
          <Field id="feed-name" label={t("feeds.field.name")} required error={fieldError("name")}>
            {(props) => (
              <Input {...props} name="feed-name" autoComplete="off" value={values.name} onChange={(e) => edit({ name: e.target.value })} />
            )}
          </Field>
          <Field id="feed-url" label={t("feeds.field.url")} required hint={t("feeds.field.urlHint")} error={fieldError("url")}>
            {(props) => (
              <Input
                {...props}
                name="feed-url"
                className="font-mono"
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                value={values.url}
                onChange={(e) => edit({ url: e.target.value })}
              />
            )}
          </Field>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <Field id="feed-media" label={t("feeds.field.mediaType")} hint={t("feeds.field.mediaTypeHint")}>
            {(props) => (
              <NativeSelect
                {...props}
                value={values.mediaType}
                onChange={(e) => setValues((current) => withMediaType(current, e.target.value as MediaType))}
              >
                {MEDIA_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(MEDIA_LABELS[type])}
                  </option>
                ))}
              </NativeSelect>
            )}
          </Field>
          <Field id="feed-category" label={t("feeds.field.category")} hint={t("feeds.field.categoryHint")} error={fieldError("category")}>
            {(props) => (
              <Input
                {...props}
                name="feed-category"
                className="font-mono"
                inputMode="numeric"
                autoComplete="off"
                value={values.category}
                onChange={(e) => edit({ category: e.target.value })}
              />
            )}
          </Field>
          <Field id="feed-target" label={t("feeds.field.target")}>
            {(props) => (
              <NativeSelect {...props} value={values.target} onChange={(e) => edit({ target: e.target.value as CategoryTarget })}>
                {TARGETS.map((target) => (
                  <option key={target} value={target}>
                    {target === "sonarr" ? "Sonarr" : target === "radarr" ? "Radarr" : t("common.categoryNone")}
                  </option>
                ))}
              </NativeSelect>
            )}
          </Field>
          <Field id="feed-nzbget-category" label={t("feeds.field.nzbgetCategory")} hint={t("feeds.field.nzbgetCategoryHint")} error={fieldError("nzbgetCategory")}>
            {(props) => (
              <Input
                {...props}
                name="feed-nzbget-category"
                className="font-mono"
                autoComplete="off"
                spellCheck={false}
                value={values.nzbgetCategory}
                onChange={(e) => edit({ nzbgetCategory: e.target.value })}
              />
            )}
          </Field>
        </div>

        <Field
          id="feed-retention"
          label={t("feeds.field.retentionDays")}
          hint={t("feeds.field.retentionDaysHint")}
          error={fieldError("retentionDays")}
        >
          {(props) => (
            <Input
              {...props}
              name="feed-retention"
              className="max-w-32"
              inputMode="numeric"
              autoComplete="off"
              value={values.retentionDays}
              onChange={(e) => edit({ retentionDays: e.target.value })}
            />
          )}
        </Field>

        <div className="flex items-center gap-3">
          <Checkbox id="feed-enabled" checked={values.enabled} onCheckedChange={(checked) => edit({ enabled: checked === true })} />
          <Label htmlFor="feed-enabled">{t("feeds.field.enabled")}</Label>
        </div>
      </SettingsPanel>

      <SettingsPanel>
        <Field id="feed-user-agent" label={t("feeds.field.userAgent")} hint={t("feeds.field.userAgentHint")} error={fieldError("userAgent")}>
          {(props) => (
            <Input
              {...props}
              name="feed-user-agent"
              className="font-mono"
              autoComplete="off"
              spellCheck={false}
              value={values.userAgent}
              onChange={(e) => edit({ userAgent: e.target.value })}
            />
          )}
        </Field>

        <HeaderEditor rows={values.headers} onChange={(headers) => edit({ headers })} errors={shown} />
      </SettingsPanel>

      <MappingEditor
        values={values.mapping}
        onChange={editMapping}
        onReset={resetMapping}
        errors={{ ...(shown?.mapping ?? {}), ...serverMapping }}
        suggestions={test.phase === "done" ? test.result.available_sources : []}
      />

      <SettingsPanel>
        <fieldset className="flex flex-col gap-3">
          <legend className="text-base font-semibold">{t("feeds.byparr.legend")}</legend>
          <div className="flex items-center gap-3">
            {/* Without a Byparr URL the switch can only be turned off (a feed that already uses it). */}
            <Checkbox
              id="feed-byparr"
              checked={values.useByparr}
              disabled={byparrUrl === null && !values.useByparr}
              aria-describedby="feed-byparr-status"
              onCheckedChange={(checked) => edit({ useByparr: checked === true })}
            />
            <Label htmlFor="feed-byparr">{t("feeds.byparr.label")}</Label>
          </div>
          <p className="text-sm text-muted-foreground">{t("feeds.byparr.help")}</p>
          <p id="feed-byparr-status" data-testid="feed-byparr-status" className="text-sm">
            {byparrUrl === null ? (
              <span className={values.useByparr ? "text-destructive" : "text-muted-foreground"}>
                {values.useByparr ? t("feeds.byparr.missingInUse") : t("feeds.byparr.missing")}{" "}
                <Link href={settingsTabHref("byparr")} className="underline underline-offset-4">
                  {t("feeds.byparr.settingsLink")}
                </Link>
              </span>
            ) : typeof byparrUrl === "string" ? (
              <span className="text-muted-foreground">
                {t("feeds.byparr.uses")} <span className="font-mono break-all">{byparrUrl}</span>
              </span>
            ) : null}
          </p>
        </fieldset>
      </SettingsPanel>

      <FeedTestPanel state={test} onShowMapping={showMapping} />
      {test.phase === "done" && test.result.items.length > 0 ? <MappingPreview items={test.result.items} /> : null}
      {failure ? <ProblemAlert error={failure.error} /> : null}

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}>
          <Save aria-hidden="true" />
          {busy ? t("common.saving") : t("common.save")}
        </Button>
        <Button variant="outline" disabled={test.phase === "running"} onClick={() => void onTest()}>
          <FlaskConical aria-hidden="true" />
          {test.phase === "running" ? t("feeds.test.running") : t("feeds.test.button")}
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          {t("feeds.form.cancel")}
        </Button>
      </div>
    </form>
  );
}
