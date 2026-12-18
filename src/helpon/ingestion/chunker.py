"""Token-aware chunking with overlap."""
import hashlib
from functools import lru_cache

import tiktoken

from helpon.ingestion.models import Chunk, Document


@lru_cache
def _encoder():
    """Loaded on first use (tiktoken downloads its vocabulary file once, then caches it)."""
    return tiktoken.get_encoding("cl100k_base")


def chunk_document(doc: Document, chunk_size: int, overlap: int) -> list[Chunk]:
    enc = _encoder()
    tokens = enc.encode(doc.text)
    chunks: list[Chunk] = []
    step = max(chunk_size - overlap, 1)
    for i, start in enumerate(range(0, len(tokens), step)):
        text = enc.decode(tokens[start : start + chunk_size]).strip()
        if not text:
            continue
        # Deterministic ID -> re-ingesting the same content upserts instead of duplicating
        cid = hashlib.sha256(f"{doc.source}:{doc.metadata}:{i}:{text}".encode()).hexdigest()[:32]
        chunks.append(Chunk(id=cid, text=text, source=doc.source,
                            metadata={**doc.metadata, "chunk_index": i}))
    return chunks
