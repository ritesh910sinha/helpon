"""File loaders. Add new formats by registering a function in LOADERS."""
from collections.abc import Callable, Iterator
from pathlib import Path

from bs4 import BeautifulSoup
from pypdf import PdfReader

from helpon.ingestion.models import Document


def _load_text(path: Path) -> list[Document]:
    return [Document(text=path.read_text(encoding="utf-8"), source=str(path))]


def _load_pdf(path: Path) -> list[Document]:
    reader = PdfReader(str(path))
    return [
        Document(text=page.extract_text() or "", source=str(path), metadata={"page": i + 1})
        for i, page in enumerate(reader.pages)
    ]


def _load_html(path: Path) -> list[Document]:
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    return [Document(text=soup.get_text(" "), source=str(path))]


LOADERS: dict[str, Callable[[Path], list[Document]]] = {
    ".txt": _load_text,
    ".md": _load_text,
    ".pdf": _load_pdf,
    ".html": _load_html,
}


def load_directory(root: Path, extensions: list[str]) -> Iterator[Document]:
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in extensions and path.suffix.lower() in LOADERS:
            for doc in LOADERS[path.suffix.lower()](path):
                doc.metadata.setdefault("type", "file")   # treated like a store page in filters
                doc.metadata.setdefault("title", path.stem)
                yield doc
