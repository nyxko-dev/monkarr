"use client";

import * as React from "react";

import { Field } from "@/components/field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage, type AnyIssue } from "@/lib/issue-messages";
import { secretDisplay } from "@/lib/settings/form";

interface SecretFieldProps {
  id: string;
  label: string;
  /** Whether the server holds a value (the value itself is never available). */
  configured: boolean;
  value: string;
  onChange(value: string): void;
  clear: boolean;
  onClearChange(clear: boolean): void;
  error?: AnyIssue | undefined;
  /** What the secret is, for the hints: a password (default) or an API key (SABnzbd). */
  secret?: "password" | "apiKey";
}

/**
 * Write-only secret input. Shows "••••• configured" when a secret is stored; an empty input
 * keeps it, typing replaces it, the explicit "Clear" action removes it.
 */
export function SecretField({
  id,
  label,
  configured,
  value,
  onChange,
  clear,
  onClearChange,
  error,
  secret = "password",
}: SecretFieldProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const display = secretDisplay(configured, { password: value, clearPassword: clear });
  const key = secret === "apiKey";
  return (
    <Field
      id={id}
      label={label}
      error={error ? issueMessage(error, i18n) : null}
      hint={
        display === "configured"
          ? (key ? t("secret.apiKey.hintKeep") : t("secret.hintKeep"))
          : display === "will_clear"
            ? (key ? t("secret.apiKey.hintClear") : t("secret.hintClear"))
            : display === "will_replace"
              ? (key ? t("secret.apiKey.hintReplace") : t("secret.hintReplace"))
              : (key ? t("secret.apiKey.hintNone") : t("secret.hintNone"))
      }
    >
      {(props) => (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <Input
            {...props}
            name={id}
            type="password"
            autoComplete="new-password"
            disabled={clear}
            placeholder={display === "configured" ? t("secret.configured") : ""}
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
          {configured ? (
            <div className="flex items-center gap-2">
              {display === "configured" ? (
                <span className="rounded-md border border-success/50 bg-success/10 px-2 py-1 text-xs whitespace-nowrap text-success">
                  {t("secret.configured")}
                </span>
              ) : null}
              {clear ? (
                <Button variant="outline" size="sm" onClick={() => onClearChange(false)}>
                  {t("secret.cancelClear")}
                </Button>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    onChange("");
                    onClearChange(true);
                  }}
                  aria-label={key ? t("secret.apiKey.clearAria") : t("secret.clearAria")}
                >
                  {t("secret.clear")}
                </Button>
              )}
            </div>
          ) : null}
        </div>
      )}
    </Field>
  );
}
