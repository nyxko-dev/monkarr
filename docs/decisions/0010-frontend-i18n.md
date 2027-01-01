# 0010. Frontend internationalization: use-intl, JSON messages, one language registry

## Context

Every user-visible string of the UI goes through typed messages and exists in English and French; more languages must be easy to add. Only the French forum labels Monkarr parses stay as they appear on the forum, as data. The frontend is a static export (ADR 0007): no middleware, no server runtime, no locale routing (`/fr/...`), so the language can only be chosen in the browser. The API always answers in English with stable error codes.

## Decision

- **Languages**: English is the default and the fallback, French is available. **No browser language detection** (`navigator.language` is ignored): the user chooses.
- **Library: use-intl** (the core of next-intl, without its routing; pinned `4.16.2`), ICU message format: `{name}` arguments, `{n, number}` numbers formatted for the language, `<tag>…</tag>` rich text, plurals and selects per language. `lib/i18n/translate.ts` wraps it in the app's `Translator` (`t`, `rich`, `lookup`, `formatNumber`), so components and helpers do not depend on the library. Alternatives: i18next (larger, `{{param}}` and `<Trans>` syntax) and dependency-free dictionaries (no ICU plurals).
- **Messages in JSON**, one nested file per language (`lib/i18n/messages/<code>.json`), keys addressed by their dotted path; a key cannot be both a message and a group. `en.json` is the source of truth; `scripts/i18n.mts types` generates `en.d.json.ts` with literal types, so an unknown key or a wrong argument fails `tsc`, and a test fails when it is stale.
- **One registry** (`lib/i18n/locales.ts`): adding a language is one JSON file and one entry; `Locale`, `isLocale`, the pickers and the dictionary tests derive from it.
- **English fallback**: a translation may be partial; a missing or empty message is shown in English. A language flagged `complete` (English, French) must translate every message, enforced by the tests; `npm run i18n:missing` reports what the others miss.
- **Choice stored in `localStorage`** under `monkarr.locale`, applied on the next visits. It is a display preference only and the only thing the UI keeps in the browser. An invalid value falls back to English.
- **Pickers**: a native select labelled "Language" on the login page; language radio items in the account menu.
- **Hydration**: the export is rendered in English (`<html lang="en">`); the stored language is read through `useSyncExternalStore` (English server snapshot), so hydration never mismatches and the language applies right after hydration, before the first interaction. Every language is bundled, so this stays synchronous. An inline script to set the language before paint is rejected: it could only set `<html lang>`, not the text, and would add an inline script to the CSP findings.
- **`<html lang>`** follows the active language. The page title is "Monkarr" on every page, in every language; the exported description is English.
- **Formatting** is locale aware (`Intl.NumberFormat`, unit style for durations). The post date format stays `DD.MM.YYYY` (the binary's), labelled `JJ.MM.AAAA` in French. A number that must read as typed (input bounds, HTTP status) is passed as a string.
- **Errors keep the raw cause in state** and are described at render time, so a message on screen changes language with the UI. Server texts are never displayed: the UI maps their `code` to a message.
- **Guards**: a test fails on raw text in JSX outside the messages; the dictionary tests check, for every language, no key unknown to English, no empty message, the same arguments and tags as English, valid ICU, and completeness for a complete language.

## Consequence

Adding a string means editing `en.json` and the complete languages; adding a language means one JSON file and one registry entry (see `docs/architecture.md`). A user of another language sees one frame of English on the login page at each load (static HTML before hydration). use-intl and its ICU formatter add a few tens of KB. ICU rules apply to messages (a `'` before `{`, `}`, `#`, `|` or `<` escapes). The bundled fonts cover Latin scripts only (ADR 0011): another script uses the system fonts.
