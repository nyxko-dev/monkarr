"use client";

import * as React from "react";
import { Eye, EyeOff } from "lucide-react";

import { Field } from "@/components/field";
import { ProblemAlert } from "@/components/problem-alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { SETTINGS_ASIDE } from "@/components/settings/settings-panel";
import { previewParsing } from "@/lib/api/endpoints";
import type {
  CategoryTarget,
  EmptiedField,
  ExclusionSettings,
  LabelSettings,
  ParsedFields,
} from "@/lib/api/types";
import { WARNING_HINT_KEYS } from "@/lib/grab/form";
import type { PlainMessageKey } from "@/lib/i18n/translate";
import { useI18n } from "@/lib/i18n/provider";

const MAX_TEXT_LENGTH = 20_000;

const EMPTIED_NAMES: Record<EmptiedField, PlainMessageKey> = {
  subject: "parsing.result.subject",
  title: "parsing.result.title",
  display_title: "parsing.result.display_title",
  groups: "parsing.result.groups",
  category_label: "parsing.result.category_label",
};

interface ParsingTestBoxProps {
  /** Unsaved labels and exclusions of the form, or null (and the errors shown) when invalid. */
  prepare(): { labels: LabelSettings; exclusions: ExclusionSettings } | null;
}

type TestState =
  | { phase: "idle" }
  | { phase: "running" }
  | { phase: "done"; fields: ParsedFields; password: string | null }
  | { phase: "failed"; error: unknown };

/** Paste a text, see the fields the unsaved labels and exclusions give (nothing is saved). */
export function ParsingTestBox({ prepare }: ParsingTestBoxProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [text, setText] = React.useState("");
  const [state, setState] = React.useState<TestState>({ phase: "idle" });
  const [blocked, setBlocked] = React.useState(false);
  const [missingText, setMissingText] = React.useState(false);

  async function run() {
    setMissingText(false);
    if (text.trim() === "") {
      setMissingText(true);
      return;
    }
    const unsaved = prepare();
    setBlocked(unsaved === null);
    if (unsaved === null) return;
    setState({ phase: "running" });
    try {
      const response = await previewParsing({ text, ...unsaved });
      setState({
        phase: "done",
        fields: response.fields,
        password: response.reference_password ?? null,
      });
    } catch (error) {
      setState({ phase: "failed", error });
    }
  }

  const targets: Record<CategoryTarget, string> = {
    sonarr: "Sonarr",
    radarr: "Radarr",
    none: t("common.categoryNone"),
  };

  return (
    <div className={SETTINGS_ASIDE}>
      <fieldset className="flex flex-col gap-3">
        <legend className="text-base font-semibold">{t("parsing.test.legend")}</legend>
        <p className="text-sm text-muted-foreground">{t("parsing.test.intro")}</p>
        <Field
          id="parsing-test-text"
          label={t("parsing.test.label")}
          error={missingText ? t("issue.required") : null}
        >
          {(props) => (
            <Textarea
              {...props}
              rows={6}
              maxLength={MAX_TEXT_LENGTH}
              spellCheck={false}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          )}
        </Field>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" variant="outline" disabled={state.phase === "running"} onClick={() => void run()}>
            {state.phase === "running" ? t("parsing.test.running") : t("parsing.test.run")}
          </Button>
          {blocked ? (
            <p role="alert" className="text-xs font-medium text-destructive">
              {t("parsing.test.fix")}
            </p>
          ) : null}
        </div>
        {state.phase === "failed" ? <ProblemAlert error={state.error} /> : null}
        {state.phase === "done" ? <TestResult fields={state.fields} password={state.password} targets={targets} /> : null}
      </fieldset>
    </div>
  );
}

interface TestResultProps {
  fields: ParsedFields;
  /** Reference password the labels give (R3.6); shown masked, never echoed in the page text. */
  password: string | null;
  targets: Record<CategoryTarget, string>;
}

function TestResult({ fields, password, targets }: TestResultProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [revealed, setRevealed] = React.useState(false);
  const rows: Array<[PlainMessageKey, string | null]> = [
    ["parsing.result.subject", fields.subject],
    ["parsing.result.title", fields.title],
    ["parsing.result.display_title", fields.display_title],
    ["parsing.result.groups", fields.groups.length > 0 ? fields.groups.join(", ") : null],
    ["parsing.result.category_label", fields.category_label],
    ["parsing.result.category_target", fields.category_target ? targets[fields.category_target] : null],
    ["parsing.result.languages", fields.languages],
    ["parsing.result.poster", fields.poster],
    ["parsing.result.post_age", fields.post_age],
    ["parsing.result.post_date", fields.post_date],
    ["parsing.result.post_time", fields.post_time],
  ];
  const emptied = (fields.emptied_fields ?? []).map((name) => t(EMPTIED_NAMES[name])).join(", ");
  return (
    <div className="flex flex-col gap-3" aria-live="polite">
      <table className="w-full text-sm" aria-label={t("parsing.test.result")}>
        <thead>
          <tr className="border-b text-left">
            <th scope="col" className="py-1 pr-4 font-medium">
              {t("parsing.test.field")}
            </th>
            <th scope="col" className="py-1 font-medium">
              {t("parsing.test.value")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, value]) => (
            <tr key={key} className="border-b last:border-0">
              <th scope="row" className="py-1 pr-4 text-left font-normal text-muted-foreground">
                {t(key)}
              </th>
              <td className="py-1 font-mono break-all">
                {value ? value : <span className="font-sans text-muted-foreground italic">{t("parsing.test.empty")}</span>}
              </td>
            </tr>
          ))}
          <tr className="border-b last:border-0">
            <th scope="row" className="py-1 pr-4 text-left font-normal text-muted-foreground">
              {t("parsing.result.password")}
            </th>
            <td className="py-1 font-mono break-all">
              {password ? (
                <span className="flex items-center gap-2">
                  <span data-testid="test-password">{revealed ? password : "•".repeat(8)}</span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-pressed={revealed}
                    aria-label={revealed ? t("parsing.test.password.hide") : t("parsing.test.password.show")}
                    onClick={() => setRevealed((current) => !current)}
                  >
                    {revealed ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
                  </Button>
                </span>
              ) : (
                <span className="font-sans text-muted-foreground italic">{t("parsing.test.empty")}</span>
              )}
            </td>
          </tr>
        </tbody>
      </table>
      <div>
        <p className="text-sm font-medium">{t("parsing.test.warnings")}</p>
        {fields.warnings.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("parsing.test.noWarnings")}</p>
        ) : (
          <ul className="list-disc pl-5 text-sm">
            {fields.warnings.map((warning) => (
              <li key={warning}>{t(WARNING_HINT_KEYS[warning])}</li>
            ))}
          </ul>
        )}
        {emptied ? <p className="mt-1 text-sm">{t("parsing.test.emptied", { fields: emptied })}</p> : null}
      </div>
    </div>
  );
}
