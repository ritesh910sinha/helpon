"""Shared answer/stream logic for the server API and the widget API."""
import json
from collections.abc import Iterator
from typing import Any

from fastapi.responses import StreamingResponse

from helpon.api.schemas import Source
from helpon.core.logging import get_logger
from helpon.generation.rag_chain import RAGChain
from helpon.retrieval.query_understanding import PageContext
from helpon.vectorstore.base import SearchResult

log = get_logger(__name__)


def to_sources(docs: list[SearchResult], live: dict[str, Any] | None = None) -> list[Source]:
    live = live or {}
    out = []
    for i, d in enumerate(docs):
        m = d.metadata
        lv = live.get(m.get("sku")) if m.get("sku") else None
        out.append(Source(
            index=i + 1, source=d.source, score=d.score, snippet=d.text[:200], type=m.get("type"),
            title=m.get("name") or m.get("title"), url=m.get("url"), image_url=m.get("image_url"),
            price=lv.price if lv and lv.price is not None else m.get("price"),
            in_stock=lv.in_stock if lv else None, live=bool(lv),
        ))
    return out


def sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream_answer(chain: RAGChain, history_store: Any, history_key: str, session_id: str,
                  message: str, context: PageContext | None) -> StreamingResponse:
    """Server-Sent Events: {"token": ...} events, then one {"done": true, sources, ...} event."""
    tokens, prepared = chain.stream(message, history_store.get(history_key), context)

    def events() -> Iterator[str]:
        parts: list[str] = []
        try:
            for t in tokens:
                parts.append(t)
                yield sse({"token": t})
        except Exception as e:
            log.exception("stream failed: %s", e)
            yield sse({"error": "Sorry, something went wrong. Please try again."})
            return
        answer = "".join(parts)
        history_store.append(history_key, "user", message)
        history_store.append(history_key, "assistant", answer)
        yield sse({"done": True, "session_id": session_id,
                   "sources": [s.model_dump() for s in to_sources(prepared.sources, prepared.live)],
                   "timings": prepared.timings})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
