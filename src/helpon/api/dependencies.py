from functools import lru_cache
from typing import Any

from fastapi import Depends, Header, HTTPException, Request, status

from helpon.api.rate_limit import RateLimiter, get_rate_limiter
from helpon.core.config import get_settings
from helpon.core.tenants import Tenant, get_tenants
from helpon.generation.rag_chain import RAGChain
from helpon.memory.chat_history import get_history_store


def verify_api_key(x_api_key: str = Header(default="")) -> None:
    """Server-to-server API: a secret key that must never be put in a browser."""
    if x_api_key != get_settings().api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


@lru_cache
def get_rag_chain(collection: str | None = None) -> RAGChain:
    return RAGChain(collection=collection)


def get_default_chain() -> RAGChain:
    return get_rag_chain(None)


def get_history() -> Any:
    return get_history_store()


def request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer", "")     # same-origin GETs may not send Origin
    parts = referer.split("/")
    return "/".join(parts[:3]) if referer.startswith("http") and len(parts) >= 3 else None


def client_ip(request: Request) -> str:
    if get_settings().section("security").get("trust_proxy_headers", False):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_widget_tenant(request: Request, x_site_key: str | None = Header(default=None),
                      site_key: str | None = None) -> Tenant:
    """Widget auth: a PUBLIC site key + the calling website must be on the tenant's allow-list.
    (Origin can be faked outside a browser; rate limiting protects against that.)"""
    tenant = get_tenants().by_site_key(x_site_key or site_key)
    if not tenant:
        raise HTTPException(status_code=401, detail="Unknown site key")
    if not tenant.allows(request_origin(request)):
        raise HTTPException(status_code=403, detail="This website is not allowed to use this site key")
    return tenant


def rate_limited_tenant(request: Request, tenant: Tenant = Depends(get_widget_tenant),
                        limiter: RateLimiter = Depends(get_rate_limiter)) -> Tenant:
    if not limiter.allow(f"{tenant.id}:{client_ip(request)}"):
        raise HTTPException(status_code=429, detail="Too many questions, please wait a minute")
    return tenant


def get_tenant_chain(tenant: Tenant = Depends(rate_limited_tenant)) -> RAGChain:
    return get_rag_chain(tenant.collection)
