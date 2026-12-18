"""Browser widget API: public site key + allowed website + rate limit (see dependencies.py)."""
import uuid
from typing import Any

from fastapi import APIRouter, Depends

from helpon.api.dependencies import get_history, get_tenant_chain, get_widget_tenant, rate_limited_tenant
from helpon.api.routes.common import stream_answer
from helpon.api.schemas import ChatRequest, WidgetConfig
from helpon.core.tenants import Tenant
from helpon.generation.rag_chain import RAGChain

router = APIRouter(prefix="/api/v1/widget", tags=["widget"])


@router.get("/config", response_model=WidgetConfig)
def widget_config(tenant: Tenant = Depends(get_widget_tenant)) -> WidgetConfig:
    return WidgetConfig(name=tenant.name, language=tenant.language, theme_color=tenant.theme_color,
                        greeting=tenant.greeting, currency=tenant.currency, theme=tenant.theme,
                        starter_prompts=tenant.starter_prompts)


@router.post("/chat/stream")
def widget_chat_stream(req: ChatRequest, tenant: Tenant = Depends(rate_limited_tenant),
                       chain: RAGChain = Depends(get_tenant_chain), history: Any = Depends(get_history)):
    session_id = req.session_id or str(uuid.uuid4())
    context = req.context.to_context() if req.context else None
    # history keys are namespaced per store, so one shop can never read another's sessions
    return stream_answer(chain, history, f"{tenant.id}:{session_id}", session_id, req.message, context)
