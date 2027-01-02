# 0015. Configurable mapping of RSS item fields, per feed

## Context

Forums name the elements of their RSS items differently, use namespaced elements (`nzb:subject`) or attributes (`enclosure@url`, Newznab-style `newznab:attr name="password" value="…"`). The feed configuration page must say which part of an item feeds each Monkarr/Newznab field.

## Decision

1. **Fields** (keys of the mapping, in this order) and defaults:

   | Key | Meaning | Required | Default sources |
   |---|---|---|---|
   | `subject` | name searched in the groups | yes | `filename` |
   | `release` | release name (Newznab title, NZB title) | yes | `release`, `title` |
   | `groups` | Usenet groups (all values of the first source that has any) | yes | `group` |
   | `password` | reference password (optional, never exposed, encrypted) | no | `password` |
   | `pub_date` | publication date (RFC 822, ISO 8601 also accepted) | yes | `pubDate` |
   | `title` | display title | no | `title` |
   | `guid` | identity for deduplication | no | `guid` |
   | `link` | item link (also a dedup fallback) | no | `link` |
   | `category` | forum category label | no | `category` |
   | `language` | language | no | `language` |
   | `subtitles` | subtitles | no | `subtitles` |
   | `size` | file size in bytes (bytes or a number with a unit; the first source that reads as a size wins) | no | `size`, `enclosure@length` |
   | `poster` | author of the post (a tie-breaker when several posts match the name, ADR 0002; read as is, never changed by the exclusions, ADR 0016) | no | `author`, `dc:creator` |

   "Required" means the field must have at least one source; an item may still lack the value. An item without subject, groups or date is stored but fails when grabbed (`item_incomplete`, `no_post_date`).

2. **Source syntax** (one string, at most 200 characters, at most 5 sources per field), matched against the **direct children** of `<item>`: `[prefix:]name` → text of the element; `[prefix:]name@attr` → value of an attribute; optional filter `[prefix:]name[attr=value]` (e.g. `newznab:attr[name=password]@value`). Grammar: `^(?:([A-Za-z_][\w.-]*):)?([A-Za-z_][\w.-]*)(?:\[([A-Za-z_][\w.-]*)=([^\]]{1,100})\])?(?:@([A-Za-z_][\w.-]*))?$`. A prefix is resolved with the namespace declarations of the document (an unknown prefix matches nothing; a name without prefix matches only an element without namespace). Sources are tried in order and the first non-empty value wins; for `groups`, every matching element of that source is taken, split on commas and whitespace, deduplicated and normalized.
3. **Storage and API**: column `rss_feeds.mapping` (JSON, NULL = default mapping; the default is stored as NULL). `Feed.mapping` always returns the effective mapping with its 13 keys (the optional `size` reads the file size, advertised to Newznab only when known). `FeedWrite.mapping` is optional (absent: defaults on create, unchanged on update) and, when given, contains every key; errors are located on `["body","mapping",<field>]` (or `<field>, <index>`) with codes `mapping_required`, `mapping_invalid_source`, `mapping_too_many_sources`. Changing the mapping makes the next refresh fetch the feed even inside the cache duration and re-parse the items still in the feed (stored values updated, queue status kept).
4. **Secrets**: the password sources are removed from the stored `raw_xml` (element, or attribute of the matched element): the password is never stored in clear, wherever it sits.
5. **Test**: `POST /api/rss/feeds/test` takes the mapping of the form and answers, besides the first items, `available_sources` (distinct candidate sources seen in the first 20 items: qualified element names, `name@attr`, and `name[attr=value]@other` for elements carrying a `name`-like attribute such as `newznab:attr`; at most 100, sorted) and, for each item, `fields` (password as `true`/`false`, groups as a list), `matched` (the source that produced each value) and `missing` (required fields without value). The UI shows a **mapping preview**: one row per field with the source used and the values of the first items, missing required values highlighted.

## Consequence

Forums with other element names, namespaces or Newznab-style attributes work without code change. A wrong mapping is visible before saving (test) and after (entries failing with `item_incomplete` / `no_post_date`). Only direct children of `<item>` are reachable (no deep paths, no extraction from a description): enough for the RSS dialects seen, simpler to validate.
