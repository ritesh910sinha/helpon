"""Cross-encoder reranker (optional: pip install -e '.[rerank]')."""
from functools import lru_cache

from helpon.vectorstore.base import SearchResult


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(model_name)

    def rerank(self, query: str, results: list[SearchResult], top_n: int) -> list[SearchResult]:
        if not results:
            return []
        scores = self.model.predict([(query, r.text) for r in results])
        ranked = sorted(zip(results, scores, strict=True), key=lambda x: x[1], reverse=True)
        return [r for r, _ in ranked[:top_n]]


@lru_cache
def get_reranker() -> CrossEncoderReranker:
    return CrossEncoderReranker()
