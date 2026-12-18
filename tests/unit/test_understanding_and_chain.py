from helpon.generation.rag_chain import RAGChain
from helpon.retrieval.query_understanding import FacetCache, PageContext, QueryUnderstanding
from helpon.retrieval.retriever import Retriever
from tests.fakes import FakeEmbedder, FakeLLM, memory_store, sparse
from tests.unit.test_hybrid_and_sync import catalog, ingest

CFG = {"top_k": 10, "rerank_top_n": 8, "score_threshold": 0.0, "relax_filters": True, "hybrid": True}


def build(plan: dict):
    store = memory_store()
    ingest(store, catalog())
    llm = FakeLLM(plan)
    understanding = QueryUnderstanding(llm, FacetCache(store, ["color", "size", "category_names"]), ["color", "size"])
    retriever = Retriever(store=store, embedder=FakeEmbedder(), sparse=sparse(), cfg=CFG)
    return RAGChain(retriever=retriever, llm=llm, understanding=understanding, use_live=False), llm


def test_llm_filters_are_validated_against_store_values():
    chain, _ = build({"query": "white tee", "filters": {"color": ["white", "Ivory"], "size": ["XXXL"]},
                      "categories": ["women"], "price_max": "50"})
    plan, result = chain.retrieve("Do we have a white tee for women?")
    assert plan.filters.attributes == {"color": ["White"]}     # case fixed, invented values dropped
    assert plan.filters.categories == ["Women"]
    assert plan.filters.price_max == 50.0
    assert [r.source for r in result.results if r.metadata["type"] == "product"] == ["magento:product:WS07"]


def test_no_match_relaxes_filters_and_tells_the_llm():
    chain, llm = build({"query": "red tee for men", "filters": {"color": ["Red"]}, "categories": ["Men"]})
    answer = chain.answer("red tee for men?")
    assert answer.prepared.retrieval.relaxed is True
    assert any(r.metadata.get("type") == "product" for r in answer.sources)
    assert "no product matched all requirements (color: Red; category: Men)" in llm.last_messages[-1]["content"]


def test_question_about_the_viewed_product_stays_scoped():
    chain, llm = build({"intent": "this_product", "query": "Minerva V-Tee fabric"})
    answer = chain.answer("Is it soft?", context=PageContext(type="product", sku="WS08", name="Minerva V-Tee"))
    assert answer.prepared.plan.intent == "this_product"
    assert {r.source for r in answer.sources} <= {"magento:product:WS08", "magento:cms_page:shipping"}
    assert "product page of Minerva V-Tee" in llm.last_messages[-1]["content"]


def test_llm_failure_falls_back_to_plain_search():
    class Broken(FakeLLM):
        def complete_json(self, messages, max_tokens=300):
            raise RuntimeError("API down")
    store = memory_store()
    ingest(store, catalog())
    u = QueryUnderstanding(Broken(), FacetCache(store, ["color"]), ["color"])
    plan = u.plan("WS07", [])
    assert plan.query == "WS07" and plan.filters is None


def test_answer_has_timings_and_stream_yields_tokens():
    chain, _ = build({"query": "shipping time", "filters": {}})
    answer = chain.answer("How long does shipping take?")
    assert {"understand_ms", "retrieve_ms", "live_ms", "llm_ms", "total_ms"} <= set(answer.timings)
    tokens, prepared = chain.stream("How long does shipping take?")
    assert "".join(tokens) == "Hello there" and prepared.sources


def test_pairing_question_recommends_other_store_products_crosssells_first():
    from helpon.ingestion.models import Document
    from tests.unit.test_hybrid_and_sync import product
    store = memory_store()
    tee = product("WS07", "Juliana Short-Sleeve Tee", ["White"], 42)
    tee.metadata["crosssell_skus"] = ["WP02"]                    # curated in Magento
    docs = [tee,
            product("WP01", "Ida Workout Legging", ["Black"], 48, ("Women", "Bottoms", "Pants")),
            product("WP02", "Karmen Yoga Pant", ["Gray"], 39, ("Women", "Bottoms", "Pants")),
            product("MP01", "Men Jogger", ["Black"], 50, ("Men", "Bottoms", "Pants")),
            Document(text="Page: Shipping", source="magento:cms_page:shipping", metadata={"type": "cms_page"})]
    ingest(store, docs)
    llm = FakeLLM({"intent": "find_products", "query": "women's leggings and pants",
                   "categories": ["Women", "Bottoms"]})
    understanding = QueryUnderstanding(llm, FacetCache(store, ["color", "category_names"]), ["color"])
    chain = RAGChain(retriever=Retriever(store=store, embedder=FakeEmbedder(), sparse=sparse(), cfg=CFG),
                     llm=llm, understanding=understanding, use_live=False)
    answer = chain.answer("how could I pair it?", context=PageContext(type="product", sku="WS07", name="Juliana"))
    skus = [r.metadata.get("sku") for r in answer.sources if r.metadata.get("type") == "product"]
    assert skus[0] == "WP02"                      # the store's own cross-sell comes first
    assert "WP01" in skus and "WS07" not in skus and "MP01" not in skus   # women only, not the viewed tee
    prompt = llm.last_messages[-1]["content"]
    assert "Recommend only products from the context" in prompt


def test_viewed_product_categories_reach_the_understanding_prompt():
    seen = {}

    class Spy(FakeLLM):
        def complete_json(self, messages, max_tokens=300):
            seen["prompt"] = messages[0]["content"]
            return {"intent": "this_product", "query": "q"}
    from tests.unit.test_hybrid_and_sync import product
    store = memory_store()
    tee = product("WS07", "Juliana Short-Sleeve Tee", ["White"], 42)
    tee.metadata["categories"] = ["Women > Tops > Tees"]
    ingest(store, [tee])
    u = QueryUnderstanding(Spy(), FacetCache(store, ["color"]), ["color"])
    chain = RAGChain(retriever=Retriever(store=store, embedder=FakeEmbedder(), sparse=sparse(), cfg=CFG),
                     llm=Spy(), understanding=u, use_live=False)
    chain.answer("what goes with it?", context=PageContext(type="product", sku="WS07", name="Juliana"))
    assert "product page of: Juliana (SKU WS07, categories: Women > Tops > Tees)" in seen["prompt"]


def test_facet_cache_loads_on_first_use_even_right_after_boot(monkeypatch):
    """time.monotonic() starts near 0 on a fresh machine (CI runners, new containers)."""
    from helpon.retrieval import query_understanding as qu

    class Store:
        calls = 0

        def facet_values(self, fields):
            Store.calls += 1
            return {"color": ["White"]}

    monkeypatch.setattr(qu.time, "monotonic", lambda: 5.0)
    cache = qu.FacetCache(Store(), ["color"], ttl=600)
    assert cache.get() == {"color": ["White"]}
    assert cache.get() == {"color": ["White"]} and Store.calls == 1
