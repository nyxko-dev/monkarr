"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { AliasItem } from "@/lib/settings/parsing";

interface AliasListEditorProps {
  /** Prefix of the element ids. */
  id: string;
  items: AliasItem[];
  onChange(items: AliasItem[]): void;
  /** Accessible name of the row `n` (1-based) and of its remove button. */
  rowLabel(n: number): string;
  removeLabel(n: number): string;
  addLabel: string;
  addText: string;
  emptyText: string | null;
  max: number;
  /** Row error messages by item key (already translated; shown after a save attempt). */
  itemErrors: Record<string, string>;
  listError: string | null;
  newItem(): AliasItem;
}

/** Ordered list of labels, one per line: aliases may contain commas, so each has its own input. */
export function AliasListEditor({
  id,
  items,
  onChange,
  rowLabel,
  removeLabel,
  addLabel,
  addText,
  emptyText,
  max,
  itemErrors,
  listError,
  newItem,
}: AliasListEditorProps) {
  const lastRef = React.useRef<HTMLInputElement | null>(null);
  const focusNext = React.useRef(false);
  // After an "add", the new (last) row takes the focus.
  React.useEffect(() => {
    if (focusNext.current) {
      focusNext.current = false;
      lastRef.current?.focus();
    }
  });

  return (
    <div className="flex flex-col gap-2">
      {items.length === 0 && emptyText ? <p className="text-sm text-muted-foreground">{emptyText}</p> : null}
      <ul className="flex flex-col gap-2">
        {items.map((item, index) => {
          const n = index + 1;
          const error = itemErrors[item.key];
          const errorId = error ? `${id}-${item.key}-error` : undefined;
          return (
            <li key={item.key} className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <Input
                  ref={index === items.length - 1 ? lastRef : undefined}
                  id={`${id}-${item.key}`}
                  aria-label={rowLabel(n)}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={errorId}
                  autoComplete="off"
                  spellCheck={false}
                  value={item.text}
                  onChange={(e) =>
                    onChange(items.map((other) => (other.key === item.key ? { ...other, text: e.target.value } : other)))
                  }
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={removeLabel(n)}
                  onClick={() => onChange(items.filter((other) => other.key !== item.key))}
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              </div>
              {error ? (
                <p id={errorId} className="text-xs font-medium text-destructive">
                  {error}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
      {listError ? (
        <p role="alert" className="text-xs font-medium text-destructive">
          {listError}
        </p>
      ) : null}
      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-label={addLabel}
          disabled={items.length >= max}
          onClick={() => {
            onChange([...items, newItem()]);
            focusNext.current = true;
          }}
        >
          <Plus aria-hidden="true" />
          {addText}
        </Button>
      </div>
    </div>
  );
}
