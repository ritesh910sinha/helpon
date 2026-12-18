"""Qdrant vector store with hybrid search (dense + BM25 sparse, fused with RRF) and filters."""
import uuid
from functools import lru_cache
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from helpon.core.config import get_settings
from helpon.core.exceptions import HelponError
from helpon.core.logging import get_logger
from helpon.ingestion.models import Chunk
from helpon.retrieval.sparse import SparseVector
from helpon.vectorstore.base import PAGE_TYPES, SearchFilters, SearchResult

log = get_logger(__name__)

DENSE = "dense"
SPARSE = "bm25"
KEYWORD_INDEXES = ["source", "type", "sku", "origin", "sync_id", "category_names"]
FLOAT_INDEXES = ["price", "price_max"]


class VectorStoreError(HelponError):
    pass


def build_filter(f: SearchFilters | None) -> qm.Filter | None:
    """Translate our SearchFilters into a Qdrant filter."""
    if f is None:
        return None
    pages = qm.FieldCondition(key="type", match=qm.MatchAny(any=PAGE_TYPES))
    if f.scope_sku:
        return qm.Filter(should=[qm.FieldCondition(key="sku", match=qm.MatchValue(value=f.scope_sku)), pages])
    conds: list[Any] = [qm.FieldCondition(key=k, match=qm.MatchAny(any=v))
                        for k, v in f.attributes.items() if v]
    if f.categories:
        conds.append(qm.FieldCondition(key="category_names", match=qm.MatchAny(any=f.categories)))
    if f.within:
        conds.append(qm.FieldCondition(key="category_names", match=qm.MatchAny(any=f.within)))
    if f.skus:
        conds.append(qm.FieldCondition(key="sku", match=qm.MatchAny(any=f.skus)))
    if f.price_max is not None:      # cheapest variant must be within budget
        conds.append(qm.FieldCondition(key="price", range=qm.Range(lte=f.price_max)))
    if f.price_min is not None:      # most expensive variant must reach the minimum
        conds.append(qm.FieldCondition(key="price_max", range=qm.Range(gte=f.price_min)))
    must_not: list[Any] = []
    if f.exclude_categories:
        must_not.append(qm.FieldCondition(key="category_names", match=qm.MatchAny(any=f.exclude_categories)))
    if not conds and not must_not:
        return None
    products = qm.Filter(must=conds or None, must_not=must_not or None)
    return qm.Filter(should=[products, pages]) if f.include_pages else products


def point_id(chunk_id: str) -> str:
    """Chunk ids are 32 hex chars = 128 bits, exactly a UUID (Qdrant accepts UUIDs or ints)."""
    return str(uuid.UUID(chunk_id))


class QdrantStore:
    def __init__(self, collection: str, dim: int, url: str | None = None,
                 client: QdrantClient | None = None, filter_fields: list[str] | None = None):
        self.client = client or QdrantClient(url=url)
        self.collection = collection
        self.dim = dim
        self.filter_fields = filter_fields or []

    # ------------------------------------------------------------ schema
    def ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection):
            params = self.client.get_collection(self.collection).config.params
            dense_ok = isinstance(params.vectors, dict) and DENSE in params.vectors
            sparse_ok = bool(params.sparse_vectors) and SPARSE in params.sparse_vectors
            if not (dense_ok and sparse_ok):
                raise VectorStoreError(
                    f"Collection '{self.collection}' was created by an older helpon version "
                    "(no hybrid vectors). Delete it in the Qdrant dashboard and run ingestion again."
                )
            return
        self.client.create_collection(
            self.collection,
            vectors_config={DENSE: qm.VectorParams(size=self.dim, distance=qm.Distance.COSINE)},
            # IDF is computed by Qdrant across the collection: rare tokens (SKUs) weigh more.
            sparse_vectors_config={SPARSE: qm.SparseVectorParams(modifier=qm.Modifier.IDF)},
        )
        for name in KEYWORD_INDEXES + self.filter_fields:
            self._index(name, qm.PayloadSchemaType.KEYWORD)
        for name in FLOAT_INDEXES:
            self._index(name, qm.PayloadSchemaType.FLOAT)
        log.info("created collection %s", self.collection)

    def _index(self, name: str, schema: qm.PayloadSchemaType) -> None:
        try:
            self.client.create_payload_index(self.collection, field_name=name, field_schema=schema)
        except Exception as e:  # indexes speed up filters; missing ones are not fatal
            log.warning("payload index %s not created: %s", name, e)

    # ------------------------------------------------------------ writes
    def upsert(self, chunks: list[Chunk], dense: list[list[float]], sparse: list[SparseVector]) -> None:
        points = []
        for c, d, s in zip(chunks, dense, sparse, strict=True):
            vector: dict[str, Any] = {DENSE: d}
            if not s.is_empty():
                vector[SPARSE] = qm.SparseVector(indices=s.indices, values=s.values)
            points.append(qm.PointStruct(id=point_id(c.id), vector=vector,
                                         payload={"text": c.text, "source": c.source, **c.metadata}))
        self.client.upsert(self.collection, points=points, wait=True)

    def delete_sources(self, sources: list[str]) -> None:
        """Remove every chunk of these sources (used before re-inserting a changed document)."""
        if sources:
            self._delete(qm.Filter(must=[qm.FieldCondition(key="source", match=qm.MatchAny(any=sources))]))

    def prune(self, origin: str, keep_sync_id: str) -> None:
        """After a full sync: delete chunks of this origin that were not seen in this run
        (products that were deleted or disabled in the store)."""
        self._delete(qm.Filter(
            must=[qm.FieldCondition(key="origin", match=qm.MatchValue(value=origin))],
            must_not=[qm.FieldCondition(key="sync_id", match=qm.MatchValue(value=keep_sync_id))],
        ))

    def _delete(self, flt: qm.Filter) -> None:
        self.client.delete(self.collection, points_selector=qm.FilterSelector(filter=flt), wait=True)

    def count(self) -> int:
        return self.client.count(self.collection).count

    # ------------------------------------------------------------ reads
    def search(self, dense: list[float], sparse: SparseVector | None = None, top_k: int = 20,
               filters: SearchFilters | None = None,
               score_threshold: float | None = None) -> list[SearchResult]:
        flt = build_filter(filters)
        if sparse is None or sparse.is_empty():
            points = self.client.query_points(
                self.collection, query=dense, using=DENSE, query_filter=flt, limit=top_k,
                score_threshold=score_threshold, with_payload=True,
            ).points
        else:
            # Two candidate lists, merged by Reciprocal Rank Fusion: a chunk ranked high by
            # either meaning (dense) or exact words (BM25) ends up high.
            points = self.client.query_points(
                self.collection,
                prefetch=[
                    qm.Prefetch(query=dense, using=DENSE, filter=flt, limit=top_k,
                                score_threshold=score_threshold),
                    qm.Prefetch(query=qm.SparseVector(indices=sparse.indices, values=sparse.values),
                                using=SPARSE, filter=flt, limit=top_k),
                ],
                query=qm.FusionQuery(fusion=qm.Fusion.RRF), limit=top_k, with_payload=True,
            ).points
        return [self._to_result(p) for p in points]

    @staticmethod
    def _to_result(p: Any) -> SearchResult:
        payload = p.payload or {}
        return SearchResult(
            id=str(p.id), text=payload.get("text", ""), source=payload.get("source", ""), score=p.score,
            metadata={k: v for k, v in payload.items() if k not in ("text", "source")},
        )

    def get_product(self, sku: str) -> dict[str, Any] | None:
        """Payload of a product by SKU (categories, cross-sell links...), or None."""
        flt = qm.Filter(must=[
            qm.FieldCondition(key="sku", match=qm.MatchValue(value=sku)),
            qm.FieldCondition(key="type", match=qm.MatchValue(value="product")),
        ])
        points, _ = self.client.scroll(self.collection, limit=1, with_payload=True, with_vectors=False,
                                       scroll_filter=flt)
        return dict(points[0].payload or {}) if points else None

    def facet_values(self, fields: list[str], max_points: int = 50000) -> dict[str, list[str]]:
        """Distinct values per payload field, e.g. {"color": ["Black", "Blue", ...]}.
        Used to validate filters the LLM extracts from a question."""
        values: dict[str, set[str]] = {f: set() for f in fields}
        offset, seen = None, 0
        while seen < max_points:
            points, offset = self.client.scroll(self.collection, limit=1000, offset=offset,
                                                with_payload=fields, with_vectors=False)
            for p in points:
                for f in fields:
                    v = (p.payload or {}).get(f)
                    for item in (v if isinstance(v, list) else [v] if v else []):
                        values[f].add(str(item))
            seen += len(points)
            if offset is None:
                break
        return {f: sorted(v) for f, v in values.items()}


@lru_cache
def get_vector_store(collection: str | None = None) -> QdrantStore:
    s = get_settings()
    fields = s.section("query_understanding").get("filter_fields", [])
    return QdrantStore(collection or s.qdrant_collection, s.embedding_dim, url=s.qdrant_url,
                       filter_fields=fields)
