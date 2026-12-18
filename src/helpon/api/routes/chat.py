"""Server-to-server chat API (secret API key). For browsers use the widget API instead."""
import uuid
from typing import Any

from fastapi import APIRouter, Depends

from helpon.api.dependencies import get_default_chain, get_history, verify_api_key
from helpon.api.routes.common import stream_answer, to_sources
from helpon.api.schemas import ChatRequest, ChatResponse
from helpon.generation.rag_chain import RAGChain

router = APIRouter(prefix="/api/v1", tags=["chat"], dependencies=[Depends(verify_api_key)])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, chain: RAGChain = Depends(get_default_chain),
         history: Any = Depends(get_history)) -> ChatResponse:
    session_id = req.session_id or str(uuid.uuid4())
    context = req.context.to_context() if req.context else None
    result = chain.answer(req.message, history.get(session_id), context)
    history.append(session_id, "user", req.message)
    history.append(session_id, "assistant", result.answer)
    return ChatResponse(session_id=session_id, answer=result.answer,
                        sources=to_sources(result.sources, result.prepared.live), timings=result.timings)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, chain: RAGChain = Depends(get_default_chain),
                history: Any = Depends(get_history)):
    session_id = req.session_id or str(uuid.uuid4())
    context = req.context.to_context() if req.context else None
    return stream_answer(chain, history, session_id, session_id, req.message, context)
