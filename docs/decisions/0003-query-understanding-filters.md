# Filters extracted by the LLM, validated against the store

## Context
Semantic search can't enforce "white, size M, for women": one word barely moves a vector, so a
non-white tee ranked above the white one in testing.

## Decision
One LLM call (JSON mode) returns a standalone query plus filters. Values are kept only if they exist in
the store (facets from Qdrant), mapped to the store's spelling. Filters are hard constraints in Qdrant; store
pages stay searchable alongside. If no product matches, the search runs again without filters and the
prompt tells the model to say so. On product pages the search is scoped to the SKU instead.

## Consequences
+ attribute questions become reliable; invented values ("Ivory") are dropped; multilingual mapping
("hvit" → "White"). − one extra LLM call (~0.5–1 s) per question outside product pages.
