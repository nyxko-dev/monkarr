# 0016. Exclusion list applied to parsed values

## Context

Forum text, OCR output and RSS items carry noise that ends up in the extracted values (tags, emojis, words added by the forum, stray characters). One global list of words, characters or patterns must remove it from what Monkarr parses, without damaging the forum labels.

## Decision

1. **Settings section `exclusions`** = `{entries: [{pattern, regex}]}`; at most 100 entries; `pattern` 1 to 200 characters, no control character; a regex must compile (Python `re`, `IGNORECASE`) and must not match the empty string. Errors are located on `["body","exclusions","entries",<index>,"pattern"]` (types `exclusion_invalid_regex`, `exclusion_empty_match`, plus the length and count errors). Empty by default.
2. **Applied to**: subject, release, display title, each group and forum category label of the forum text/OCR parse, after label detection; subject, release, title, groups, category, language and subtitles of RSS items, after the field mapping (ADR 0015). **Never** to the reference password, dates, post age, poster, NZBLNK values or what the user types.
3. **How**: entries apply in list order, case ignored; an exact entry removes every occurrence of its text, a regex entry every match. Then runs of spaces are collapsed and the value is trimmed; a value no entry changed is returned as it was (a header with two spaces in a row is searched exactly). A value emptied by the exclusions stays empty: the forum parse adds the warning `field_emptied_by_exclusions` and lists the fields in `emptied_fields` (`subject`, `title`, `display_title`, `groups`, `category_label`; fields an NZBLNK supplies are not reported). A group that becomes empty or invalid is dropped.
4. **RSS**: the dedup key is computed from the values before the exclusions, so changing the list never turns a known item into a new one; a release left empty skips the item; the feed test shows the values as mapped, without the exclusions. A change of the list makes the next refresh of every feed ignore the cache and re-parse the items still in the feeds (stored values updated, queue status kept); queue entries already created keep their values.
5. **Safety**: patterns are only set by the authenticated admin, the inputs are bounded by the field length limits, and patterns are never logged with values.
6. **UI**: Settings > Parsing, section "Exclusions": an ordered editable list (pattern in mono, "Regular expression" checkbox, move up/down, remove, add) with client validation (length, count, JS `RegExp` compile as a hint; the server's Python compile is authoritative). The tab's test box (ADR 0017) shows the effect of unsaved exclusions on a pasted text.

## Consequence

Noise is removed once for every source, without touching the forum labels. A bad pattern can empty a value: the warning and the test box make it visible.
