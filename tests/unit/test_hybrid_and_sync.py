from helpon.ingestion.models import Document
from helpon.ingestion.pipeline import run_ingestion
from helpon.retrieval.sparse import BM25Encoder, tokenize
from helpon.vectorstore.base import SearchFilters
from tests.fakes import FakeEmbedder, memory_store, sparse


def product(sku, name, colors, price, cats=("Women", "Tops", "Tees")):
    return Document(
        text=f"Product: {name}\nSKU: {sku}\nColor options: {', '.join(colors)}\nPrice: {price}",
        source=f"magento:product:{sku}",
        metadata={"type": "product", "sku": sku, "name": name, "color": list(colors),
                  "price": price, "price_max": price, "category_names": list(cats)},
    )


PAGE = Document(text="Page: Shipping\nOvernight shipping takes one business day.",
                source="magento:cms_page:shipping", metadata={"type": "cms_page", "title": "Shipping"})


def ingest(store, docs, **kw):
    return run_ingestion(docs, origin="magento", store=store, embedder=FakeEmbedder(), sparse=sparse(), **kw)


def search(store, query, filters=None, k=10):
    return store.search(FakeEmbedder().embed_query(query), sparse().encode_query(query), k, filters)


def catalog():
    return [product("WS07", "Juliana Short-Sleeve Tee", ["Black", "White"], 42),
            product("WS08", "Minerva V-Tee", ["Black", "Blue", "Red"], 32),
            product("MS01", "Men Tee", ["White"], 25, ("Men", "Tops", "Tees")),
            PAGE]


def test_tokenizer_keeps_skus_whole_and_split():
    toks = tokenize("Do you have 24-MB04 or WS07?")
    assert "24-mb04" in toks and "mb04" in toks and "ws07" in toks and "do" not in toks


def test_bm25_query_and_document_vectors():
    enc = BM25Encoder()
    assert enc.encode_query("the and").is_empty()
    doc = enc.encode_document("tee tee shirt")
    assert len(doc.indices) == 2


def test_sku_lookup_finds_exact_product_first():
    store = memory_store()
    ingest(store, catalog())
    assert search(store, "Do you have WS07?")[0].source == "magento:product:WS07"


def test_filters_enforce_color_and_gender_but_keep_pages():
    store = memory_store()
    ingest(store, catalog())
    f = SearchFilters(attributes={"color": ["White"]}, categories=["Women"])
    sources = [r.source for r in search(store, "white tee for women, and shipping time", f)]
    assert "magento:product:WS07" in sources
    assert "magento:product:WS08" not in sources       # not white
    assert "magento:product:MS01" not in sources       # men's
    assert "magento:cms_page:shipping" in sources      # pages stay available


def test_price_filter_and_sku_scope():
    store = memory_store()
    ingest(store, catalog())
    cheap = [r.source for r in search(store, "tee", SearchFilters(price_max=30, include_pages=False))]
    assert cheap == ["magento:product:MS01"]
    scoped = {r.source for r in search(store, "tee", SearchFilters(scope_sku="WS08"))}
    assert scoped == {"magento:product:WS08", "magento:cms_page:shipping"}


def test_reingest_replaces_chunks_instead_of_duplicating():
    store = memory_store()
    ingest(store, catalog())
    before = store.count()
    changed = catalog()
    changed[0].text += "\nDescription: now with a completely new long description text."
    ingest(store, changed)
    assert store.count() == before


def test_full_sync_prunes_removed_products_and_partial_run_does_not():
    store = memory_store()
    ingest(store, catalog())
    ingest(store, catalog()[1:], prune=False)          # partial: nothing removed
    assert any(r.source.endswith("WS07") for r in search(store, "Juliana"))
    ingest(store, catalog()[1:], prune=True)           # full: WS07 no longer in the store
    assert not any(r.source.endswith("WS07") for r in search(store, "Juliana"))


def test_empty_run_never_prunes():
    store = memory_store()
    ingest(store, catalog())
    ingest(store, [], prune=True)
    assert store.count() == 4


def test_facet_values():
    store = memory_store()
    ingest(store, catalog())
    facets = store.facet_values(["color", "category_names"])
    assert facets["color"] == ["Black", "Blue", "Red", "White"]
    assert "Women" in facets["category_names"]
