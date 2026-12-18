from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from helpon.api.routes import chat, health, widget
from helpon.core.config import get_settings
from helpon.core.logging import setup_logging
from helpon.core.tenants import get_tenants
from helpon.observability.middleware import RequestLoggingMiddleware

setup_logging()
STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Helpon RAG API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    # only the stores' own websites (config/tenants.yaml) + explicitly configured extras
    allow_origins=sorted(set(get_tenants().all_origins())
                         | set(get_settings().section("security").get("cors_origins", []))),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Site-Key", "X-API-Key"],
)
app.add_middleware(RequestLoggingMiddleware)
app.include_router(health.router)
app.include_router(chat.router)
app.include_router(widget.router)
# the embeddable widget script + a demo page: /widget/widget.js, /widget/demo.html
app.mount("/widget", StaticFiles(directory=STATIC_DIR), name="widget")
