# 0011. Self-hosted hyperlegible fonts and character check

## Context

Subjects and release names must be compared character by character with the forum, and screenshots are read by OCR. In common sans-serif fonts `I` (uppercase i), `l` (lowercase L) and `1`, or `O` and `0`, look alike. The application makes no external request and its CSP is `default-src 'self'` without a `font-src` directive (ADR 0006), so no CDN font can be used. Atkinson Hyperlegible (Braille Institute, OFL-1.1) is designed for character differentiation and is available as npm packages (`@fontsource-variable/atkinson-hyperlegible-next` and `-mono`, 5.3.1).

## Decision

- Install both packages with exact versions and import their `wght.css` (Latin subsets, no italics) in `app/layout.tsx`: Next bundles the woff2 files in the static export, served from the same origin.
- `--font-sans` is Atkinson Hyperlegible Next and `--font-mono` Atkinson Hyperlegible Mono, with the system stacks as fallback.
- Every value to check character by character uses `font-mono` (subject, release, groups, reference password, raw source, queue values, NZBGet category).
- When the parser flags `subject_ambiguous_characters` (R3.11), the form shows a character check under the subject (mono font, each `I`, `i`, `L`, `l`, `0`, `O` and `o` highlighted and named for screen readers) until the subject is edited.

## Consequence

About 80 KB of woff2 in the image; no external request, no CSP change, no `data:` URI. The fonts load with `font-display: swap`: the fallback stack shows briefly on first load. A future CSP change (for example adding `font-src`) must keep `'self'`.
