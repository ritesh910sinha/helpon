"""Test doubles: deterministic embedder and an in-memory Qdrant store (no network)."""
import hashlib

from qdrant_client import QdrantClient

from helpon.retrieval.sparse import BM25Encoder, tokenize
from helpon.vectorstore.qdrant_store import QdrantStore

DIM = 64


class FakeEmbedder:
    """Bag-of-words hashed into 64 dims: texts sharing words get similar vectors."""

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * DIM
        for tok in tokenize(text):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def memory_store(collection: str = "test") -> QdrantStore:
    return QdrantStore(collection, DIM, client=QdrantClient(":memory:"), filter_fields=["color", "size"])


def sparse() -> BM25Encoder:
    return BM25Encoder(avg_doc_len=30)


class FakeLLM:
    """Returns a fixed plan for JSON calls and echoes the prompt for answers, so tests
    can check exactly what the model would have seen."""

    def __init__(self, plan: dict | None = None):
        self.plan = plan or {}
        self.json_calls = 0
        self.last_messages: list[dict] = []

    def complete_json(self, messages, max_tokens=300):
        self.json_calls += 1
        return self.plan

    def complete(self, messages, **kw):
        self.last_messages = messages
        return "ANSWER based on:\n" + messages[-1]["content"]

    def stream(self, messages):
        self.last_messages = messages
        yield from ["Hello", " there"]
