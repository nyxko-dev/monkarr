"use client";

import * as React from "react";

import { Field } from "@/components/field";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage, type AnyIssue } from "@/lib/issue-messages";
import { parseGroupsInput } from "@/lib/validation";

interface GroupsFieldProps {
  value: string;
  onChange(value: string): void;
  error?: AnyIssue | undefined;
  disabled?: boolean;
}

/** Multiline groups input with the normalized list (`a.b.x` → `alt.binaries.x`) shown as chips. */
export function GroupsField({ value, onChange, error, disabled }: GroupsFieldProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const parsed = parseGroupsInput(value);

  function normalizeOnBlur() {
    // Rewrite the field with the normalized names; invalid tokens are kept for the user to fix.
    if (parsed.groups.length === 0 && parsed.invalid.length === 0) return;
    const next = [...parsed.groups, ...parsed.invalid].join("\n");
    if (next !== value) onChange(next);
  }

  return (
    <Field
      id="groups"
      label={t("grab.groups.label")}
      required
      hint={t("grab.groups.hint")}
      error={error ? issueMessage(error, i18n) : null}
    >
      {(props) => (
        <>
          <Textarea
            {...props}
            className="font-mono"
            name="groups"
            rows={3}
            spellCheck={false}
            autoCapitalize="none"
            disabled={disabled}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onBlur={normalizeOnBlur}
          />
          {parsed.groups.length + parsed.invalid.length > 0 ? (
            <ul aria-label={t("grab.groups.recognizedAria")} className="flex flex-wrap gap-2">
              {parsed.groups.map((group) => (
                <li key={group}>
                  <Badge variant="secondary" className="font-mono">
                    {group}
                  </Badge>
                </li>
              ))}
              {parsed.invalid.map((token) => (
                <li key={`invalid-${token}`}>
                  <Badge variant="destructive" className="font-mono">
                    {token}
                    <span className="sr-only"> {t("grab.groups.invalid")}</span>
                  </Badge>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
    </Field>
  );
}
