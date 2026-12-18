from dataclasses import dataclass, field
from typing import Any, Protocol

from helpon.ingestion.models import Chunk

# Document types that are "store pages" rather than products.
PAGE_TYPES = ["cms_page", "cms_block", "file"]


@dataclass
class SearchResult:
    id: str
    text: str
    source: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchFilters:
    """Hard constraints for retrieval, independent of the vector database.

    attributes:  {"color": ["White"], "size": ["M"]}  -> product must have one of the values
    categories:  ["Women"]                            -> matched against category_names
    price_min / price_max                              -> overlaps the product's price range
    skus:        only these products (e.g. the store's cross-sells for a product)
    scope_sku:   product page mode: only this product + store pages
    include_pages: keep policy/CMS pages in a filtered search, so "white tee, and how
                   long is shipping?" still finds the shipping page
    within:      the product must ALSO be in one of these categories (e.g. the viewed product's
                 department "Men"), on top of `categories`
    exclude_categories: products in any of these categories are left out (e.g. "Tees" when the
                 shopper asks what goes WITH a tee)

    `within` and `exclude_categories` come from the page the shopper is on, not from their words:
    they survive filter relaxation, so "no red pants" never turns into women's products.
    """
    attributes: dict[str, list[str]] = field(default_factory=dict)
    categories: list[str] = field(default_factory=list)
    price_min: float | None = None
    price_max: float | None = None
    skus: list[str] = field(default_factory=list)
    scope_sku: str | None = None
    include_pages: bool = True
    within: list[str] = field(default_factory=list)
    exclude_categories: list[str] = field(default_factory=list)

    def has_shopper_constraints(self) -> bool:
        """Requirements that came from the shopper's question."""
        return bool(any(self.attributes.values()) or self.categories or self.skus
                    or self.price_min is not None or self.price_max is not None)

    def has_product_constraints(self) -> bool:
        return self.has_shopper_constraints() or bool(self.within or self.exclude_categories)

    def context_only(self) -> "SearchFilters | None":
        """Only the page-context constraints, for relaxing a search that found nothing."""
        if not (self.within or self.exclude_categories):
            return None
        return SearchFilters(within=list(self.within), exclude_categories=list(self.exclude_categories),
                             include_pages=self.include_pages)

    def describe(self) -> str:
        parts = [f"{k}: {', '.join(v)}" for k, v in self.attributes.items() if v]
        if self.categories:
            parts.append(f"category: {', '.join(self.categories)}")
        if self.price_min is not None:
            parts.append(f"price from {self.price_min:g}")
        if self.price_max is not None:
            parts.append(f"price up to {self.price_max:g}")
        return "; ".join(parts)


class VectorStore(Protocol):
    def ensure_collection(self) -> None: ...
    def upsert(self, chunks: list[Chunk], dense: list[list[float]], sparse: list[Any]) -> None: ...
    def delete_sources(self, sources: list[str]) -> None: ...
    def prune(self, origin: str, keep_sync_id: str) -> None: ...
    def search(self, dense: list[float], sparse: Any = None, top_k: int = 20,
               filters: SearchFilters | None = None,
               score_threshold: float | None = None) -> list[SearchResult]: ...
    def facet_values(self, fields: list[str]) -> dict[str, list[str]]: ...
    def get_product(self, sku: str) -> dict[str, Any] | None: ...
