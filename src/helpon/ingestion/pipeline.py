"""Offline pipeline: documents -> clean -> chunk -> embed (dense + sparse) -> upsert.

Incremental by design:
- before a document's new chunks are written, its old chunks are deleted (by `source`),
  so an edited product never leaves stale chunks behind;
- every chunk is stamped with `origin` and this run's `sync_id`; after a FULL run,
  chunks of the same origin with an older sync_id (deleted/disabled products) are pruned.
"""
from collections.abc import Iterable
from datetime import datetime, timezone

from helpon.core.config import get_settings
from helpon.core.logging import get_logger
from helpon.embeddings.embedder import Embedder, get_embedder
from helpon.ingestion.chunker import chunk_document
from helpon.ingestion.cleaner import clean_text
from helpon.ingestion.models import Chunk, Document
from helpon.retrieval.sparse import BM25Encoder, get_sparse_encoder
from helpon.vectorstore.qdrant_store import QdrantStore, get_vector_store

log = get_logger(__name__)


def run_ingestion(documents: Iterable[Document], batch_size: int = 64, origin: str | None = None,
                  prune: bool = False, store: QdrantStore | None = None,
                  embedder: Embedder | None = None, sparse: BM25Encoder | None = None) -> int:
    cfg = get_settings().section("ingestion")
    store = store or get_vector_store()
    embedder = embedder or get_embedder()
    sparse = sparse or get_sparse_encoder()
    store.ensure_collection()

    sync_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    deleted: set[str] = set()      # sources whose old chunks are already removed in this run
    batch: list[Chunk] = []
    total = 0

    def flush(chunks: list[Chunk]) -> int:
        new_sources = sorted({c.source for c in chunks} - deleted)
        store.delete_sources(new_sources)
        deleted.update(new_sources)
        texts = [c.text for c in chunks]
        store.upsert(chunks, embedder.embed_documents(texts), sparse.encode_documents(texts))
        return len(chunks)

    for doc in documents:
        doc.text = clean_text(doc.text)
        if not doc.text:
            continue
        for chunk in chunk_document(doc, cfg.get("chunk_size", 800), cfg.get("chunk_overlap", 120)):
            # stamped AFTER chunking, so chunk ids stay stable between runs
            chunk.metadata.update({"origin": origin or "unknown", "sync_id": sync_id})
            batch.append(chunk)
        while len(batch) >= batch_size:
            total += flush(batch[:batch_size])
            batch = batch[batch_size:]
    if batch:
        total += flush(batch)

    if prune and origin:
        if total == 0:   # never wipe a collection because a source returned nothing
            log.warning("prune skipped: no chunks ingested for origin %s", origin)
        else:
            store.prune(origin, sync_id)
            log.info("pruned chunks of %s not seen in this run", origin)
    log.info("ingestion complete: %s chunks", total)
    return total
