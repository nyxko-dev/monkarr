"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import {
  emptyExclusionItem,
  MAX_EXCLUSIONS,
  type ExclusionItem,
  type ParsingErrors,
} from "@/lib/settings/parsing";

interface ExclusionListEditorProps {
  items: ExclusionItem[];
  onChange(items: ExclusionItem[]): void;
  errors: ParsingErrors;
  /** Blocking errors are shown only after a save or a test attempt. */
  showErrors: boolean;
}

/** Ordered exclusions: a pattern in mono, a "regular expression" checkbox, move, remove, add. */
export function ExclusionListEditor({ items, onChange, errors, showErrors }: ExclusionListEditorProps) {
  const i18n = useI18n();
  const { t } = i18n;

  function patch(key: string, change: Partial<ExclusionItem>) {
    onChange(items.map((item) => (item.key === key ? { ...item, ...change } : item)));
  }
  function move(index: number, delta: -1 | 1) {
    const next = [...items];
    const a = next[index];
    const b = next[index + delta];
    if (!a || !b) return;
    next[index] = b;
    next[index + delta] = a;
    onChange(next);
  }

  const listIssue = errors.lists.exclusions;
  return (
    <div className="flex flex-col gap-3">
      {items.length === 0 ? <p className="text-sm text-muted-foreground">{t("parsing.exclusions.none")}</p> : null}
      <ul className="flex flex-col gap-3">
        {items.map((item, index) => {
          const n = index + 1;
          const issue = showErrors ? errors.items[item.key] : undefined;
          const hint = item.regex ? errors.hints[item.key] : undefined;
          const noteId = `exclusion-${item.key}-note`;
          return (
            <li key={item.key} className="rounded-lg border bg-card p-3">
              <div className="flex flex-wrap items-center gap-3">
                <Input
                  aria-label={t("parsing.exclusions.pattern", { n })}
                  aria-invalid={issue ? true : undefined}
                  aria-describedby={issue || hint ? noteId : undefined}
                  className="min-w-48 flex-1 font-mono"
                  autoComplete="off"
                  spellCheck={false}
                  value={item.pattern}
                  onChange={(e) => patch(item.key, { pattern: e.target.value })}
                />
                <div className="flex items-center gap-2">
                  <Checkbox
                    id={`exclusion-${item.key}-regex`}
                    aria-label={t("parsing.exclusions.regexOf", { n })}
                    checked={item.regex}
                    onCheckedChange={(checked) => patch(item.key, { regex: checked === true })}
                  />
                  <Label htmlFor={`exclusion-${item.key}-regex`}>{t("parsing.exclusions.regex")}</Label>
                </div>
                <div className="flex gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("parsing.exclusions.up", { n })}
                    disabled={index === 0}
                    onClick={() => move(index, -1)}
                  >
                    <ArrowUp aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("parsing.exclusions.down", { n })}
                    disabled={index === items.length - 1}
                    onClick={() => move(index, 1)}
                  >
                    <ArrowDown aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("parsing.exclusions.remove", { n })}
                    onClick={() => onChange(items.filter((other) => other.key !== item.key))}
                  >
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
              </div>
              {issue ? (
                <p id={noteId} className="mt-1 text-xs font-medium text-destructive">
                  {issueMessage(issue, i18n)}
                </p>
              ) : hint ? (
                <p id={noteId} className="mt-1 text-xs text-muted-foreground">
                  {hint === "invalid_regex" ? t("parsing.exclusions.hintInvalid") : t("parsing.exclusions.hintEmpty")}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
      {showErrors && listIssue ? (
        <p role="alert" className="text-xs font-medium text-destructive">
          {issueMessage(listIssue, i18n)}
        </p>
      ) : null}
      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={items.length >= MAX_EXCLUSIONS}
          onClick={() => onChange([...items, emptyExclusionItem()])}
        >
          <Plus aria-hidden="true" />
          {t("parsing.exclusions.add")}
        </Button>
      </div>
    </div>
  );
}
