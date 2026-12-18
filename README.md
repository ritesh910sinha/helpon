# Helpon: AI shopping assistant for e-commerce stores

A production-oriented RAG (retrieval-augmented generation) chatbot that answers shoppers' questions
about a store's products and policies, grounded in the store's real data, with sources and product cards.
First integration: **Magento 2** (Luma and Hyvä). The core is platform-independent.

<p align="center">
  <img src="docs/assets/helpon-demo.gif" alt="Helpon answering questions on a Magento product page: product details, what goes with it (product cards), a price total, and declining an off-topic question" width="380">
</p>
<p align="center"><sub>On a product page: product details, "what goes with this" with real store products,
a price total, and politely declining an off-topic question. Demo store with Magento's Luma sample data.
<a href="docs/assets/helpon-demo.mp4">Full-quality video</a>.</sub></p>

```
                         OFFLINE (ingestion)
 Magento REST ─┐
 local files  ─┴─► loader ─► clean ─► chunk ─► dense embedding (meaning) ──┐
                                            └► BM25 sparse vector (words) ─┴─► Qdrant
                                                                                 ▲
                         ONLINE (each question)                                  │
 widget / API ─► query understanding ─► hybrid search + filters ─────────────────┘
   (site key,    (standalone query,      (dense + BM25, RRF fusion,
    rate limit)   color/size/category/    relaxation when nothing matches)
                  price, product scope)            │
                                                   ▼
                    live price/stock (Magento) ─► prompt ─► LLM ─► streamed answer + product cards
```

## Features

- **Magento ingestion**: enabled and visible products with attribute labels, configurable variants
  (colors and sizes from child products, price ranges), category paths, images, CMS pages and blocks.
- **Hybrid search**: dense embeddings for meaning ("tee" ≈ "t-shirt") plus BM25 for exact words
  (SKUs like `WS07`, brand names), merged with Reciprocal Rank Fusion in Qdrant.
- **Filters from natural language**: one LLM call extracts color, size, category and budget, validated
  against values that exist in the store. If nothing matches, it searches again without them and tells the
  shopper what it couldn't find.
- **Product-page mode**: on a product page, answers are scoped to that product plus store policies.
- **Live price and stock**: fetched from Magento at answer time for the products being shown (special
  prices, in-stock variants), cached for 60 seconds.
- **Incremental sync**: changed documents replace their old chunks, full runs prune deleted products,
  and `--since-last-sync` loads only what changed.
- **Embeddable widget**: one script tag, Shadow DOM, streaming answers, starter questions, product cards,
  "Ask about this product" buttons. Works on any website.
- **Magento module** (`integrations/magento`): adds the widget and product context, admin settings, CSP.
- **Multi-store ready**: tenants with public site keys, allowed websites, own data collection and texts.
- **Security**: secret API key for server-to-server calls, site key + origin check + rate limit for
  browsers, CORS limited to store websites, no database ports exposed in production.
- **Evaluation**: golden questions with retrieval metrics per question type, baseline comparison, and
  an LLM judge for answer faithfulness and refusals.
- **Observability**: per-step timings (understand / retrieve / live / LLM) and token usage in the logs.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env                 # add OPENAI_API_KEY, a random API_KEY, Magento settings
docker compose up -d qdrant redis
python scripts/ingest.py --source magento --dry-run --limit 5   # preview, no costs
make ingest SOURCE=magento
make run
```

Open **http://localhost:8000/widget/demo.html** to try the widget on a fake product page,
or **http://localhost:8000/docs** for the API. For a local store on `https://`, run helpon over HTTPS
with `make certs && make run-https` (see [docs/widget.md](docs/widget.md#local-https-for-https-stores-such-as-httpsdemolocal)).

## Common commands

| Command | What it does |
|---|---|
| `make ingest SOURCE=magento` | full sync of the store (prunes deleted products) |
| `make ingest-delta` | only products and pages changed since the last run |
| `make ingest SOURCE=data/raw` | ingest local files (pdf, md, txt, html) |
| `make eval` / `make eval-plain` | retrieval quality with and without filters + hybrid search |
| `make baseline` | save the latest eval as the baseline to compare against |
| `make eval-answers` | LLM-judged answer quality (costs a few cents) |
| `make certs` / `make run-https` | local HTTPS on https://localhost:8443 (mkcert) |
| `make test` / `make lint` | tests (no services needed) / ruff |

## Project layout

| Path | Purpose |
|---|---|
| `src/helpon/ingestion/` | loaders (files, `magento/`), cleaning, chunking, incremental pipeline |
| `src/helpon/retrieval/` | BM25 encoder, query understanding, retriever, reranker |
| `src/helpon/vectorstore/` | Qdrant: hybrid search, filters, deletes, facets |
| `src/helpon/live/` | live price/stock from Magento |
| `src/helpon/generation/` | prompts, LLM client, RAG chain |
| `src/helpon/api/` | FastAPI: server API, widget API, rate limits, static widget |
| `src/helpon/core/` | settings, tenants, logging |
| `config/` | `settings.yaml` (tunables), `tenants.yaml` (stores using the widget) |
| `integrations/magento/` | Magento 2 module `ScrollDuck_Helpon` |
| `evaluation/` | golden dataset, retrieval eval, LLM judge |
| `deploy/`, `docker-compose.prod.yml` | production setup with Caddy (HTTPS) |
| `docs/` | architecture, guides, decision notes |

## Documentation

- [Architecture](docs/architecture.md): request flow, data model, design rules
- [Ingestion and sync](docs/ingestion.md)
- [Widget and tenants](docs/widget.md)
- [Evaluation](docs/evaluation.md)
- [Deployment](docs/deployment.md)
- [Decision notes](docs/decisions/): why each part works the way it does

## Known limitations

- Catalog price rules and customer-group prices are not in live prices (special prices are).
- Delta sync uses `updated_at`; a change only on a configurable's child may not update the parent
  (live price/stock covers price and stock changes).
- One language per tenant for UI texts; answers follow the shopper's language.
- Search-box integration (AI answer above normal search results) is not built yet.
