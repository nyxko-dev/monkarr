"use client";

import { useI18n } from "@/lib/i18n/provider";

/** Characters the user must check, with the key of their spoken name (rule R3.11). */
const AMBIGUOUS: Record<
  string,
  | "grab.charCheck.upperI"
  | "grab.charCheck.lowerI"
  | "grab.charCheck.upperL"
  | "grab.charCheck.lowerL"
  | "grab.charCheck.zero"
  | "grab.charCheck.upperO"
  | "grab.charCheck.lowerO"
> = {
  I: "grab.charCheck.upperI",
  i: "grab.charCheck.lowerI",
  L: "grab.charCheck.upperL",
  l: "grab.charCheck.lowerL",
  "0": "grab.charCheck.zero",
  O: "grab.charCheck.upperO",
  o: "grab.charCheck.lowerO",
};

/**
 * Renders the subject in the mono font with every `I`, `i`, `L`, `l`, `0` (zero), `O` and `o`
 * highlighted: OCR confuses them (rule R3.11).
 */
export function CharacterCheck({ id, subject }: { id: string; subject: string }) {
  const { t } = useI18n();
  return (
    <p id={id} className="text-xs text-muted-foreground">
      <span className="mr-2 font-medium">{t("grab.charCheck.label")}</span>
      <span className="font-mono text-sm break-all" data-testid="char-check">
        {Array.from(subject).map((char, index) =>
          char in AMBIGUOUS ? (
            <mark
              key={index}
              data-testid="char-ambiguous"
              className="rounded-sm bg-warning px-0.5 font-bold text-background"
            >
              {char}
              <span className="sr-only">
                {" "}
                ({t(AMBIGUOUS[char]!)})
              </span>
            </mark>
          ) : (
            <span key={index}>{char}</span>
          ),
        )}
      </span>
    </p>
  );
}
