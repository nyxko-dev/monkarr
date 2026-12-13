"use client";

import * as React from "react";
import { Eye, EyeOff, ShieldAlert } from "lucide-react";

import { Field } from "@/components/field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage, type AnyIssue } from "@/lib/issue-messages";

interface PasswordFieldProps {
  value: string;
  onChange(value: string): void;
  error?: AnyIssue | undefined;
  disabled?: boolean;
  revealed: boolean;
  onRevealedChange(revealed: boolean): void;
}

/**
 * The reference password: separate, visually prominent, optional, never prefilled, never stored.
 * The reveal toggle lets the user proofread it before launching.
 */
export function ReferencePasswordField({
  value,
  onChange,
  error,
  disabled,
  revealed,
  onRevealedChange,
}: PasswordFieldProps) {
  const i18n = useI18n();
  const { t } = i18n;
  return (
    <section
      aria-labelledby="reference-password-title"
      className="rounded-xl border-2 border-warning bg-warning/10 p-4"
    >
      <h2 id="reference-password-title" className="flex items-center gap-2 text-base font-semibold">
        <ShieldAlert aria-hidden="true" className="size-5 text-warning" />
        {t("grab.password.title")}
      </h2>
      <p className="mt-1 mb-3 text-sm">
        {i18n.rich("grab.password.note", { strong: (text) => <strong>{text}</strong> })}
      </p>
      <Field
        id="reference-password"
        label={t("grab.password.title")}
        error={error ? issueMessage(error, i18n) : null}
      >
        {(props) => (
          <div className="flex gap-2">
            <Input
              {...props}
              name="reference-password"
              type={revealed ? "text" : "password"}
              autoComplete="off"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              data-1p-ignore
              data-lpignore="true"
              className="font-mono"
              disabled={disabled}
              value={value}
              onChange={(e) => onChange(e.target.value)}
            />
            <Button
              variant="outline"
              size="icon"
              aria-label={revealed ? t("grab.password.hide") : t("grab.password.show")}
              aria-pressed={revealed}
              onClick={() => onRevealedChange(!revealed)}
              disabled={disabled}
            >
              {revealed ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
            </Button>
          </div>
        )}
      </Field>
    </section>
  );
}
