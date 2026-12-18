"""The RAG flow:

  understand (standalone query + filters)  ->  retrieve (hybrid search, filters, relaxation)
  ->  live price/stock for the top products  ->  build prompt  ->  LLM answer

Each step is timed; timings are logged and returned so slow steps are easy to spot.
"""
import dataclasses
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from helpon.core.logging import get_logger
from helpon.generation.llm import get_llm
from helpon.generation.prompts import CONTEXT_TEMPLATE, SYSTEM_PROMPT
from helpon.retrieval.query_understanding import PageContext, QueryPlan, get_query_understanding
from helpon.retrieval.retriever import RetrievalResult, Retriever
from helpon.vectorstore.base import SearchFilters, SearchResult

log = get_logger(__name__)


@dataclass
class Prepared:
    question: str
    plan: QueryPlan
    retrieval: RetrievalResult
    live: dict[str, Any]
    messages: list[dict]
    timings: dict[str, int] = field(default_factory=dict)

    @property
    def sources(self) -> list[SearchResult]:
        return self.retrieval.results


@dataclass
class RAGAnswer:
    answer: str
    prepared: Prepared

    @property
    def sources(self) -> list[SearchResult]:
        return self.prepared.sources

    @property
    def timings(self) -> dict[str, int]:
        return self.prepared.timings


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


class RAGChain:
    def __init__(self, retriever: Retriever | None = None, llm: Any = None, understanding: Any = None,
                 live: Any = None, use_live: bool = True, collection: str | None = None):
        self.retriever = retriever or Retriever(collection=collection)
        self.llm = llm or get_llm()
        self.understanding = understanding or get_query_understanding(self.retriever.store, self.llm)
        if live is None and use_live:
            from helpon.live.magento_live import get_live_data
            live = get_live_data()
        self.live = live
        from helpon.core.config import get_settings
        try:
            self.departments = get_settings().section("recommendations").get("departments") or []
        except Exception:
            self.departments = []

    # ------------------------------------------------------------ steps
    def retrieve(self, question: str, history: list[dict] | None = None,
                 context: PageContext | None = None) -> tuple[QueryPlan, RetrievalResult]:
        plan = self.understanding.plan(question, history or [], context)
        return plan, self.retriever.retrieve(plan.query, plan.filters)

    def prepare(self, question: str, history: list[dict] | None = None,
                context: PageContext | None = None) -> Prepared:
        history = history or []
        timings: dict[str, int] = {}
        t = time.perf_counter()
        viewed = self._viewed_product(context)
        if viewed and context:
            context = dataclasses.replace(context, categories=viewed.get("categories") or [])
        plan = self.understanding.plan(question, history, context)
        timings["understand_ms"] = _ms(t)

        t = time.perf_counter()
        boost, exclude = None, None
        if plan.related_to:
            plan.filters = related_filters(plan, viewed, self.departments)
            # the store's own merchandising first: Magento cross-sells, then related products
            links = (viewed or {}).get("crosssell_skus", []) + (viewed or {}).get("related_skus", [])
            boost = [s for s in links if s != plan.related_to] or None
            exclude = [plan.related_to]
        retrieval = self.retriever.retrieve(plan.query, plan.filters, boost_skus=boost, exclude_skus=exclude)
        timings["retrieve_ms"] = _ms(t)

        t = time.perf_counter()
        live = self.live.for_results(retrieval.results) if self.live else {}
        timings["live_ms"] = _ms(t)

        messages = self._messages(question, history, context, plan, retrieval, live)
        return Prepared(question, plan, retrieval, live, messages, timings)

    def answer(self, question: str, history: list[dict] | None = None,
               context: PageContext | None = None) -> RAGAnswer:
        start = time.perf_counter()
        prepared = self.prepare(question, history, context)
        t = time.perf_counter()
        text = self.llm.complete(prepared.messages)
        prepared.timings["llm_ms"] = _ms(t)
        prepared.timings["total_ms"] = _ms(start)
        log.info("answer timings %s query=%r filters=%s relaxed=%s", prepared.timings,
                 prepared.plan.query, prepared.plan.filters and prepared.plan.filters.describe(),
                 prepared.retrieval.relaxed)
        return RAGAnswer(text, prepared)

    def stream(self, question: str, history: list[dict] | None = None,
               context: PageContext | None = None) -> tuple[Iterator[str], Prepared]:
        prepared = self.prepare(question, history, context)
        log.info("stream timings %s query=%r", prepared.timings, prepared.plan.query)
        return self.llm.stream(prepared.messages), prepared

    def _viewed_product(self, context: PageContext | None) -> dict[str, Any] | None:
        if not (context and context.sku):
            return None
        try:
            return self.retriever.store.get_product(context.sku)
        except Exception as e:      # lookup is an enhancement only
            log.warning("could not look up viewed product %s: %s", context.sku, e)
            return None

    # ------------------------------------------------------------ prompt
    def _messages(self, question: str, history: list[dict], context: PageContext | None,
                  plan: QueryPlan, retrieval: RetrievalResult, live: dict[str, Any]) -> list[dict]:
        notes = []
        if context and context.sku:
            notes.append(f"The shopper is viewing the product page of {context.name or context.sku} "
                         f"(SKU {context.sku}); 'it' and 'this' refer to that product.")
        if plan.related_to:
            kind = (plan.filters.exclude_categories[0] if plan.filters and plan.filters.exclude_categories
                    else "")
            if plan.relation == "complement":
                avoid = (f" Never recommend more {kind} or other items of the same type." if kind
                         else " Never recommend items of the same type.")
                notes.append("The shopper wants products that go WITH the viewed product: recommend "
                             "items of a DIFFERENT type that complete the look (for a top: bottoms, "
                             f"jackets or accessories; for bottoms: tops).{avoid}")
            else:
                notes.append("The shopper wants alternatives to the viewed product: similar items of "
                             "the same type, e.g. other styles, colors or prices.")
            notes.append("Recommend only products from the context below (with citations), not the viewed "
                         "product itself, and never generic items the store may not sell.")
        if plan.filters and plan.filters.has_shopper_constraints():
            if retrieval.relaxed:
                notes.append(f"NOTE: no product matched all requirements ({plan.filters.describe()}). "
                             "The products below are only the closest matches: say so clearly.")
            else:
                notes.append(f"Products were filtered to: {plan.filters.describe()}.")
        if live:
            notes.append("LIVE DATA (fetched from the store just now; overrides catalog prices and stock):\n"
                         + "\n".join(p.to_text() for p in live.values()))
        context_text = "\n\n".join(
            f"[{i + 1}] ({d.metadata.get('type', 'doc')}: {d.source})\n{d.text}"
            for i, d in enumerate(retrieval.results)
        ) or "(nothing found)"
        notes_text = "".join(n + "\n\n" for n in notes)
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            *history[-6:],
            {"role": "user", "content": CONTEXT_TEMPLATE.format(notes=notes_text, context=context_text,
                                                                question=question)},
        ]


def _paths(viewed: dict[str, Any] | None) -> list[list[str]]:
    return [[p.strip() for p in str(path).split(">") if p.strip()]
            for path in (viewed or {}).get("categories") or []]


def related_filters(plan: QueryPlan, viewed: dict[str, Any] | None,
                    departments: list[str] | None = None) -> SearchFilters | None:
    """Filters for "other products" questions on a product page, from the viewed product's categories.

    Department ("Men", "Women", "Gear"): the configured `recommendations.departments` the product is in,
    else the top of its deepest category path ("Men > Tops > Tees" -> "Men"). Results stay in it.
    Type: the leaf of that path ("Tees"). "Goes with" excludes it (and any similar type the LLM named),
    "similar/cheaper" searches within it unless the shopper named categories.
    """
    paths = [p for p in _paths(viewed) if len(p) >= 2]
    f = plan.filters or SearchFilters()
    if not paths:
        return plan.filters
    deepest = max(paths, key=len)
    dept = sorted({p[0] for p in paths if p[0] in departments}) if departments else [deepest[0]]
    leaf = deepest[-1]
    f = dataclasses.replace(f, within=dept)
    if plan.relation == "complement":
        exclude = [leaf] + [c for c in plan.exclude_categories if c != leaf and c not in dept]
        f = dataclasses.replace(f, exclude_categories=exclude,
                                categories=[c for c in f.categories if c not in exclude])
    elif not f.categories:
        f = dataclasses.replace(f, categories=[leaf])
    return f
