/**
 * Registry of the UI languages: the only place to edit to add one (ADR 0010).
 *
 * To add a language: create `messages/<code>.json` (same nested keys as `en.json`, any subset of
 * them), import it here and add one entry to `LOCALES`. Missing messages are shown in English;
 * `complete: true` makes the tests fail on any missing message instead.
 */
import en from "./messages/en.json";
import fr from "./messages/fr.json";

/** English messages: the source of truth of the keys, the `{params}` and the `<tags>`. */
export type Messages = typeof en;

/** A translation: the same nested keys as English, any of them may be missing. */
export type Dictionary<M = Messages> = { readonly [K in keyof M]?: M[K] extends string ? string : Dictionary<M[K]> };

export interface LocaleDefinition {
  /** BCP 47 code, also used for `<html lang>` and the `Intl` formatters. */
  readonly code: string;
  /** Short label (picker abbreviation). */
  readonly short: string;
  /** Name of the language written in that language (never translated). */
  readonly name: string;
  readonly messages: Dictionary;
  /** A complete language must translate every message (enforced by the dictionary tests). */
  readonly complete: boolean;
}

export const LOCALES = [
  { code: "en", short: "EN", name: "English", messages: en, complete: true },
  { code: "fr", short: "FR", name: "Français", messages: fr, complete: true },
] as const satisfies ReadonlyArray<LocaleDefinition>;

export type Locale = (typeof LOCALES)[number]["code"];

/** English is the default and the fallback; there is no browser language detection (ADR 0010). */
export const DEFAULT_LOCALE: Locale = "en";

export const ENGLISH_MESSAGES: Messages = en;

export function isLocale(value: unknown): value is Locale {
  return LOCALES.some((locale) => locale.code === value);
}

export function localeDefinition(locale: Locale): LocaleDefinition {
  // `isLocale`-checked codes always have an entry; English is the safety net.
  return LOCALES.find((item) => item.code === locale) ?? LOCALES[0];
}
