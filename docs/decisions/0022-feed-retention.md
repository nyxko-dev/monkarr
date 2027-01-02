# 0022. Each RSS feed keeps its entries for its own number of days

## Context

A feed's entries were kept by two fixed rules: its `indexed` items were purged after 30 days without being seen in the feed, and its finished entries after the history duration of Settings > Queue, shared with the manual entries. Feeds differ: a busy feed fills the database with items nobody grabs, while the history of a small one is worth keeping longer, or for ever.

## Decision

1. **Each feed has `retention_days`**, a whole number from 0 to 365, 30 by default (also for the feeds that existed before, migration v8).
2. It applies to the feed's `indexed` items not seen in the feed for that many days and to its finished entries (`sent_to_client`, `error`, `cancelled`, hidden or not) finished that many days ago; their logs go with them. The age of an `indexed` item counts from the last time it was seen in the feed: an item still in the feed is never purged.
3. **`0` keeps the entries for ever.**
4. Settings > Queue `history_days` now covers only the manual and NZB file entries.
5. Entries in progress (`queued`, `searching`, `sending`) are never purged.

## Consequence

- The history of RSS entries no longer follows Settings > Queue: a user who had set a longer history gets 30 days per feed until they change each feed.
- A feed at `0` grows without bound; its entries are only removed with the feed (R14.11).
