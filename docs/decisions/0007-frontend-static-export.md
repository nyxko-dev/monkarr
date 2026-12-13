# 0007. Frontend: static export, client-side auth, in-memory state

## Context

The UI is a Next.js static export served by FastAPI on the same origin (no Node at runtime). A static export has no server code: no middleware, no server-side route guard, no cookies read at render time. The UI handles a secret (the reference password), raw OCR text and live logs, none of which may be persisted in the browser or injected as HTML. The CSP refuses inline styles (ADR 0006).

## Decision

- **Versions** (exact, `web/package.json`): Next.js 16.5.1, React 19.3.1, Tailwind CSS 4.3.5, TypeScript 6.0.3, ESLint 9.39.5, Vitest 5.1.2, Vite 8.4.2, Node 26. `eslint-config-next` 16.5.1 declares `typescript <6.1` and its plugins `eslint <=9`, which caps TypeScript and ESLint.
- **shadcn/ui** components are committed under `web/components/ui` (shadcn "new-york" conventions on top of the `radix-ui` package). No runtime fetch, no external origin; the fonts are bundled (ADR 0011).
- **Routing**: `/login`, `/grab` ("New download"), `/feeds` ("RSS feeds"), `/queue` ("Queue"), `/settings`, `/` (client redirect) and a `404.html`. `trailingSlash: false`, so `/login` is exported as `login.html`, which the FastAPI static resolver finds.
- **Auth guard on the client**: `AuthProvider` reads `GET /api/auth/session` once; `RequireAuth` redirects to `/login`. The CSRF token stays in a module variable (never in storage). A 401 anywhere calls the registered handler. This is a UX guard only: every API route enforces the session server-side.
- **No persistence in the browser** except the language preference (ADR 0010): no `localStorage`/`sessionStorage`/URL data for form values, OCR text or passwords. The state of the new download page (form, warnings, source text, screenshot) lives in a React provider above the page, so visiting another page keeps it; it is cleared by a successful "Add to queue". The reference password is dropped from that state when the request is accepted, and a new source clears it.
- **Untrusted text** (OCR output, pasted text, log lines, parser values, NZBGet messages) is only rendered as React text nodes: no `dangerouslySetInnerHTML`, no `innerHTML`.
- **No injected styles**: no `style={{…}}` in components; Radix's modal scroll lock injects a `<style>` element, so the account menu is a non-modal dropdown and `components/ui/dialog.tsx` is built on the native `<dialog>` element (`showModal()`: inert background, focus kept inside, Escape, `::backdrop`). Guard tests check both.
- **Client validation mirrors the server** (R1.1, R1.3, R1.5, R2, R4.4, R8.1, R10.6) and never adds a rule. The server stays the authority; its 422 details are shown in the UI language.
- **Clipboard**: non-blank text wins over an image when both are present; otherwise the image goes to OCR.
- **Connection tests** test the saved settings: the button is "Save and test" when the form has unsaved changes.
- **Wording and layout of the new download page**: the request joins the queue, is searched directly in the Usenet groups and its NZB is sent to NZBGet without further review, so the page is "New download" with two numbered panels, "① Source" (muted, optional) and "② Post details" (edged with the primary colour, it ends with "Add to queue").
- **Account menu**: the header holds one dropdown with the user name, the language choice, "Change password" and "About" (each opening a dialog) and "Sign out".
- **Logo**: `web/public/brand/*` (variants of `docs/assets/logo.png`) in the header, the login page and the icons metadata; plain `<img>` with explicit width/height (no image optimizer in an export). The accent colours follow the logo (orange primary, cyan focus ring) on a near-black background.

## Consequence

Scripts need `'unsafe-inline'` (or per-build hashes) in the CSP; styles do not (see `docs/architecture.md`, CSP findings). `web/scripts/check.sh` is the frontend quality gate and `web/scripts/smoke.sh` the integration smoke.
