import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from helpon.core.logging import get_logger

log = get_logger("helpon.request")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rid = request.headers.get("x-request-id", str(uuid.uuid4()))
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        response.headers["x-request-id"] = rid
        log.info("%s %s %s %.1fms rid=%s", request.method, request.url.path,
                 response.status_code, ms, rid)
        return response
