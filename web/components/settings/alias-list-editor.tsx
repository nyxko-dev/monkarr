"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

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
  /** Labels of the move buttons of the row `n` (1-based); absent when the order does not matter. */
  moveLabels?: { up(n: number): string; down(n: number): string };
  /** One-line hint under the list. */
  hint?: string;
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
  moveLabels,
  hint,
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

  function move(index: number, delta: -1 | 1) {
    const next = [...items];
    const a = next[index];
    const b = next[index + delta];
    if (!a || !b) return;
    next[index] = b;
    next[index + delta] = a;
    onChange(next);
  }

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
                {moveLabels ? (
                  <>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={moveLabels.up(n)}
                      title={moveLabels.up(n)}
                      disabled={index === 0}
                      onClick={() => move(index, -1)}
                    >
                      <ArrowUp aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={moveLabels.down(n)}
                      title={moveLabels.down(n)}
                      disabled={index === items.length - 1}
                      onClick={() => move(index, 1)}
                    >
                      <ArrowDown aria-hidden="true" />
                    </Button>
                  </>
                ) : null}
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
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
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
