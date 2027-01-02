"use client";

import * as React from "react";
import { Rocket } from "lucide-react";
import Link from "next/link";

import { Field } from "@/components/field";
import { GroupsField } from "@/components/grab/groups-field";
import { ReferencePasswordField } from "@/components/grab/password-field";
import { CharacterCheck } from "@/components/grab/character-check";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError } from "@/lib/api/client";
import { describeProblem } from "@/lib/api/errors";
import { CategoryNotice } from "@/components/grab/category-notice";
import { BlockFrame, type BlockState } from "@/components/grab/block-frame";
import type { CategoryTarget, EmptiedField, ParseWarning, SearchWindowSettings } from "@/lib/api/types";
import { blockAttention, categoryUndetermined, FORM_BLOCKS, type FormBlock } from "@/lib/grab/attention";
import { parsePostDay, formatPostDay } from "@/lib/dates";
import {
  WARNING_HINT_KEYS,
  isPostTimeUtc,
  setPostTimeUtc,
  validateForm,
  type FormField,
  type GrabFormValues,
} from "@/lib/grab/form";
import { DEFAULT_SEARCH_WINDOW } from "@/lib/settings/form";
import { normalizePostTime, parsePostTime, searchWindowHint, searchWindowLines } from "@/lib/grab/time";
import { useI18n } from "@/lib/i18n/provider";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { issueMessage } from "@/lib/issue-messages";

interface GrabFormProps {
  values: GrabFormValues;
  onChange(values: GrabFormValues): void;
  warnings: ParseWarning[];
  /** The fields come from a screenshot: the warning on a password read by OCR says so. */
  fromScreenshot?: boolean;
  /** Subject as parsed (null before any parse): the character check lasts while it is unchanged. */
  parsedSubject?: string | null;
  launching: boolean;
  /** Launch is blocked for another reason (OCR in progress). */
  blocked: boolean;
  /** "Jump the queue": the entry is processed right after the one in progress. */
  priority: boolean;
  onPriorityChange(priority: boolean): void;
  /** The failed launch request, described in the active language at render time. */
  problem: { error: unknown } | null;
  onSubmit(): void;
  /** Saved search window margins (R4.9); the defaults when the settings could not be read. */
  searchWindow?: SearchWindowSettings;
  /**
   * Dynamic layout after a source (ADR 0018): the blocks listed first and the blocks the source
   * filled. Null for a manual entry (usual order, no marks).
   */
  layout?: { first: FormBlock[]; detected: FormBlock[] } | null;
  /** Fields the exclusions emptied (they need a check). */
  emptiedFields?: EmptiedField[];
}

/** Variants of the password warnings for a screenshot: the text recognition may misread. */
const OCR_WARNING_HINT_KEYS = {
  password_from_label: "warning.password_from_label_ocr",
  password_from_nzblnk: "warning.password_from_nzblnk_ocr",
} as const satisfies Partial<Record<ParseWarning, PlainMessageKey>>;

const MISSING_FIELD_KEYS: Record<FormField, PlainMessageKey> = {
  subject: "grab.form.missing.subject",
  groups: "grab.form.missing.groups",
  title: "grab.form.missing.title",
  postDate: "grab.form.missing.postDate",
  postTime: "grab.form.missing.postTime",
  categoryLabel: "grab.form.missing.categoryLabel",
  referencePassword: "grab.form.missing.referencePassword",
};

export function GrabForm({
  values,
  onChange,
  warnings,
  fromScreenshot = false,
  parsedSubject = null,
  launching,
  blocked,
  priority,
  onPriorityChange,
  problem,
  onSubmit,
  searchWindow = DEFAULT_SEARCH_WINDOW,
  layout = null,
  emptiedFields = [],
}: GrabFormProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [revealed, setRevealed] = React.useState(false);
  const errors = validateForm(values, new Date());
  const missing = (Object.keys(errors) as FormField[]).map((f) => t(MISSING_FIELD_KEYS[f]));
  const valid = missing.length === 0;
  const showCharCheck =
    warnings.includes("subject_ambiguous_characters") &&
    parsedSubject !== null &&
    values.subject === parsedSubject &&
    values.subject !== "";
  // Which errors to display inline: only for fields the user has already touched or filled.
  const [touched, setTouched] = React.useState<Set<FormField>>(new Set());

  const set = <K extends keyof GrabFormValues>(key: K, value: GrabFormValues[K]) =>
    onChange({ ...values, [key]: value });
  const touch = (field: FormField) =>
    setTouched((current) => (current.has(field) ? current : new Set(current).add(field)));
  const shown = (field: FormField) => (touched.has(field) ? errors[field] : undefined);

  // The password is hidden again whenever the field is emptied (after a launch).
  if (values.referencePassword === "" && revealed) setRevealed(false);

  const parsedDay = parsePostDay(values.postDate);
  const ageLine =
    values.postAge !== ""
      ? parsedDay
        ? t("grab.form.postAgeDate", {
            age: values.postAge,
            date: formatPostDay(parsedDay),
          })
        : t("grab.form.postAge", { age: values.postAge })
      : null;
  const parsedTime = parsePostTime(values.postTime);
  const tsBack = searchWindow.timestamp_hours_back;
  const tsForward = searchWindow.timestamp_hours_forward;
  const dayBack = searchWindow.day_hours_back;
  const dayForward = searchWindow.day_hours_forward;
  const timeRange =
    tsBack === tsForward
      ? t("grab.form.postTime.rangeSym", { hours: tsBack })
      : t("grab.form.postTime.rangeAsym", { back: tsBack, forward: tsForward });
  const dayRange =
    dayBack === dayForward
      ? t("grab.form.day.rangeSym", { hours: dayBack })
      : t("grab.form.day.rangeAsym", { back: dayBack, forward: dayForward });
  const utc = isPostTimeUtc(values, searchWindow.post_time_utc);
  const lines = parsedTime
    ? searchWindowLines(parsedDay, parsedTime, utc, new Date(), { back: tsBack, forward: tsForward })
    : null;
  // Under 24 h: one line for the browser zone (unless it is UTC) and one for UTC, never a sentence.
  const timeHint =
    parsedTime && lines && tsBack + tsForward < 24 ? (
      <>
        <span className="block">{t("grab.form.postTime.hintFrom")}</span>
        {lines.browser ? (
          <span className="block">{t("grab.form.postTime.hintLocal", lines.browser)}</span>
        ) : null}
        <span className="block">{t("grab.form.postTime.hintUtc", lines.utc)}</span>
      </>
    ) : parsedTime
      ? t("grab.form.postTime.hintWide", {
          ...searchWindowHint(parsedDay, parsedTime, new Date()),
          range: timeRange,
        })
      : t("grab.form.postTime.hintWithout", { range: dayRange });
  const problemText = problem ? describeProblem(problem.error, i18n) : null;
  // 409: the Usenet provider or the download client is not set up, nothing was queued: Settings is the fix.
  const needsSettings =
    problem !== null &&
    problem.error instanceof ApiError &&
    (problem.error.code === "usenet_not_configured" || problem.error.code === "client_not_configured");
  const msg = (field: FormField) => {
    const issue = shown(field);
    return issue ? issueMessage(issue, i18n) : null;
  };

  // Dynamic layout (ADR 0018): after a source, the blocks to fix or check come first (order fixed
  // when the source was read), the others after, marked "detected" when the source filled them.
  // A manual entry keeps the usual order without marks.
  // After a source only: a category the source did not give is to check, with a notice.
  const categoryUnknown = layout ? categoryUndetermined(layout.detected, values.categoryTarget) : false;
  const attention = layout ? blockAttention(errors, warnings, emptiedFields, categoryUnknown) : {};
  const firstSet = new Set(layout?.first ?? []);
  const groups: { key: string; heading: string | null; blocks: FormBlock[] }[] =
    layout && layout.first.length > 0
      ? [
          { key: "first", heading: t("grab.form.groups.first"), blocks: FORM_BLOCKS.filter((b) => firstSet.has(b)) },
          { key: "rest", heading: t("grab.form.groups.rest"), blocks: FORM_BLOCKS.filter((b) => !firstSet.has(b)) },
        ].filter((group) => group.blocks.length > 0)
      : [{ key: "all", heading: null, blocks: [...FORM_BLOCKS] }];
  const blockState = (block: FormBlock): BlockState => {
    if (!layout) return null;
    const need = attention[block];
    if (need) return need;
    return layout.detected.includes(block) ? "detected" : null;
  };

  function renderBlock(block: FormBlock): React.ReactNode {
    switch (block) {
      case "subject":
        return (
          <Field
            id="subject"
            label={t("grab.form.subject.label")}
            required
            hint={t("grab.form.subject.hint")}
            error={msg("subject")}
            describedByExtra={showCharCheck ? "subject-char-check" : undefined}
          >
            {(props) => (
              <>
                <Input
                  {...props}
                  className="font-mono"
                  name="subject"
                  autoComplete="off"
                  spellCheck={false}
                  value={values.subject}
                  onChange={(e) => set("subject", e.target.value)}
                  onBlur={() => touch("subject")}
                />
                {showCharCheck ? <CharacterCheck id="subject-char-check" subject={values.subject} /> : null}
              </>
            )}
          </Field>
        );
      case "groups":
        return (
          <GroupsField
            value={values.groups}
            onChange={(v) => {
              touch("groups");
              set("groups", v);
            }}
            error={shown("groups")}
          />
        );
      case "title":
        return (
          <Field id="title" label={t("grab.form.title.label")} hint={t("grab.form.title.hint")} error={msg("title")}>
            {(props) => (
              <Input
                {...props}
                className="font-mono"
                name="title"
                autoComplete="off"
                spellCheck={false}
                placeholder={values.subject}
                value={values.title}
                onChange={(e) => set("title", e.target.value)}
                onBlur={() => touch("title")}
              />
            )}
          </Field>
        );
      case "when":
        return (
          <div className="grid gap-5 sm:grid-cols-[3fr_2fr]">
            <Field
              id="post-date"
              label={t("grab.form.postDate.label")}
              required
              hint={ageLine ?? t("grab.form.postDate.hint")}
              error={msg("postDate")}
            >
              {(props) => (
                <Input
                  {...props}
                  name="post-date"
                  inputMode="numeric"
                  autoComplete="off"
                  placeholder={t("grab.form.postDate.placeholder")}
                  maxLength={10}
                  value={values.postDate}
                  onChange={(e) => set("postDate", e.target.value)}
                  onBlur={() => touch("postDate")}
                />
              )}
            </Field>
            <div className="flex flex-col gap-3">
            <Field id="post-time" label={t("grab.form.postTime.label")} hint={timeHint} error={msg("postTime")}>
              {(props) => (
                <Input
                  {...props}
                  className="font-mono"
                  type="text"
                  name="post-time"
                  inputMode="numeric"
                  autoComplete="off"
                  placeholder={t("grab.form.postTime.placeholder")}
                  maxLength={5}
                  value={values.postTime}
                  onChange={(e) => set("postTime", e.target.value)}
                  onBlur={() => {
                    set("postTime", normalizePostTime(values.postTime));
                    touch("postTime");
                  }}
                />
              )}
            </Field>
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-3">
                <Checkbox
                  id="post-time-utc"
                  checked={utc}
                  onCheckedChange={(checked) =>
                    onChange(setPostTimeUtc(values, checked === true, searchWindow.post_time_utc))
                  }
                  aria-describedby="post-time-utc-hint"
                />
                <Label htmlFor="post-time-utc">{t("grab.form.postTimeUtc.label")}</Label>
              </div>
              <p id="post-time-utc-hint" className="text-xs text-muted-foreground">
                {t("grab.form.postTimeUtc.hint")}
              </p>
            </div>
            </div>
          </div>
        );
      case "category":
        return (
          <div className="flex flex-col gap-2">
            <Field
              id="category-target"
              label={t("grab.form.category.label")}
              hint={
                values.categoryLabel !== ""
                  ? t("grab.form.category.hintForum", { label: values.categoryLabel })
                  : t("grab.form.category.hint")
              }
              describedByExtra={categoryUnknown ? "category-target-unknown" : undefined}
            >
              {(props) => (
                <NativeSelect
                  {...props}
                  name="category-target"
                  value={values.categoryTarget}
                  onChange={(e) => set("categoryTarget", e.target.value as CategoryTarget)}
                >
                  <option value="sonarr">Sonarr</option>
                  <option value="radarr">Radarr</option>
                  <option value="none">{t("common.categoryNone")}</option>
                </NativeSelect>
              )}
            </Field>
            {categoryUnknown ? <CategoryNotice id="category-target-unknown" /> : null}
          </div>
        );
      case "password":
        return (
          <ReferencePasswordField
            value={values.referencePassword}
            onChange={(v) => {
              touch("referencePassword");
              set("referencePassword", v);
            }}
            error={shown("referencePassword")}
            revealed={revealed}
            onRevealedChange={setRevealed}
          />
        );
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !launching && !blocked) onSubmit();
      }}
      noValidate
      aria-label={t("grab.form.aria")}
      className="flex flex-col gap-5"
    >
      {warnings.length > 0 ? (
        <Alert variant="warning" role="status" aria-label={t("grab.form.warningsAria")}>
          <p className="mb-1 font-semibold">{t("grab.form.warningsTitle")}</p>
          <ul className="list-disc space-y-1 pl-5">
            {warnings.map((warning) => (
              <li key={warning}>
                {t(
                  fromScreenshot && warning in OCR_WARNING_HINT_KEYS
                    ? OCR_WARNING_HINT_KEYS[warning as keyof typeof OCR_WARNING_HINT_KEYS]
                    : WARNING_HINT_KEYS[warning],
                )}
              </li>
            ))}
          </ul>
        </Alert>
      ) : null}

      <div className="flex min-w-0 flex-col gap-5">
        {groups.map((group) => (
          <div key={group.key} className="flex min-w-0 flex-col gap-4">
            {group.heading ? (
              <h3 className="text-sm font-semibold text-muted-foreground">{group.heading}</h3>
            ) : null}
            {group.blocks.map((block) => (
              <BlockFrame key={block} block={block} state={blockState(block)}>
                {renderBlock(block)}
              </BlockFrame>
            ))}
          </div>
        ))}

        {values.poster !== "" ? (
          <p className="text-sm text-muted-foreground">
            {i18n.rich(
              "grab.form.poster",
              {
                value: (text) => <span className="font-mono text-foreground">{text}</span>,
                note: (text) => <span className="text-xs">{text}</span>,
              },
              { poster: values.poster },
            )}
          </p>
        ) : null}
      </div>

      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-3">
          <Checkbox
            id="priority"
            checked={priority}
            onCheckedChange={(checked) => onPriorityChange(checked === true)}
            aria-describedby="priority-hint"
          />
          <Label htmlFor="priority">{t("grab.form.priority.label")}</Label>
        </div>
        <p id="priority-hint" className="text-xs text-muted-foreground">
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
        <Button
          type="submit"
          size="lg"
          disabled={!valid || launching || blocked}
          aria-describedby="launch-help"
        >
          <Rocket aria-hidden="true" />
          {launching ? t("grab.form.launching") : t("grab.form.launch")}
        </Button>
        <p id="launch-help" className="text-xs text-muted-foreground">
          {blocked
            ? t("grab.form.help.blocked")
            : valid
              ? t("grab.form.help.ready")
              : t("grab.form.help.missing", { fields: missing.join(", ") })}
        </p>
      </div>
    </form>
  );
}
