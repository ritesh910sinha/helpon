import pytest

from helpon.ingestion.models import Document


class _WordEncoder:
    """Offline stand-in for tiktoken (one token per word), used only when tiktoken's
    vocabulary file cannot be downloaded (e.g. sandboxed CI)."""

    def __init__(self):
        self.vocab: list[str] = []
        self.ids: dict[str, int] = {}

    def encode(self, text: str) -> list[int]:
        out = []
        for word in text.split(" "):
            if word not in self.ids:
                self.ids[word] = len(self.vocab)
                self.vocab.append(word)
            out.append(self.ids[word])
        return out

    def decode(self, ids: list[int]) -> str:
        return " ".join(self.vocab[i] for i in ids)


@pytest.fixture(autouse=True)
def offline_tokenizer(monkeypatch):
    from helpon.ingestion import chunker
    try:
        chunker._encoder()
    except Exception:
        fake = _WordEncoder()
        monkeypatch.setattr(chunker, "_encoder", lambda: fake)


@pytest.fixture
def sample_doc() -> Document:
    return Document(text="Helpon is a RAG chatbot. " * 200, source="test.md")
