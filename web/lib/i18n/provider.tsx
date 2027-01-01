"use client";

import * as React from "react";

import {
  DEFAULT_LOCALE,
  ENGLISH,
  isLocale,
  LOCALE_STORAGE_KEY,
  translatorFor,
  type Locale,
  type TFunction,
  type Translator,
} from "./translate";

export interface I18nContextValue extends Translator {
  setLocale(locale: Locale): void;
}

// Outside a provider (isolated component tests) the UI is English and `setLocale` does nothing.
const I18nContext = React.createContext<I18nContextValue>({ ...ENGLISH, setLocale: () => undefined });

export function useI18n(): I18nContextValue {
  return React.useContext(I18nContext);
}

export function useT(): TFunction {
  return React.useContext(I18nContext).t;
}

/** Stored preference, or `null` when absent, invalid or when storage is unavailable. */
export function readStoredLocale(): Locale | null {
  try {
    const value = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return isLocale(value) ? value : null;
  } catch {
    return null;
  }
}

// The preference lives in `localStorage` (display preference only). It is read through
// `useSyncExternalStore`: the server/hydration snapshot is English, then React re-renders with the
// stored choice right after hydration (no hydration mismatch). The `storage` event keeps several
// tabs in sync. `memoryLocale` only holds the choice when the storage refuses writes.
let memoryLocale: Locale | null = null;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function getSnapshot(): Locale {
  return memoryLocale ?? readStoredLocale() ?? DEFAULT_LOCALE;
}

function getServerSnapshot(): Locale {
  return DEFAULT_LOCALE;
}

function changeLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
    memoryLocale = null;
  } catch {
    // Private mode / blocked storage: the choice lasts until the page is closed.
    memoryLocale = locale;
  }
  listeners.forEach((listener) => listener());
}

/**
 * Active language. The static export renders English; the stored choice is applied right after
 * hydration. `<html lang>` follows the active language.
 */
export function I18nProvider({ children }: { children: React.ReactNode }) {
  const locale = React.useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  React.useLayoutEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const value = React.useMemo<I18nContextValue>(
    () => ({ ...translatorFor(locale), setLocale: changeLocale }),
    [locale],
  );
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}
