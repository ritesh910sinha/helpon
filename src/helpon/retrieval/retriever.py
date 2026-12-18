"""Retrieval: hybrid search with filters, automatic filter relaxation, optional reranking."""
import dataclasses
from dataclasses import dataclass
from typing import Any

from helpon.core.config import get_settings
from helpon.embeddings.embedder import get_embedder
from helpon.retrieval.reranker import get_reranker
from helpon.retrieval.sparse import get_sparse_encoder
from helpon.vectorstore.base import SearchFilters, SearchResult
from helpon.vectorstore.qdrant_store import get_vector_store


@dataclass
class RetrievalResult:
    results: list[SearchResult]
    filters: SearchFilters | None = None
    relaxed: bool = False   # True: no product matched the filters, so they were dropped


class Retriever:
    def __init__(self, store: Any = None, embedder: Any = None, sparse: Any = None,
                 reranker: Any = None, cfg: dict[str, Any] | None = None, collection: str | None = None):
        self.cfg = cfg if cfg is not None else get_settings().section("retrieval")
        self.store = store or get_vector_store(collection)
        self.embedder = embedder or get_embedder()
        self.sparse = sparse or (get_sparse_encoder() if self.cfg.get("hybrid", True) else None)
        self.reranker = reranker or (get_reranker() if self.cfg.get("use_reranker") else None)

    def retrieve(self, query: str, filters: SearchFilters | None = None,
                 boost_skus: list[str] | None = None,
                 exclude_skus: list[str] | None = None) -> RetrievalResult:
        """boost_skus: products to put first (e.g. the store's own cross-sells);
        exclude_skus: products to leave out (e.g. the one being viewed, when recommending others)."""
        top_k = self.cfg.get("top_k", 20)
        threshold = self.cfg.get("score_threshold")
        dense = self.embedder.embed_query(query)
        sparse = self.sparse.encode_query(query) if self.sparse else None

        def has_products(rs: list[SearchResult]) -> bool:
            return any(r.metadata.get("type") == "product" for r in rs)

        results = self.store.search(dense, sparse, top_k, filters, threshold)
        relaxed = False
        if (filters and filters.has_product_constraints() and self.cfg.get("relax_filters", True)
                and not has_products(results)):
            # Nothing matches every requirement: drop the shopper's requirements, keep the page
            # context (department, "not another tee"), and tell the LLM so it can say
            # "no white one, but here are the closest".
            relaxed = filters.has_shopper_constraints()
            base = filters.context_only()
            results = self.store.search(dense, sparse, top_k, base, threshold)
            if base is not None and not has_products(results):
                results = self.store.search(dense, sparse, top_k, None, threshold)
                relaxed = True

        if boost_skus:
            # the store's own cross-sells first, but only those that fit the same constraints
            # (Magento "related products" are often just more of the same, or another gender)
            scope = (dataclasses.replace(filters, skus=boost_skus, include_pages=False) if filters
                     else SearchFilters(skus=boost_skus, include_pages=False))
            boosted = self.store.search(dense, sparse, top_k, scope, None)
            seen = {r.id for r in boosted}
            results = boosted + [r for r in results if r.id not in seen]
        if exclude_skus:
            results = [r for r in results if r.metadata.get("sku") not in exclude_skus]

        top_n = self.cfg.get("rerank_top_n", 8)
        if self.reranker:
            results = self.reranker.rerank(query, results, top_n)
        return RetrievalResult(results[:top_n], filters, relaxed)
