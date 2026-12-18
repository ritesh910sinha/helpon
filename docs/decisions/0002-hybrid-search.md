# Hybrid search: dense + BM25 with RRF

## Context
Dense embeddings handle meaning ("tee" ≈ "t-shirt") but fail on exact tokens: an SKU like `WS07`
has no meaning to embed, and in testing a sports bra scored highest for "Do you have WS07?".

## Decision
Store a BM25 sparse vector next to the dense one in Qdrant. Term frequencies are computed in
`retrieval/sparse.py`; Qdrant applies IDF (`Modifier.IDF`). Queries run both and fuse the ranks with
Reciprocal Rank Fusion. SKUs are tokenized whole and split (`24-MB04` → `24-mb04`, `24`, `mb04`).

## Consequences
+ exact identifiers and brand names work; + no extra model or service.
− fused scores are rank-based (not comparable to cosine similarity); the dense similarity threshold
only applies to the dense leg; no stemming (Norwegian word forms match only exactly).
