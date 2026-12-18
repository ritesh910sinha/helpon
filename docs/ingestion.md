# Ingestion and sync

## Sources

- **Local files**: put pdf, md, txt or html in a folder and run `make ingest SOURCE=data/raw`.
  Each folder is its own origin, so ingesting `data/raw` never prunes `data/store`.
- **Magento**: see below.

## Magento setup

1. In Magento admin create an Integration (System > Extensions > Integrations) with read access to
   Catalog (products, categories), Stores > Attributes > Product, Content (pages, blocks) and Inventory
   (for live stock), then enable *Stores > Configuration > Services > OAuth > Consumer Settings >
   "Allow OAuth Access Tokens to be used as standalone Bearer tokens"*.
2. In `.env`: `MAGENTO_API_URL` (e.g. `https://demo.local/rest/V1`), `MAGENTO_ACCESS_TOKEN`, and
   `MAGENTO_VERIFY_SSL=false` only for a local self-signed store.
3. Preview, without OpenAI or Qdrant calls: `python scripts/ingest.py --source magento --dry-run --limit 5`

If you get a 401, the error includes Magento's own message. A message naming a resource
(e.g. `Magento_Cms::page`) means the integration needs that permission.

## Sync modes

| Command | Loads | Deletes |
|---|---|---|
| `make ingest SOURCE=magento` | everything | old chunks of each loaded item, plus items no longer in the store (prune) |
| `make ingest-delta` | items with `updated_at` / `update_time` after the last run | old chunks of each loaded item |
| `... --limit N` | first N items (testing) | old chunks of loaded items only; no prune, state not saved |
| `... --no-prune` | everything | no prune |

The time of the last run per collection and origin is kept in `data/processed/sync_state.json`.
A run that loads nothing never prunes, so an empty API response can't wipe the collection.

A sensible schedule for a live store: `make ingest-delta` every 15–60 minutes and a full sync nightly.

## What gets indexed

See the `magento:` section of `config/settings.yaml`:
- enabled, visible products (`status=1`, `visibility` 2/3/4); configurables include their children's
  colors, sizes and price range; `product_attributes` become text **and** filterable payload lists
- active CMS pages minus `skip_cms_pages`, and only the CMS blocks listed in `cms_block_identifiers`

Document sources: `magento:product:<SKU>`, `magento:cms_page:<identifier>`, `magento:cms_block:<identifier>`.

## Changing the data model

The collection has named dense and sparse vectors. A collection created by an older version is
rejected with a clear message. Delete it in the Qdrant dashboard (`localhost:6333/dashboard`) and
ingest again. After changing `product_to_text()`, run a full sync.

To make another attribute filterable (e.g. `metal` for coins), add it to `magento.product_attributes`
and to `query_understanding.filter_fields`, then run a full sync.
