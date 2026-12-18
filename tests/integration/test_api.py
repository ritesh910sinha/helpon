import json

import pytest
from fastapi.testclient import TestClient

from helpon.api import dependencies as deps
from helpon.api.main import app
from helpon.api.rate_limit import RateLimiter, get_rate_limiter
from helpon.core.config import get_settings
from helpon.generation.rag_chain import RAGChain
from helpon.memory.chat_history import InMemoryHistory
from helpon.retrieval.query_understanding import FacetCache, QueryUnderstanding
from helpon.retrieval.retriever import Retriever
from tests.fakes import FakeEmbedder, FakeLLM, memory_store, sparse
from tests.unit.test_hybrid_and_sync import catalog, ingest

ALLOWED = {"Origin": "http://localhost:8000"}
KEY = {"X-Site-Key": "pk_demo_local"}


class CountingRedis:
    def __init__(self):
        self.n = {}

    def incr(self, k):
        self.n[k] = self.n.get(k, 0) + 1
        return self.n[k]

    def expire(self, k, s):
        pass


@pytest.fixture
def client():
    store = memory_store()
    ingest(store, catalog())
    llm = FakeLLM({"query": "white tee", "filters": {"color": ["White"]}})
    chain = RAGChain(
        retriever=Retriever(store=store, embedder=FakeEmbedder(), sparse=sparse(),
                            cfg={"top_k": 10, "rerank_top_n": 8, "score_threshold": 0.0}),
        llm=llm, understanding=QueryUnderstanding(llm, FacetCache(store, ["color", "category_names"]), ["color"]),
        use_live=False,
    )
    history = InMemoryHistory()
    limiter = RateLimiter(CountingRedis(), per_minute=3)
    app.dependency_overrides[deps.get_tenant_chain] = lambda: chain
    app.dependency_overrides[deps.get_default_chain] = lambda: chain
    app.dependency_overrides[deps.get_history] = lambda: history
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    c = TestClient(app)
    c.history = history
    yield c
    app.dependency_overrides.clear()


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_widget_config_checks_site_key_and_origin(client):
    ok = client.get("/api/v1/widget/config?site_key=pk_demo_local", headers=ALLOWED)
    assert ok.status_code == 200 and ok.json()["starter_prompts"]["product"]
    assert client.get("/api/v1/widget/config?site_key=nope", headers=ALLOWED).status_code == 401
    evil = client.get("/api/v1/widget/config?site_key=pk_demo_local", headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403


def test_widget_stream_returns_tokens_sources_and_namespaced_history(client):
    r = client.post("/api/v1/widget/chat/stream", headers={**ALLOWED, **KEY},
                    json={"message": "white tee?", "session_id": "abc123"})
    evs = events(r)
    assert "".join(e.get("token", "") for e in evs) == "Hello there"
    done = evs[-1]
    assert done["done"] is True and done["session_id"] == "abc123"
    assert any(s["title"] == "Juliana Short-Sleeve Tee" for s in done["sources"])
    assert client.history.get("demo:abc123")[0]["content"] == "white tee?"


def test_widget_rate_limit(client):
    for _ in range(3):
        assert client.post("/api/v1/widget/chat/stream", headers={**ALLOWED, **KEY},
                           json={"message": "hi"}).status_code == 200
    assert client.post("/api/v1/widget/chat/stream", headers={**ALLOWED, **KEY},
                       json={"message": "hi"}).status_code == 429


def test_bad_session_id_is_rejected(client):
    r = client.post("/api/v1/widget/chat/stream", headers={**ALLOWED, **KEY},
                    json={"message": "hi", "session_id": "../../etc"})
    assert r.status_code == 422


def test_server_api_needs_api_key(client):
    assert client.post("/api/v1/chat", json={"message": "hi"}).status_code == 401
    r = client.post("/api/v1/chat", headers={"X-API-Key": get_settings().api_key},
                    json={"message": "white tee?", "context": {"type": "product", "sku": "WS07", "name": "Juliana"}})
    body = r.json()
    assert r.status_code == 200 and body["answer"].startswith("ANSWER")
    assert {s["source"] for s in body["sources"]} <= {"magento:product:WS07", "magento:cms_page:shipping"}
    assert "total_ms" in body["timings"]


def test_cors_only_for_allowed_origins(client):
    pre = client.options("/api/v1/widget/chat/stream", headers={
        **ALLOWED, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-site-key"})
    assert pre.headers.get("access-control-allow-origin") == "http://localhost:8000"
    bad = client.options("/api/v1/widget/chat/stream", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_widget_static_files(client):
    assert "window.Helpon" in client.get("/widget/widget.js").text
    assert client.get("/widget/demo.html").status_code == 200


def test_widget_config_includes_tenant_theme(client):
    body = client.get("/api/v1/widget/config?site_key=pk_demo_local", headers=ALLOWED).json()
    assert body["theme"]["font_family"] == "inherit"
    assert body["theme"]["cards"]["layout"] == "list"
