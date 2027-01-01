/**
 * React-free translation core: typed `t`, rich text, runtime lookup and number formatting, built on
 * use-intl (ICU message format, ADR 0010). The languages live in `locales.ts`; the React side
 * (context, persisted choice) is in `provider.tsx`.
 */
import type { ReactNode } from "react";
import {
  createTranslator as createIntlTranslator,
  type AbstractIntlMessages,
  type ICUArgs,
  type MessageKeys,
  type NestedKeyOf,
  type NestedValueOf,
} from "use-intl/core";

import {
  ENGLISH_MESSAGES,
  localeDefinition,
  type Dictionary,
  type Locale,
  type Messages,
} from "./locales";

export { DEFAULT_LOCALE, isLocale, LOCALES, type Locale, type Messages } from "./locales";

/** `localStorage` key of the display preference (the only thing the UI stores in the browser). */
export const LOCALE_STORAGE_KEY = "monkarr.locale";

// --- Types -------------------------------------------------------------------------------------

/** Every message key: the dotted path of a message of `en.json` (`area.thing`). */
export type MessageKey = MessageKeys<Messages, NestedKeyOf<Messages>>;

type MessageText<K extends MessageKey> = NestedValueOf<Messages, K> & string;
type ArgTypes = { ICUArgument: string; ICUNumberArgument: number | bigint; ICUDateArgument: Date };

/** Keys of the messages that take no argument: they can be chosen at runtime among several. */
export type PlainMessageKey = {
  [K in MessageKey]: [keyof ICUArgs<MessageText<K>, ArgTypes>] extends [never] ? K : never;
}[MessageKey];

export type MessageParams = Record<string, string | number>;

/**
 * Typed translate function (use-intl): an unknown key or a missing/wrong argument fails `tsc`.
 * A plain `{name}` argument is a string; a number is written `{n, number}` in the message.
 */
export type TFunction = ReturnType<typeof createIntlTranslator<Messages, never>>;

/** Renderers for the `<tag>text</tag>` markers of a rich message. */
export type RichTags = Record<string, (chunks: ReactNode) => ReactNode>;

export interface Translator {
  locale: Locale;
  t: TFunction;
  /**
   * Rich message: `<tag>text</tag>` segments are rendered with `tags` (a tag without renderer is
   * shown as plain text), params are plain text and can never inject a tag.
   */
  rich(key: MessageKey, tags: RichTags, params?: MessageParams): ReactNode;
  /** Message of a key built at runtime (e.g. an API error code), `undefined` when unknown. */
  lookup(key: string, params?: MessageParams): string | undefined;
  formatNumber(value: number): string;
}

// --- Implementation ----------------------------------------------------------------------------

/**
 * Messages of a language over the English ones: a message missing from the translation is shown
 * in English (only a language marked `complete` is required to have them all).
 */
export function withEnglishFallback(base: AbstractIntlMessages, translation: Dictionary | AbstractIntlMessages): AbstractIntlMessages {
  const merged: AbstractIntlMessages = { ...base };
  for (const [key, value] of Object.entries(translation)) {
    const fallback = base[key];
    if (fallback === undefined) continue; // A key English does not have is never shown.
    if (typeof value === "string" && typeof fallback === "string") {
      if (value.trim() !== "") merged[key] = value;
    } else if (typeof value === "object" && value !== null && typeof fallback === "object") {
      merged[key] = withEnglishFallback(fallback, value as AbstractIntlMessages);
    }
  }
  return merged;
}

/** Own-property walk of a dotted key: inherited names (`constructor`…) never resolve. */
function resolve(messages: AbstractIntlMessages, key: string): string | undefined {
  let node: AbstractIntlMessages | string = messages;
  for (const part of key.split(".")) {
    if (typeof node === "string" || !Object.hasOwn(node, part)) return undefined;
    node = node[part]!;
  }
  return typeof node === "string" ? node : undefined;
}

const TAG_RE = /<(\w+)>/g;

type LooseFormat = (key: string, values?: Record<string, unknown>) => string;
type LooseRich = (key: string, values?: Record<string, unknown>) => ReactNode;

export function createTranslator(locale: Locale): Translator {
  const messages = withEnglishFallback(ENGLISH_MESSAGES, localeDefinition(locale).messages);
  const t = createIntlTranslator({ locale, messages: messages as Messages });
  const format = t as unknown as LooseFormat;
  const formatRich = t.rich as unknown as LooseRich;
  const numberFormat = new Intl.NumberFormat(locale);
  return {
    locale,
    t,
    rich(key, tags, params) {
      const renderers: RichTags = {};
      for (const [, tag] of (resolve(messages, key) ?? "").matchAll(TAG_RE)) {
        renderers[tag!] = tags[tag!] ?? ((chunks) => chunks);
      }
      return formatRich(key, { ...params, ...renderers });
    },
    lookup: (key, params) => (resolve(messages, key) === undefined ? undefined : format(key, params)),
    formatNumber: (value) => numberFormat.format(value),
  };
}

/** Translators are cheap but immutable: share one per locale. */
const TRANSLATORS = new Map<Locale, Translator>();
export function translatorFor(locale: Locale): Translator {
  let translator = TRANSLATORS.get(locale);
  if (!translator) {
    translator = createTranslator(locale);
    TRANSLATORS.set(locale, translator);
  }
  return translator;
}

/** English translator: the default of the pure helpers (`describeApiError(error)` …). */
export const ENGLISH: Translator = translatorFor("en");
