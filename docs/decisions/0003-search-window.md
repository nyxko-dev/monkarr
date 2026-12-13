# 0003. Search window: mandatory post day, optional post time, configurable margins

## Context

The nzb-monkey-go direct search does not search by name: it reads the headers of every article of each group in a time window, then looks for the subject. Without `--date` it does not search at all. `--date` accepts a day `DD.MM.YYYY` (midnight in the process time zone, the binary adds the 24 h of that day) or a Unix timestamp; the window is `date - hours` to `date + forward_hours` (ADR 0002). Forum posts give an age (« 41 jours, 07h00m »), a date, sometimes a time; an NZBLNK may carry a day or a timestamp. The browser knows the user's time zone, the server does not.

## Decision

- **The post day is mandatory**, `DD.MM.YYYY`. The parser deduces it from the post age (UTC day of `now - age`); an NZBLNK `d` or a date label wins over the age.
- **The post time is optional.** The browser converts its local date and time into `post_timestamp` (Unix seconds, UTC), sent with the request. With a timestamp the binary gets `--date <timestamp>`; without, `--date DD.MM.YYYY`.
- The parser also proposes a time: `post_timestamp` (NZBLNK Unix `d`, exact; or `now - age` rounded down to the minute, flagged `post_time_from_age`) and `post_time` (`HH:MM` of a date label, without time zone, read by the browser in its own zone). Priority: NZBLNK timestamp, then label time, then age. A label or NZBLNK day without time keeps its day and only takes the age timestamp if within one day of it.
- **Validation**: the timestamp must match the binary's range (422 `post_timestamp_out_of_range`), be at most one hour ahead of the server clock (400 `post_date_in_future`, the code of a future day), and its UTC day must be at most one day from `post_date` (422 `post_timestamp_mismatch`).
- The binary runs with `TZ=UTC`.
- **Margins are settings** (section `search_window`, Settings > nzb-monkey-go): with a post time `timestamp_hours_back` / `timestamp_hours_forward` (default 1 / 1), day only `day_hours_back` / `day_hours_forward` (default 6 / 6). Hours before: 1 to 168 (0 is refused because the binary turns it into 12); hours after: 0 to 168. One week caps the headers one search may scan. They are read when the run starts and written as `hours` / `forward_hours`. A missing value reads as its default.

## Consequence

No search can start without a post day. A day-only search scans 36 h (day − 6 h to day + 30 h) and does not miss a post because of an imprecise age or a time zone shift; a search with a time scans 2 h, faster and lighter for the provider, but a wrong time (an age only gives an estimate, a forum time may be in another zone) can miss the post: hence the warning and the user's review. Larger margins find more but scan more headers on a quota shared with NZBGet; the user owns that trade-off. A change applies from the next search.
