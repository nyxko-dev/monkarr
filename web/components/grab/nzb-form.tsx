"use client";

import * as React from "react";
import Link from "next/link";
import { Send } from "lucide-react";

import { Field } from "@/components/field";
import { BlockFrame, type BlockState } from "@/components/grab/block-frame";
import { ReferencePasswordField } from "@/components/grab/password-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError } from "@/lib/api/client";
import { describeProblem } from "@/lib/api/errors";
import { CategoryNotice } from "@/components/grab/category-notice";
import type { CategoryTarget, NzbInspection, NzbWarning } from "@/lib/api/types";
import { validateNzbForm, type NzbFormValues } from "@/lib/grab/nzb";
import { useI18n } from "@/lib/i18n/provider";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { issueMessage } from "@/lib/issue-messages";

interface NzbFormProps {
  inspection: NzbInspection;
  values: NzbFormValues;
  onChange(values: NzbFormValues): void;
  launching: boolean;
  priority: boolean;
  onPriorityChange(priority: boolean): void;
  problem: { error: unknown } | null;
  onSubmit(): void;
}

/** Hint of each NZB inspection warning (the duplicate has its own line with a link). */
const NZB_WARNING_KEYS: Record<Exclude<NzbWarning, "nzb_duplicate">, PlainMessageKey> = {
  nzb_password_from_meta: "nzbWarning.nzb_password_from_meta",
  nzb_password_from_filename: "nzbWarning.nzb_password_from_filename",
  nzb_password_invalid: "nzbWarning.nzb_password_invalid",
  nzb_category_guessed: "nzbWarning.nzb_category_guessed",
};

/**
 * Step 2 for an NZB file (ADR 0018): only what an NZB needs (release, password, destination);
 * no subject, groups or post date since there is no search. Everything is prefilled from the
 * file; "Add to queue" sends it to the download client through the queue.
 */
export function NzbForm({
  inspection,
  values,
  onChange,
  launching,
  priority,
  onPriorityChange,
  problem,
  onSubmit,
}: NzbFormProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [revealed, setRevealed] = React.useState(false);
  const [touched, setTouched] = React.useState(false);
  const errors = validateNzbForm(values);
  const valid = Object.keys(errors).length === 0;
  const set = <K extends keyof NzbFormValues>(key: K, value: NzbFormValues[K]) =>
    onChange({ ...values, [key]: value });
  const warnings = inspection.warnings.filter((w): w is Exclude<NzbWarning, "nzb_duplicate"> => w !== "nzb_duplicate");
  const duplicate = inspection.duplicate;
  const problemText = problem ? describeProblem(problem.error, i18n) : null;
  const needsSettings =
    problem !== null && problem.error instanceof ApiError && problem.error.code === "client_not_configured";

  if (values.referencePassword === "" && revealed) setRevealed(false);

  const passwordState: BlockState = errors.referencePassword
    ? "fix"
    : inspection.warnings.some((w) => w.startsWith("nzb_password"))
      ? "check"
      : null;
  // Neither the NZB nor its name tells the destination, and the user has not chosen one yet.
  const categoryUnknown = inspection.target_source === "none" && values.categoryTarget === "none";
  const categoryState: BlockState =
    inspection.target_source === "guess" || categoryUnknown
      ? "check"
      : inspection.target_source === "meta"
        ? "detected"
        : null;
  const categoryHint =
    inspection.target_source === "meta" && values.categoryLabel !== ""
      ? t("nzbForm.category.hintMeta", { label: values.categoryLabel })
      : inspection.target_source === "guess"
        ? t("nzbForm.category.hintGuess")
        : t("grab.form.category.hint");

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !launching) onSubmit();
      }}
      noValidate
      aria-label={t("nzbForm.aria")}
      className="flex flex-col gap-5"
    >
      {warnings.length > 0 || duplicate ? (
        <Alert variant="warning" role="status" aria-label={t("grab.form.warningsAria")}>
          <p className="mb-1 font-semibold">{t("grab.form.warningsTitle")}</p>
          <ul className="list-disc space-y-1 pl-5">
            {duplicate ? (
              <li>
                {t("nzbWarning.nzb_duplicate")}{" "}
                {duplicate.visible ? (
                  <Link href={`/queue?item=${duplicate.item_id}`} className="font-medium underline underline-offset-2">
                    {t("nzbWarning.openDuplicate")}
                  </Link>
                ) : null}
              </li>
            ) : null}
            {warnings.map((warning) => (
              <li key={warning}>{t(NZB_WARNING_KEYS[warning])}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      <BlockFrame block="release" state={errors.title ? "fix" : "detected"}>
        <Field
          id="nzb-title"
          label={t("nzbForm.release.label")}
          required
          hint={t("nzbForm.release.hint")}
          error={touched && errors.title ? issueMessage(errors.title, i18n) : null}
        >
          {(props) => (
            <Input
              {...props}
              className="font-mono"
              name="nzb-title"
              autoComplete="off"
              spellCheck={false}
              value={values.title}
              onChange={(e) => set("title", e.target.value)}
              onBlur={() => setTouched(true)}
            />
          )}
        </Field>
      </BlockFrame>

      <BlockFrame block="category" state={categoryState}>
        <div className="flex flex-col gap-2">
          <Field
            id="nzb-category-target"
            label={t("grab.form.category.label")}
            hint={categoryHint}
            describedByExtra={categoryUnknown ? "nzb-category-target-unknown" : undefined}
          >
            {(props) => (
              <NativeSelect
                {...props}
                name="nzb-category-target"
                value={values.categoryTarget}
                onChange={(e) => set("categoryTarget", e.target.value as CategoryTarget)}
              >
                <option value="sonarr">Sonarr</option>
                <option value="radarr">Radarr</option>
                <option value="none">{t("common.categoryNone")}</option>
              </NativeSelect>
            )}
          </Field>
          {categoryUnknown ? <CategoryNotice id="nzb-category-target-unknown" /> : null}
        </div>
      </BlockFrame>

      <BlockFrame block="password" state={passwordState}>
        <ReferencePasswordField
          value={values.referencePassword}
          onChange={(v) => set("referencePassword", v)}
          error={errors.referencePassword}
          revealed={revealed}
          onRevealedChange={setRevealed}
        />
      </BlockFrame>

      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-3">
          <Checkbox
            id="nzb-priority"
            checked={priority}
            onCheckedChange={(checked) => onPriorityChange(checked === true)}
            aria-describedby="nzb-priority-hint"
          />
          <Label htmlFor="nzb-priority">{t("grab.form.priority.label")}</Label>
        </div>
        <p id="nzb-priority-hint" className="text-xs text-muted-foreground">
          {t("grab.form.priority.hint")}
        </p>
      </div>

      {problemText ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>
            <p className="font-semibold">{problemText.message}</p>
            {problemText.details.length > 0 ? (
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {problemText.details.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : null}
            {needsSettings ? (
              <Link href="/settings" className="mt-2 inline-block font-medium underline underline-offset-2">
                {t("grab.form.openSettings")}
              </Link>
            ) : null}
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-col gap-2">
        <Button type="submit" size="lg" disabled={!valid || launching} aria-describedby="nzb-launch-help">
          <Send aria-hidden="true" />
          {launching ? t("grab.form.launching") : t("grab.form.launch")}
        </Button>
        <p id="nzb-launch-help" className="text-xs text-muted-foreground">
          {valid ? t("nzbForm.help.ready") : t("nzbForm.help.missing")}
        </p>
      </div>
    </form>
  );
}
