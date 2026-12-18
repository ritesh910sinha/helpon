"""BM25-style sparse vectors for keyword search (the "B" in hybrid search).

Dense embeddings capture meaning ("tee" ~ "t-shirt") but are weak at exact tokens such as
SKUs ("WS07"), catalogue numbers, years or brand names. Sparse vectors fix that:
every token becomes one dimension, so an exact token match scores high.

We compute the term-frequency part of BM25 here; Qdrant applies the IDF part itself
(the collection's sparse vector is created with Modifier.IDF), so rare tokens count more.
"""
import hashlib
import re
from collections import Counter
from dataclasses import dataclass

# Words that carry no meaning for search.
STOPWORDS = frozenset({
    # English
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does", "for", "from",
    "have", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "our", "please", "show",
    "that", "the", "this", "to", "want", "we", "what", "when", "where", "which", "with", "you",
    "your", "any", "some", "about", "need", "looking", "find", "there", "get",
    # Norwegian (bokmål); "i" and "for" are already in the English list
    "og", "er", "det", "en", "et", "på", "til", "av", "med", "som", "har", "jeg", "vi",
    "du", "de", "den", "dette", "kan", "vil", "om", "hva", "hvor", "hvilken", "hvilke", "hvordan",
    "ikke", "meg", "min", "mitt", "mine", "fra", "eller", "å", "så", "noe", "noen", "dere",
})

_TOKEN = re.compile(r"\w+(?:-\w+)*", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens. Hyphenated tokens ("24-MB04") are kept whole AND split,
    so both "24-mb04" and "mb04" match."""
    tokens: list[str] = []
    for match in _TOKEN.finditer(text.lower()):
        word = match.group()
        parts = word.split("-")
        for tok in ([word] + parts) if len(parts) > 1 else [word]:
            if tok in STOPWORDS or (len(tok) < 2 and not tok.isdigit()):
                continue
            tokens.append(tok)
    return tokens


def token_id(token: str) -> int:
    """Stable 32-bit id per token (Qdrant sparse indices are uint32)."""
    return int.from_bytes(hashlib.blake2b(token.encode(), digest_size=4).digest(), "little")


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]

    def is_empty(self) -> bool:
        return not self.indices


class BM25Encoder:
    def __init__(self, k1: float = 1.2, b: float = 0.75, avg_doc_len: float = 120.0):
        self.k1, self.b, self.avg_doc_len = k1, b, avg_doc_len

    def encode_document(self, text: str) -> SparseVector:
        tokens = tokenize(text)
        if not tokens:
            return SparseVector([], [])
        tf = Counter(tokens)
        norm = self.k1 * (1 - self.b + self.b * len(tokens) / self.avg_doc_len)
        weights: dict[int, float] = {}
        for tok, count in tf.items():
            idx = token_id(tok)
            weights[idx] = weights.get(idx, 0.0) + count * (self.k1 + 1) / (count + norm)
        return SparseVector(list(weights), [round(v, 6) for v in weights.values()])

    def encode_documents(self, texts: list[str]) -> list[SparseVector]:
        return [self.encode_document(t) for t in texts]

    def encode_query(self, text: str) -> SparseVector:
        ids = sorted({token_id(t) for t in tokenize(text)})
        return SparseVector(ids, [1.0] * len(ids))


def get_sparse_encoder() -> BM25Encoder:
    from helpon.core.config import get_settings
    cfg = get_settings().section("sparse")
    return BM25Encoder(cfg.get("k1", 1.2), cfg.get("b", 0.75), cfg.get("avg_doc_len", 120.0))

