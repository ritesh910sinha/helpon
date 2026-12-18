"""Live price and stock from Magento, fetched while answering.

The vector index holds a SNAPSHOT from the last ingestion. Prices (sales) and stock change
constantly, so for the few products we are about to show, we ask Magento directly.
Results are cached briefly; any failure simply means "no live data" (the chat never breaks).

Note: special prices (with from/to dates) are applied; catalog price rules and customer-group
prices are not visible through these endpoints.
"""
import contextlib
import json
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any
from urllib.parse import quote

from helpon.core.exceptions import MagentoError
from helpon.core.logging import get_logger
from helpon.ingestion.magento.client import MagentoClient
from helpon.ingestion.magento.loader import AttributeLabels, custom_attributes
from helpon.vectorstore.base import SearchResult

log = get_logger(__name__)


@dataclass
class LiveProduct:
    sku: str
    name: str
    price: float | None = None
    regular_price: float | None = None
    on_sale: bool = False
    in_stock: bool | None = None
    variants_in_stock: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        parts = []
        if self.price is not None:
            parts.append(f"price {self.price:.2f}" + (f" (on sale, regular {self.regular_price:.2f})"
                                                       if self.on_sale and self.regular_price else ""))
        if self.in_stock is not None:
            parts.append("in stock" if self.in_stock else "OUT OF STOCK")
        if self.variants_in_stock:
            parts.append("available now: " + ", ".join(self.variants_in_stock))
        return f"- {self.name} (SKU {self.sku}): " + "; ".join(parts)


def final_price(item: dict[str, Any], today: str | None = None) -> tuple[float | None, bool]:
    """Price after an active special price. Returns (price, on_sale)."""
    today = today or date.today().isoformat()
    price = item.get("price") or None
    attrs = custom_attributes(item)
    special = attrs.get("special_price")
    if special not in (None, ""):
        start, end = attrs.get("special_from_date"), attrs.get("special_to_date")
        if (not start or str(start)[:10] <= today) and (not end or str(end)[:10] >= today):
            sp = float(special)
            if price is None or sp < price:
                return sp, True
    return price, False


class MagentoLiveData:
    def __init__(self, client: MagentoClient, cache: Any = None, ttl: int = 60,
                 variant_codes: list[str] | None = None, timeout: float = 8.0, max_products: int = 3):
        self.client, self.cache, self.ttl = client, cache, ttl
        self.variant_codes = variant_codes or []
        self.timeout, self.max_products = timeout, max_products
        self.labels = AttributeLabels(client)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="live")

    # ------------------------------------------------------------ public
    def for_results(self, results: list[SearchResult]) -> dict[str, LiveProduct]:
        """Live data for the first few products in the results, fetched in parallel."""
        products = [r for r in results if r.metadata.get("type") == "product" and r.metadata.get("sku")]
        seen, todo = set(), []
        for r in products:
            if r.metadata["sku"] not in seen:
                seen.add(r.metadata["sku"])
                todo.append(r)
            if len(todo) >= self.max_products:
                break
        futures = {self._pool.submit(self.get, r.metadata["sku"], r.metadata.get("type_id"),
                                     r.metadata.get("name", "")): r.metadata["sku"] for r in todo}
        done, _ = wait(futures, timeout=self.timeout)
        out = {}
        for f in done:
            try:
                live = f.result()
            except Exception as e:
                log.warning("live data failed for %s: %s", futures[f], e)
                continue
            if live:
                out[live.sku] = live
        return out

    def get(self, sku: str, type_id: str | None, name: str = "") -> LiveProduct | None:
        cached = self._cache_get(sku)
        if cached:
            return cached
        try:
            live = self._fetch(sku, type_id, name)
        except MagentoError as e:
            log.warning("live data unavailable for %s: %s", sku, e)
            return None
        self._cache_set(live)
        return live

    # ------------------------------------------------------------ Magento calls
    def _fetch(self, sku: str, type_id: str | None, name: str) -> LiveProduct:
        if type_id == "configurable":
            children = self.client.get(f"configurable-products/{quote(sku, safe='')}/children") or []
            children = [c for c in children if c.get("status", 1) == 1]
            stock = self._stock([c["sku"] for c in children])
            available = [c for c in children if stock.get(c["sku"])]
            prices = [final_price(c) for c in (available or children)]
            valid = [p for p in prices if p[0] is not None]
            best = min(valid, key=lambda p: p[0]) if valid else (None, False)
            regular = min((c.get("price") for c in (available or children) if c.get("price")), default=None)
            return LiveProduct(sku=sku, name=name, price=best[0], regular_price=regular, on_sale=best[1],
                               in_stock=bool(available), variants_in_stock=self._variant_labels(available))
        item = self.client.get(f"products/{quote(sku, safe='')}")
        price, on_sale = final_price(item)
        return LiveProduct(sku=sku, name=name or item.get("name", sku), price=price,
                           regular_price=item.get("price"), on_sale=on_sale,
                           in_stock=self._stock([sku]).get(sku))

    def _stock(self, skus: list[str]) -> dict[str, bool]:
        """In stock per SKU. MSI source items in ONE call; legacy stockItems as fallback."""
        if not skus:
            return {}
        try:
            items = list(self.client.search("inventory/source-items", [("sku", ",".join(skus), "in")], 200))
            status: dict[str, bool] = {s: False for s in skus}
            for it in items:
                if it.get("status") == 1 and (it.get("quantity") or 0) > 0:
                    status[it["sku"]] = True
            return status
        except MagentoError:
            status = {}
            for s in skus[:20]:
                data = self.client.get(f"stockItems/{quote(s, safe='')}")
                status[s] = bool(data.get("is_in_stock"))
            return status

    def _variant_labels(self, children: list[dict[str, Any]]) -> list[str]:
        labels = []
        for c in children:
            attrs = custom_attributes(c)
            parts = [self.labels.value(code, attrs[code]) for code in self.variant_codes if attrs.get(code)]
            if parts:
                labels.append(" / ".join(parts))
        return sorted(set(labels))[:30]

    # ------------------------------------------------------------ cache (Redis, optional)
    def _cache_get(self, sku: str) -> LiveProduct | None:
        if not self.cache:
            return None
        try:
            raw = self.cache.get(f"live:{sku}")
            return LiveProduct(**json.loads(raw)) if raw else None
        except Exception:
            return None

    def _cache_set(self, live: LiveProduct) -> None:
        if self.cache:
            with contextlib.suppress(Exception):   # caching is best-effort
                self.cache.setex(f"live:{live.sku}", self.ttl, json.dumps(asdict(live)))


def get_live_data() -> MagentoLiveData | None:
    """Live data is optional: off when disabled or when Magento is not configured."""
    import redis

    from helpon.core.config import get_settings
    from helpon.ingestion.magento.client import get_magento_client
    s = get_settings()
    cfg = s.section("live_data")
    if not cfg.get("enabled", False) or not s.magento_api_url or not s.magento_access_token:
        return None
    try:
        cache = redis.Redis.from_url(s.redis_url, decode_responses=True)
    except Exception:
        cache = None
    return MagentoLiveData(
        get_magento_client(), cache, cfg.get("cache_seconds", 60),
        s.section("magento").get("variant_attributes", ["color", "size"]),
        cfg.get("timeout_seconds", 8.0), cfg.get("max_products", 3),
    )
