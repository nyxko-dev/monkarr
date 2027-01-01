"use client";

import * as React from "react";
import { RotateCcw } from "lucide-react";

import { Field } from "@/components/field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SETTINGS_PANEL } from "@/components/settings/settings-panel";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  appendSource,
  isRequiredField,
  MAPPING_FIELDS,
  MAPPING_HINT_KEYS,
  MAPPING_LABEL_KEYS,
  MAPPING_SECTION_ID,
  SOURCE_EXAMPLES,
  type MappingErrors,
  type MappingField,
  type MappingText,
} from "@/lib/rss/mapping";

const DATALIST_ID = "feed-mapping-sources";

interface MappingEditorProps {
  values: MappingText;
  onChange(field: MappingField, text: string): void;
  onReset(): void;
  /** Issues to show on the rows (client validation once shown, then server details). */
  errors: MappingErrors;
  /** Sources found by the last feed test (empty before any test). */
  suggestions: readonly string[];
}

/**
 * "Field mapping" section of the feed form (ADR 0015), always expanded in its own frame: one row per field with its
 * ordered, comma-separated sources, suggestions from the last test and a reset to the defaults.
 */
export function MappingEditor({ values, onChange, onReset, errors, suggestions }: MappingEditorProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const [active, setActive] = React.useState<MappingField>("subject");

  return (
    <section
      id={MAPPING_SECTION_ID}
      data-testid="feed-mapping"
      aria-labelledby={`${MAPPING_SECTION_ID}-heading`}
      className={SETTINGS_PANEL}
    >
      <h3 id={`${MAPPING_SECTION_ID}-heading`} className="text-base font-semibold">
        {t("feeds.mapping.legend")}
      </h3>
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">{t("feeds.mapping.intro")}</p>
        <div className="flex flex-col gap-2 text-sm">
          <p>{i18n.rich("feeds.mapping.syntax", { code: (text) => <code className="font-mono">{text}</code> })}</p>
          <p className="font-medium">{t("feeds.mapping.examples")}</p>
          <ul className="flex flex-wrap gap-2">
            {SOURCE_EXAMPLES.map((example) => (
              <li key={example}>
                <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{example}</code>
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground">{t("feeds.mapping.required")}</p>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          {MAPPING_FIELDS.map((field) => {
            const problem = errors[field];
            const message = problem
              ? problem.index === undefined
                ? issueMessage(problem.issue, i18n)
                : t("feeds.mapping.sourceN", { n: problem.index + 1, message: issueMessage(problem.issue, i18n) })
              : null;
            return (
              <Field
                key={field}
                id={`feed-mapping-${field}`}
                label={t(MAPPING_LABEL_KEYS[field])}
                required={isRequiredField(field)}
                hint={t(MAPPING_HINT_KEYS[field])}
                error={message}
              >
                {(props) => (
                  <Input
                    {...props}
                    name={`feed-mapping-${field}`}
                    className="font-mono"
                    list={DATALIST_ID}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={t("feeds.mapping.placeholder")}
                    value={values[field]}
                    onFocus={() => setActive(field)}
                    onChange={(e) => onChange(field, e.target.value)}
                  />
                )}
              </Field>
            );
          })}
        </div>

        <datalist id={DATALIST_ID}>
          {suggestions.map((source) => (
            <option key={source} value={source} />
          ))}
        </datalist>

        <div className="flex flex-col gap-2" data-testid="feed-mapping-suggestions">
          <p className="text-sm font-medium">{t("feeds.mapping.suggestions")}</p>
          {suggestions.length === 0 ? (
            <p className="text-xs text-muted-foreground">{t("feeds.mapping.suggestionsNone")}</p>
          ) : (
            <>
              <p className="text-xs text-muted-foreground">
                {t("feeds.mapping.suggestionsHelp", { field: t(MAPPING_LABEL_KEYS[active]) })}
              </p>
              <ul className="flex flex-wrap gap-2">
                {suggestions.map((source) => (
                  <li key={source}>
                    <Button
                      variant="outline"
                      size="sm"
                      className="font-mono text-xs"
                      aria-label={t("feeds.mapping.addSource", { source })}
                      onClick={() => onChange(active, appendSource(values[active], source))}
                    >
                      {source}
                    </Button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>

        <div>
          <Button variant="outline" onClick={onReset}>
            <RotateCcw aria-hidden="true" />
            {t("feeds.mapping.reset")}
          </Button>
        </div>
      </div>
    </section>
  );
}
