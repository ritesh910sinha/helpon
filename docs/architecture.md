# Architecture

## Answering a question (online)

1. **Widget** (`api/static/widget.js`) sends the message, session id and page context (product SKU and
   name on product pages) to `POST /api/v1/widget/chat/stream` with the store's **public site key**.
2. **Access** (`api/dependencies.py`): site key → tenant (`config/tenants.yaml`), the calling website must
   be in the tenant's `allowed_origins`, and a per-visitor rate limit (Redis) applies.
3. **History** (`memory/chat_history.py`): previous turns from Redis, keyed `tenant:session`.
4. **Query understanding** (`retrieval/query_understanding.py`): one LLM call (JSON mode) returns a
   standalone query plus filters (color, size, category, price). Values are kept only if they exist in
   the store (facets read from Qdrant and cached). On a product page there's no filter extraction: the
   search is scoped to that SKU plus store pages, and without history no LLM call is needed at all.
5. **Retrieval** (`retrieval/retriever.py` → `vectorstore/qdrant_store.py`): dense vector + BM25 sparse
   vector, two prefetches fused with RRF, under the filters. Store pages stay searchable next to filtered
   products. If no product matches, the search runs again without filters and the prompt says so.
6. **Live data** (`live/magento_live.py`): current price (incl. active special price) and stock, plus
   which variants are in stock, for the top 3 products, fetched in parallel with a timeout and cached.
7. **Generation** (`generation/rag_chain.py`): system rules + history + notes (product page, filters,
   relaxation, live data) + numbered context → LLM, streamed back as Server-Sent Events.
8. **Response**: tokens, then one final event with sources (title, URL, image, price, stock), timings and
   session id. The widget renders product cards from it.

## Ingestion (offline)

`scripts/ingest.py` → loader (`ingestion/loaders.py` or `ingestion/magento/loader.py`) → `Document`s →
`ingestion/pipeline.py`: clean → chunk (token-based; products are short, so one chunk each) → dense
embeddings + BM25 vectors → Qdrant. Before a document's chunks are written, its old chunks are deleted by
`source`. Full runs stamp a `sync_id` and afterwards prune chunks of the same `origin` with an older one.

## Point payload (Qdrant)

| Field | Example | Used for |
|---|---|---|
| `text` | `Product: Juliana…` | context for the LLM |
| `source` | `magento:product:WS07` | citations, replacing a document's chunks |
| `type` | `product`, `cms_page`, `cms_block`, `file` | page vs product logic |
| `sku`, `name`, `url`, `image_url` | | product cards, product-page scope |
| `price`, `price_max` | `42.0` | price filters (range overlap) |
| `color`, `size`, `material`… | `["Black", "White"]` | attribute filters |
| `categories` / `category_names` | `["Women > Tops > Tees"]` / `["Women","Tops","Tees"]` | display / filters |
| `origin`, `sync_id` | `magento`, `20261218T…` | pruning after full syncs |

Vectors per point: `dense` (1536-dim cosine) and `bm25` (sparse, IDF computed by Qdrant).

## Design rules

- External services (LLM, embeddings, vector DB, Magento) sit behind small classes, so they can be
  swapped or faked in tests.
- Secrets live in `.env`; tunables in `config/settings.yaml`; stores in `config/tenants.yaml`.
- Every failure in optional steps (query understanding, live data, rate limiter, cache) degrades to the
  simpler behaviour instead of breaking the chat.
- Retrieval changes are made together with `make eval`, compared against the baseline.
