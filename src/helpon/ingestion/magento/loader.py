"""Fetch store content from Magento and convert it into Documents for the pipeline.

Flow:  Magento REST  ->  *_to_text()  ->  Document(source="magento:...", metadata=...)
The generic pipeline (clean -> chunk -> embed -> upsert) does the rest.
"""
import re
from collections.abc import Iterator
from html import unescape
from typing import Any

from bs4 import BeautifulSoup

from helpon.core.config import get_settings
from helpon.core.exceptions import MagentoError
from helpon.core.logging import get_logger
from helpon.ingestion.magento.client import MagentoClient, get_magento_client
from helpon.ingestion.models import Document

log = get_logger(__name__)

_DIRECTIVE = re.compile(r"\{\{.*?\}\}", re.S)   # {{widget ...}}, {{media url=...}}, {{store url=...}}

# Magento visibility: 1 = not visible individually (e.g. children of configurables),
# 2 = catalog, 3 = search, 4 = catalog + search
PRODUCT_FILTERS = [("status", "1", "eq"), ("visibility", "2,3,4", "in")]
RESERVED_KEYS = {"type", "sku", "name", "type_id", "price", "price_max", "categories",
                 "category_names", "url", "image_url", "origin", "sync_id", "title",
                 "crosssell_skus", "related_skus", "upsell_skus"}


# ---------------------------------------------------------------- helpers
_ESCAPED_WS = re.compile(r"\\[nrt]")          # literal "\n", "\r", "\t" stored as text
_STRAY_N = re.compile(r"(?<!\S)n+(?!\S)")      # leftover "n" / "nn" tokens from escaped newlines
_BLOCK_TAGS = ["p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "tr"]


def html_to_text(html: str | None) -> str:
    """Strip Magento directives and HTML/Page Builder markup, keep readable text.

    - table rows become "cell | cell | cell" lines, so prices/shipping tables stay readable
    - block elements become line breaks, so headings and paragraphs stay separate
    - escaped newlines that some Magento content stores as text are removed
    """
    if not html:
        return ""
    html = _ESCAPED_WS.sub(" ", _DIRECTIVE.sub(" ", html))
    soup = BeautifulSoup(html, "html.parser")
    for row in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        row.replace_with("\n" + " | ".join(c for c in cells if c) + "\n")
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    text = soup.get_text(" ")
    lines = []
    for line in text.splitlines():
        line = " ".join(_STRAY_N.sub(" ", line).split())
        if line:
            lines.append(line)
    return "\n".join(lines)


def custom_attributes(item: dict[str, Any]) -> dict[str, Any]:
    """Magento returns attributes as a list of {attribute_code, value}; turn it into a dict."""
    return {a["attribute_code"]: a.get("value") for a in item.get("custom_attributes") or []}


class AttributeLabels:
    """Turns attribute option IDs into labels (color: "49" -> "Blue"). Cached per attribute."""

    def __init__(self, client: MagentoClient):
        self.client = client
        self._cache: dict[str, dict[str, Any] | None] = {}

    def _meta(self, code: str) -> dict[str, Any] | None:
        if code not in self._cache:
            try:
                data = self.client.get(f"products/attributes/{code}")
                self._cache[code] = {
                    "input": data.get("frontend_input"),
                    "label": unescape(data.get("default_frontend_label") or code),
                    "options": {str(o.get("value")): unescape(str(o.get("label")))
                                for o in data.get("options") or [] if str(o.get("value", "")).strip()},
                }
            except MagentoError:
                log.warning("attribute %s not found, using raw values", code)
                self._cache[code] = None
        return self._cache[code]

    def name(self, code: str) -> str:
        meta = self._meta(code)
        return meta["label"] if meta else code

    def value(self, code: str, raw: Any) -> str:
        meta = self._meta(code)
        if not meta or meta["input"] not in ("select", "multiselect"):
            return unescape(str(raw))
        ids = raw if isinstance(raw, list) else str(raw).split(",")
        return ", ".join(meta["options"].get(str(i), str(i)) for i in ids if str(i).strip())

    def ordered_labels(self, code: str, raws: list[Any]) -> list[str]:
        """Many raw values -> unique labels, in the attribute's admin sort order (XS, S, M, L...)."""
        ids: list[str] = []
        for raw in raws:
            for i in (raw if isinstance(raw, list) else str(raw).split(",")):
                i = str(i).strip()
                if i and i not in ids:
                    ids.append(i)
        meta = self._meta(code)
        if not meta or meta["input"] not in ("select", "multiselect"):
            return ids
        order = list(meta["options"])
        ids.sort(key=lambda i: order.index(i) if i in order else len(order))
        return [meta["options"].get(i, i) for i in ids]


# ---------------------------------------------------------------- categories
def fetch_category_names(client: MagentoClient) -> dict[str, str]:
    """{category_id: "Women > Tops > Tees"} for active categories below Root Catalog / Default Category.

    Full paths matter: Luma has both "Women > Tops > Tees" and "Men > Tops > Tees",
    so the bare name "Tees" would lose the gender.
    """
    items = {str(c["id"]): c for c in client.search("categories/list")}

    def path(cid: str) -> str:
        parts, c = [], items.get(cid)
        while c and c.get("level", 0) >= 2:
            parts.append(unescape(c["name"]))
            c = items.get(str(c.get("parent_id")))
        return " > ".join(reversed(parts))

    return {cid: path(cid) for cid, c in items.items()
            if c.get("level", 0) >= 2 and c.get("is_active", True)}


# ---------------------------------------------------------------- products
def fetch_children(client: MagentoClient, sku: str) -> list[dict[str, Any]]:
    """Child products of a configurable (they hold the real color/size values and prices)."""
    try:
        children = client.get(f"configurable-products/{sku}/children") or []
    except MagentoError as e:
        log.warning("could not load variants for %s: %s", sku, e)
        return []
    enabled = [c for c in children if c.get("status", 1) == 1]
    return enabled or children


def product_details(product: dict[str, Any], children: list[dict[str, Any]],
                    labels: AttributeLabels, variant_codes: list[str]) -> dict[str, Any]:
    """Price range + variant options, the same shape for simple and configurable products."""
    if children:
        prices = [c.get("price") or 0 for c in children]
        options = {}
        for code in variant_codes:
            raws = [custom_attributes(c).get(code) for c in children]
            values = labels.ordered_labels(code, [r for r in raws if r not in (None, "", [])])
            if values:
                options[code] = values
    else:
        prices = [product.get("price") or 0]
        attrs = custom_attributes(product)
        options = {code: labels.ordered_labels(code, [attrs[code]])
                   for code in variant_codes if attrs.get(code) not in (None, "", [])}
    prices = [p for p in prices if p > 0]   # configurable parents report price 0
    return {
        "is_configurable": bool(children),
        "price_min": min(prices) if prices else None,
        "price_max": max(prices) if prices else None,
        "options": options,
    }


def product_image_url(product: dict[str, Any], media_base: str) -> str | None:
    attrs = custom_attributes(product)
    file = next((attrs[k] for k in ("small_image", "image", "thumbnail")
                 if attrs.get(k) and attrs.get(k) != "no_selection"), None)
    if not file:
        file = next((e["file"] for e in product.get("media_gallery_entries") or []
                     if e.get("file") and not e.get("disabled")), None)
    return f"{media_base}/{file.lstrip('/')}" if file else None


def product_to_text(product: dict[str, Any], labels: AttributeLabels, category_names: dict[str, str],
                    attribute_codes: list[str], details: dict[str, Any]) -> str:
    attrs = custom_attributes(product)
    lines = [f"Product: {unescape(product.get('name', ''))}", f"SKU: {product.get('sku', '')}"]

    lo, hi = details["price_min"], details["price_max"]
    if lo is not None:
        lines.append(f"Price: from {lo:.2f} to {hi:.2f}" if hi > lo else f"Price: {lo:.2f}")

    cats = product_category_names(product, category_names)
    if cats:
        lines.append(f"Categories: {', '.join(cats)}")

    for code, values in details["options"].items():
        prefix = f"{labels.name(code)} options" if details["is_configurable"] else labels.name(code)
        lines.append(f"{prefix}: {', '.join(values)}")

    for code in attribute_codes:
        if code in details["options"]:
            continue   # already written above as variant info
        raw = attrs.get(code)
        if raw not in (None, "", []):
            lines.append(f"{labels.name(code)}: {labels.value(code, raw)}")

    short = html_to_text(attrs.get("short_description"))
    desc = html_to_text(attrs.get("description"))
    if short:
        lines.append(f"Summary: {short}")
    if desc and desc != short:
        lines.append(f"Description: {desc}")
    return "\n".join(lines)


def product_category_names(product: dict[str, Any], category_names: dict[str, str]) -> list[str]:
    """Unique category paths, without ancestors already covered ("Women > Tops" is dropped
    when "Women > Tops > Tees" is present)."""
    links = (product.get("extension_attributes") or {}).get("category_links") or []
    paths = []
    for link in links:
        path = category_names.get(str(link.get("category_id")))
        if path and path not in paths:
            paths.append(path)
    return [p for p in paths if not any(o != p and o.startswith(p + " > ") for o in paths)]


def product_links(product: dict[str, Any]) -> dict[str, list[str]]:
    """Merchandiser-curated links from Magento: cross-sells, related products and up-sells."""
    by_type: dict[str, list[str]] = {"crosssell": [], "related": [], "upsell": []}
    for link in product.get("product_links") or []:
        sku, kind = link.get("linked_product_sku"), link.get("link_type")
        if sku and kind in by_type and sku not in by_type[kind]:
            by_type[kind].append(sku)
    return {"crosssell_skus": by_type["crosssell"], "related_skus": by_type["related"],
            "upsell_skus": by_type["upsell"]}


def load_products(client: MagentoClient, cfg: dict[str, Any], since: str | None = None) -> Iterator[Document]:
    labels = AttributeLabels(client)
    category_names = fetch_category_names(client)
    attribute_codes = cfg.get("product_attributes", [])
    variant_codes = cfg.get("variant_attributes", ["color", "size"])
    suffix = cfg.get("url_suffix", ".html")
    media_base = (cfg.get("media_base_url") or f"{client.storefront_url}/media/catalog/product").rstrip("/")
    count = 0
    filters = PRODUCT_FILTERS + ([("updated_at", since, "gt")] if since else [])
    for p in client.search("products", filters, cfg.get("page_size", 100)):
        children = fetch_children(client, p["sku"]) if p.get("type_id") == "configurable" else []
        details = product_details(p, children, labels, variant_codes)
        attrs = custom_attributes(p)
        url_key = attrs.get("url_key")
        categories = product_category_names(p, category_names)
        # every configured attribute becomes a filterable list, e.g. "material": ["Cotton"]
        attribute_meta = {
            code: labels.ordered_labels(code, [attrs[code]])
            for code in attribute_codes
            if code not in details["options"] and code not in RESERVED_KEYS
            and attrs.get(code) not in (None, "", [])
        }
        count += 1
        yield Document(
            text=product_to_text(p, labels, category_names, attribute_codes, details),
            source=f"magento:product:{p['sku']}",
            metadata={
                "type": "product",
                "sku": p["sku"],
                "name": unescape(p.get("name", "")),
                "type_id": p.get("type_id"),
                "price": details["price_min"],        # lowest price; snapshot at ingest time
                "price_max": details["price_max"],
                "categories": categories,
                # flat names for filters: "Women > Tops > Tees" -> Women, Tops, Tees
                "category_names": sorted({part for path in categories for part in path.split(" > ")}),
                **attribute_meta,
                **product_links(p),
                # variant options, e.g. "color": ["Blue", "Black"], "size": ["S", "M"]
                **{k: v for k, v in details["options"].items() if k not in RESERVED_KEYS},
                "url": f"{client.storefront_url}/{url_key}{suffix}" if url_key else None,
                "image_url": product_image_url(p, media_base),
            },
        )
    log.info("magento: %s products loaded", count)


# ---------------------------------------------------------------- CMS
def load_cms_pages(client: MagentoClient, cfg: dict[str, Any],
                   since: str | None = None) -> Iterator[Document]:
    skip = set(cfg.get("skip_cms_pages", []))
    count = 0
    filters = [("is_active", "1", "eq")] + ([("update_time", since, "gt")] if since else [])
    for page in client.search("cmsPage/search", filters, cfg.get("page_size", 100)):
        if page.get("identifier") in skip:
            continue
        body = html_to_text(page.get("content"))
        if not body:
            continue
        count += 1
        yield Document(
            text=f"Page: {unescape(page.get('title', ''))}\n{body}",
            source=f"magento:cms_page:{page['identifier']}",
            metadata={"type": "cms_page", "title": unescape(page.get("title", "")),
                      "url": f"{client.storefront_url}/{page['identifier']}"},
        )
    log.info("magento: %s CMS pages loaded", count)


def load_cms_blocks(client: MagentoClient, cfg: dict[str, Any],
                    since: str | None = None) -> Iterator[Document]:
    """Only blocks listed in settings: most blocks are layout fragments that add noise."""
    identifiers = cfg.get("cms_block_identifiers", [])
    if not identifiers:
        return
    filters = [("is_active", "1", "eq"), ("identifier", ",".join(identifiers), "in")]
    if since:
        filters.append(("update_time", since, "gt"))
    for block in client.search("cmsBlock/search", filters, cfg.get("page_size", 100)):
        body = html_to_text(block.get("content"))
        if body:
            yield Document(
                text=f"{block.get('title', '')}\n{body}",
                source=f"magento:cms_block:{block['identifier']}",
                metadata={"type": "cms_block", "title": block.get("title", "")},
            )


# ---------------------------------------------------------------- entry point
def load_magento(client: MagentoClient | None = None, since: str | None = None) -> Iterator[Document]:
    """All store content as one Document stream: CMS pages, CMS blocks, then products.

    since: Magento timestamp "YYYY-MM-DD HH:MM:SS" (UTC). Only items changed after it are loaded
    (delta sync). Note: a price/stock change on a configurable's CHILD does not always update the
    parent's updated_at; live price/stock at answer time covers that.
    """
    client = client or get_magento_client()
    cfg = get_settings().section("magento")
    if cfg.get("include_cms_pages", True):
        yield from load_cms_pages(client, cfg, since)
    yield from load_cms_blocks(client, cfg, since)
    yield from load_products(client, cfg, since)
