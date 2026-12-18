"""Query understanding: ONE LLM call turns a shopper message into
  - a standalone search query (follow-ups resolved with the chat history), and
  - structured filters (color, size, category, price) validated against real store values.

Why: semantic search cannot enforce "white, size M, for women". Filters can.
Why validate: the LLM may invent values ("Ivory"); only values that exist in the store are kept.
"""
import re
import time
from dataclasses import dataclass, field
from typing import Any

from helpon.core.logging import get_logger
from helpon.generation.prompts import UNDERSTAND_PROMPT
from helpon.vectorstore.base import SearchFilters

log = get_logger(__name__)
CATEGORY_FIELD = "category_names"
INTENTS = {"this_product", "find_products", "store_info", "search"}
RELATIONS = {"complement", "alternative"}
# Fallback when the LLM gives no relation: "what goes with it" vs "something similar/cheaper".
_COMPLEMENT = re.compile(
    r"go(es)?\s+(well\s+)?with|pair|match|wear\s+(it\s+)?with|complete\s+the\s+look|outfit|style\s+it"
    r"|passer\s+(til|med)|matche|kombiner|sammen\s+med", re.IGNORECASE)


def guess_relation(question: str) -> str:
    return "complement" if _COMPLEMENT.search(question) else "alternative"


@dataclass
class PageContext:
    """Where the shopper is: on a product page, the widget sends that product's SKU and name."""
    type: str = "other"
    sku: str | None = None
    name: str | None = None
    categories: list[str] = field(default_factory=list)   # filled from the index, not the browser


@dataclass
class QueryPlan:
    query: str
    filters: SearchFilters | None = None
    llm_used: bool = False
    intent: str = "search"            # this_product | find_products | store_info | search
    related_to: str | None = None     # SKU the shopper wants matching/alternative products for
    relation: str | None = None       # complement ("goes with") | alternative ("similar, cheaper")
    exclude_categories: list[str] = field(default_factory=list)   # e.g. ["Tanks"] for a tee, from the LLM


class FacetCache:
    """Distinct filter values from the vector store, refreshed every `ttl` seconds."""

    def __init__(self, store: Any, fields: list[str], ttl: int = 600):
        self.store, self.fields, self.ttl = store, fields, ttl
        self._values: dict[str, list[str]] = {}
        self._loaded_at: float | None = None    # None = never loaded (monotonic() can be < ttl after boot)

    def get(self) -> dict[str, list[str]]:
        if self._loaded_at is None or time.monotonic() - self._loaded_at > self.ttl:
            try:
                self._values = self.store.facet_values(self.fields)
            except Exception as e:      # keep the last known values
                log.warning("facet refresh failed: %s", e)
            self._loaded_at = time.monotonic()
        return self._values


def _canonical(values: Any, allowed: list[str]) -> list[str]:
    """Keep only values that exist in the store, mapped to their exact spelling."""
    lookup = {a.lower(): a for a in allowed}
    out = []
    for v in values if isinstance(values, list) else [values]:
        hit = lookup.get(str(v).strip().lower())
        if hit and hit not in out:
            out.append(hit)
    return out


def _number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


class QueryUnderstanding:
    def __init__(self, llm: Any, facets: FacetCache, filter_fields: list[str],
                 enabled: bool = True, max_values: int = 150):
        self.llm, self.facets, self.filter_fields = llm, facets, filter_fields
        self.enabled, self.max_values = enabled, max_values

    def plan(self, question: str, history: list[dict], context: PageContext | None = None) -> QueryPlan:
        # Product page: questions ABOUT the product stay scoped to it (+ store pages);
        # questions asking for OTHER products (pairing, alternatives) search the whole store.
        if context and context.sku:
            scoped = SearchFilters(scope_sku=context.sku)
            if not self.enabled:
                return QueryPlan(f"{context.name or context.sku}: {question}", scoped)
            plan = self._llm_plan(question, history, context, self.facets.get())
            if plan.intent == "find_products":
                plan.related_to = context.sku
                if plan.relation not in RELATIONS:
                    plan.relation = guess_relation(question)
                return plan
            query = plan.query if plan.llm_used else f"{context.name or context.sku}: {question}"
            return QueryPlan(query, scoped, plan.llm_used, plan.intent)
        if not self.enabled:
            return QueryPlan(question)
        return self._llm_plan(question, history, context, self.facets.get())

    def _llm_plan(self, question: str, history: list[dict], context: PageContext | None,
                  facets: dict[str, list[str]]) -> QueryPlan:
        allowed = "\n".join(f"{field}: {', '.join(values[: self.max_values])}"
                             for field, values in facets.items() if values) or "(no filters available)"
        convo = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[-6:]) or "(none)"
        page = ""
        if context and context.sku:
            cats = f", categories: {'; '.join(context.categories)}" if context.categories else ""
            page = f"The shopper is on the product page of: {context.name} (SKU {context.sku}{cats})"
        prompt = UNDERSTAND_PROMPT.format(allowed=allowed, conversation=convo, page=page, question=question)
        try:
            data = self.llm.complete_json([{"role": "user", "content": prompt}])
        except Exception as e:
            log.warning("query understanding failed, searching with the raw question: %s", e)
            return QueryPlan(question)

        query = str(data.get("query") or question).strip()
        raw = data.get("filters") or {}
        attributes = {f: _canonical(raw.get(f, []), facets.get(f, [])) for f in self.filter_fields}
        filters = SearchFilters(
            attributes={k: v for k, v in attributes.items() if v},
            categories=_canonical(data.get("categories", []), facets.get(CATEGORY_FIELD, [])),
            price_min=_number(data.get("price_min")),
            price_max=_number(data.get("price_max")),
        )
        intent = str(data.get("intent") or "search")
        intent = intent if intent in INTENTS else "search"
        relation = str(data.get("relation") or "").strip().lower()
        return QueryPlan(query, filters if filters.has_product_constraints() else None, llm_used=True,
                         intent=intent, relation=relation if relation in RELATIONS else None,
                         exclude_categories=_canonical(data.get("exclude_categories", []),
                                                       facets.get(CATEGORY_FIELD, [])))


def get_query_understanding(store: Any, llm: Any) -> QueryUnderstanding:
    from helpon.core.config import get_settings
    cfg = get_settings().section("query_understanding")
    fields = cfg.get("filter_fields", [])
    facets = FacetCache(store, fields + [CATEGORY_FIELD], cfg.get("facet_cache_seconds", 600))
    return QueryUnderstanding(llm, facets, fields, cfg.get("enabled", True))
