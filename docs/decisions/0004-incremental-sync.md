# Incremental sync by source, prune by sync id

## Context
Chunk ids depend on the text, so an edited product created new chunks while the old ones stayed
and the bot quoted outdated information. Deleted products were never removed.

## Decision
Before writing a document's chunks, delete all chunks with its `source`. Stamp every chunk with
`origin` and the run's `sync_id`; after a full run, delete chunks of that origin with another sync id.
Delta runs filter Magento on `updated_at`. Runs that load nothing never prune.

## Consequences
+ no stale or duplicated chunks; deleted products disappear; delta runs are cheap.
− a configurable whose child alone changed may wait for the nightly full sync.
