"use client";

import { Languages } from "lucide-react";

import { NativeSelect } from "@/components/ui/native-select";
import { useI18n } from "@/lib/i18n/provider";
import { isLocale, LOCALES } from "@/lib/i18n/translate";

/**
 * Language choice of the login page: a native `<select>` labelled "Language", so it scales to any
 * number of languages and stays keyboard and screen-reader operable. Each option is the name of
 * its language written in that language (and tagged with `lang`).
 */
export function LanguagePicker() {
  const { locale, setLocale, t } = useI18n();
  return (
    <label className="flex items-center gap-2 text-sm text-muted-foreground">
      <Languages aria-hidden="true" className="size-4" />
      <span className="sr-only">{t("language.label")}</span>
      <NativeSelect
        value={locale}
        onChange={(event) => {
          if (isLocale(event.target.value)) setLocale(event.target.value);
        }}
        className="h-8 w-auto py-1"
      >
        {LOCALES.map((item) => (
          <option key={item.code} value={item.code} lang={item.code}>
            {item.name}
          </option>
        ))}
      </NativeSelect>
    </label>
  );
}
