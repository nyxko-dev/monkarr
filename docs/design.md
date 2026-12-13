# Visual design guidelines

The look of the Monkarr interface and the rules that keep its pages consistent. The values live in the code (`web/app/globals.css`, `web/components/settings/settings-panel.tsx`); this page says how to use them.

## Theme

- Dark theme only (`color-scheme: dark`), colour tokens in `web/app/globals.css` (OKLCH), used through the Tailwind names (`bg-card`, `text-muted-foreground`, `border-primary/50`...). Never a raw colour in a component.
- **Primary** (orange, `--primary`): the main action of a page (one filled button), active items (menu, mobile tab pill), and the frame of the groups to fill (see below).
- **Ring** (cyan, `--ring`): keyboard focus only.
- **Success / warning / destructive**: alerts and status badges. Colour is never the only signal: an alert has a text, a badge a word or an icon.
- Radius: `rounded-xl` for frames and alerts, `rounded-lg` for cards inside a frame (one rule, one label list), `rounded-md` for inputs and buttons.

## Typography

- Atkinson Hyperlegible Next (text) and Mono (values), self-hosted (ADR 0011): `I` / `l` / `1` and `O` / `0` stay distinct.
- The mono font for every value to copy or compare: subjects, releases, groups, URLs, categories, sources of a mapping.
- Page title `text-2xl font-semibold`, frame or section title `text-base font-semibold`, intros and hints `text-sm` or `text-xs text-muted-foreground`.

## Frames: information outside, configuration inside

A page separates what it **explains** from what the user **fills in**.

- **Configuration frame** (`SettingsPanel` or `SETTINGS_PANEL`: `rounded-xl border border-primary/50 bg-card shadow-sm`, padding 4 / 5): holds the fields of one group, one frame per group. Examples: on the Usenet provider tab the frame starts at Host; on the NZBGet tab it starts after the intro; Categories has one frame for the NZBGet categories and one for the forum rules; the feed form has one frame for the general fields, one for the request (user agent, headers), one for Byparr and one for the field mapping.
- A group with its own title (forum rules, a Parsing section, the field mapping) keeps that title and its short explanation as the header **inside** its frame, like "② Post details" on the new download page.
- **Outside the frames**: the intro of the page or tab, the alerts about the whole page (for example the Usenet quota warning), the save and test buttons and the messages they produce.
- **Neutral frame** (`SETTINGS_ASIDE`: `rounded-xl border bg-muted/40`, no orange): help and test areas that do not save anything: the indexer setup help, the parsing test box, the mapping preview of a feed test. It is the look of "① Source" on the new download page.
- Inside a frame, repeated items (a category rule, the labels of one field) are `rounded-lg border bg-muted/40` cards, so they stand out from the frame's `bg-card`.
- A frame is a `div` or `section`. A `fieldset` with a `legend` is put **inside** a frame, never given the border itself (the browser draws a legend across the border).
- No collapsible section for configuration: a group is always expanded in its frame (the feed field mapping included). A link to a group (for example "Use these suggestions") scrolls to it.

## Layout and behaviour

- Side menu on large screens, main content with a maximum width per form (`max-w-2xl` for a connection form); below `sm` the Settings tabs are one row of pill badges that scrolls horizontally.
- Dialogs (About, Change password, confirmations) open from a button or a menu item, give the focus back to their trigger and are native `<dialog>` elements (ADR 0011: CSP without inline styles).
- Every visible text goes through the i18n dictionaries (English and French); no inline `style` attribute (the CSP refuses it, a test guards it).
