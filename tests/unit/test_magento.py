"""Magento loader tests against a fake Magento server (no network, no real store)."""
import httpx

from helpon.ingestion.magento.client import MagentoClient, build_search_params
from helpon.ingestion.magento.loader import (
    AttributeLabels,
    html_to_text,
    load_cms_pages,
    load_products,
)

PRODUCTS = [
    {"sku": f"SKU-{i}", "name": f"Jacket {i}", "price": 50.0 + i, "type_id": "simple",
     "extension_attributes": {"category_links": [{"category_id": "5"}]},
     "custom_attributes": [
         {"attribute_code": "color", "value": "49"},
         {"attribute_code": "url_key", "value": f"jacket-{i}"},
         {"attribute_code": "description", "value": "<p>Warm <b>waterproof</b> jacket {{widget type=\"x\"}}</p>"},
     ]}
    for i in range(3)
]


def fake_magento(request: httpx.Request) -> httpx.Response:
    path, q = request.url.path, request.url.params
    if path.endswith("/categories/list"):
        return httpx.Response(200, json={"items": [
            {"id": 1, "name": "Root Catalog", "level": 0},
            {"id": 2, "name": "Default Category", "level": 1},
            {"id": 5, "name": "Jackets", "level": 2, "is_active": True}], "total_count": 3})
    if path.endswith("/products/attributes/color"):
        return httpx.Response(200, json={"frontend_input": "select", "default_frontend_label": "Color",
                                         "options": [{"value": "", "label": " "}, {"value": "49", "label": "Blue"}]})
    if path.endswith("/products"):
        size = int(q["searchCriteria[pageSize]"])
        page = int(q["searchCriteria[currentPage]"])
        last = (len(PRODUCTS) - 1) // size + 1
        page = min(page, last)          # real Magento quirk: past the end -> last page again
        return httpx.Response(200, json={"items": PRODUCTS[(page - 1) * size: page * size],
                                         "total_count": len(PRODUCTS)})
    if path.endswith("/cmsPage/search"):
        return httpx.Response(200, json={"items": [
            {"identifier": "returns", "title": "Returns", "content": "<h2>Returns</h2><p>30 days.</p>"},
            {"identifier": "no-route", "title": "404", "content": "<p>Not found</p>"}], "total_count": 2})
    return httpx.Response(404, json={"message": "not found"})


def client() -> MagentoClient:
    return MagentoClient("https://shop.test/rest/V1/", "token", transport=httpx.MockTransport(fake_magento))


def test_search_params_use_separate_groups_for_and():
    p = build_search_params([("status", "1", "eq"), ("visibility", "2,3,4", "in")], 50, 2)
    assert p["searchCriteria[filter_groups][1][filters][0][condition_type]"] == "in"
    assert p["searchCriteria[currentPage]"] == 2


def test_pagination_stops_at_total_count():
    items = list(client().search("products", page_size=2))
    assert [p["sku"] for p in items] == ["SKU-0", "SKU-1", "SKU-2"]   # no duplicates from the quirk


def test_html_to_text_strips_markup_and_directives():
    assert html_to_text('<p>Hi <b>there</b> {{media url="a.jpg"}}</p>') == "Hi there"


def test_html_to_text_removes_escaped_newlines():
    assert html_to_text("\\n With more than 230 stores nn We are Luma \\n") == "With more than 230 stores We are Luma"


def test_html_to_text_keeps_table_rows_and_blocks():
    html = ("<h2>Shipping</h2><p>Deliveries on weekdays.</p>"
            "<table><tr><th>Total</th><th>Standard</th></tr><tr><td>$0-$50</td><td>$5</td></tr></table>")
    assert html_to_text(html).splitlines() == [
        "Shipping", "Deliveries on weekdays.", "Total | Standard", "$0-$50 | $5"]


def test_attribute_option_id_becomes_label():
    assert AttributeLabels(client()).value("color", "49") == "Blue"


def test_products_become_documents():
    cfg = {"page_size": 2, "product_attributes": ["color"], "url_suffix": ".html"}
    docs = list(load_products(client(), cfg))
    assert len(docs) == 3
    d = docs[0]
    assert d.source == "magento:product:SKU-0"
    assert "Color: Blue" in d.text and "Categories: Jackets" in d.text and "waterproof" in d.text
    assert "{{" not in d.text and "<p>" not in d.text
    assert d.metadata["url"] == "https://shop.test/jacket-0.html"


def test_cms_pages_skip_configured_identifiers():
    docs = list(load_cms_pages(client(), {"skip_cms_pages": ["no-route"]}))
    assert [d.source for d in docs] == ["magento:cms_page:returns"]


# ------------------------------------------------------------ configurable products + images
CONFIGURABLE = {
    "sku": "MH01", "name": "Chaz Hoodie", "price": 0, "type_id": "configurable",
    "extension_attributes": {"category_links": [{"category_id": "5"}]},
    "custom_attributes": [{"attribute_code": "url_key", "value": "chaz-hoodie"},
                          {"attribute_code": "small_image", "value": "/m/h/mh01-gray_main.jpg"}],
}
CHILDREN = [
    {"sku": "MH01-L-Black", "price": 52.0, "status": 1, "custom_attributes": [
        {"attribute_code": "color", "value": "50"}, {"attribute_code": "size", "value": "169"}]},
    {"sku": "MH01-S-Blue", "price": 49.0, "status": 1, "custom_attributes": [
        {"attribute_code": "color", "value": "49"}, {"attribute_code": "size", "value": "167"}]},
    {"sku": "MH01-M-Blue", "price": 49.0, "status": 1, "custom_attributes": [
        {"attribute_code": "color", "value": "49"}, {"attribute_code": "size", "value": "168"}]},
    {"sku": "MH01-XL-Red", "price": 55.0, "status": 2, "custom_attributes": [   # disabled child
        {"attribute_code": "color", "value": "58"}, {"attribute_code": "size", "value": "170"}]},
]


def fake_store_with_configurable(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/categories/list"):
        return httpx.Response(200, json={"items": [{"id": 5, "name": "Hoodies", "level": 2}], "total_count": 1})
    if path.endswith("/products/attributes/color"):
        return httpx.Response(200, json={"frontend_input": "select", "default_frontend_label": "Color",
                                         "options": [{"value": "49", "label": "Blue"}, {"value": "50", "label": "Black"},
                                                     {"value": "58", "label": "Red"}]})
    if path.endswith("/products/attributes/size"):
        return httpx.Response(200, json={"frontend_input": "select", "default_frontend_label": "Size",
                                         "options": [{"value": "167", "label": "S"}, {"value": "168", "label": "M"},
                                                     {"value": "169", "label": "L"}, {"value": "170", "label": "XL"}]})
    if path.endswith("/configurable-products/MH01/children"):
        return httpx.Response(200, json=CHILDREN)
    if path.endswith("/products"):
        return httpx.Response(200, json={"items": [CONFIGURABLE], "total_count": 1})
    return httpx.Response(404, json={"message": "not found"})


def test_configurable_product_gets_variants_price_range_and_image():
    c = MagentoClient("https://shop.test/rest/V1", "token", transport=httpx.MockTransport(fake_store_with_configurable))
    [doc] = list(load_products(c, {"product_attributes": ["material"]}))
    assert "Price: from 49.00 to 52.00" in doc.text          # disabled 55.00 child ignored
    assert "Color options: Blue, Black" in doc.text            # admin sort order, no duplicates, no Red
    assert "Size options: S, M, L" in doc.text                 # S, M, L order, not API order
    assert doc.metadata["price"] == 49.0 and doc.metadata["price_max"] == 52.0
    assert doc.metadata["size"] == ["S", "M", "L"]
    assert doc.metadata["image_url"] == "https://shop.test/media/catalog/product/m/h/mh01-gray_main.jpg"


def test_simple_product_keeps_single_values():
    docs = list(load_products(client(), {"page_size": 10, "product_attributes": []}))
    assert "Color: Blue" in docs[0].text and "options" not in docs[0].text
    assert docs[0].metadata["color"] == ["Blue"]
    assert docs[0].metadata["image_url"] is None              # test product has no image


def test_category_paths_keep_gender_and_drop_duplicates():
    def store(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/categories/list"):
            return httpx.Response(200, json={"items": [
                {"id": 2, "name": "Default Category", "level": 1},
                {"id": 20, "name": "Women", "level": 2, "parent_id": 2},
                {"id": 21, "name": "Tops", "level": 3, "parent_id": 20},
                {"id": 22, "name": "Tees", "level": 4, "parent_id": 21},
                {"id": 30, "name": "Promotions", "level": 2, "parent_id": 2},
                {"id": 31, "name": "Women Sale", "level": 3, "parent_id": 30}], "total_count": 6})
        if request.url.path.endswith("/products"):
            return httpx.Response(200, json={"items": [{
                "sku": "WS08", "name": "Minerva LumaTech&trade; V-Tee", "price": 32, "type_id": "simple",
                "extension_attributes": {"category_links": [
                    {"category_id": "21"}, {"category_id": "22"}, {"category_id": "22"}, {"category_id": "31"}]},
                "custom_attributes": []}], "total_count": 1})
        return httpx.Response(404, json={})
    c = MagentoClient("https://shop.test/rest/V1", "t", transport=httpx.MockTransport(store))
    [doc] = list(load_products(c, {"product_attributes": [], "variant_attributes": []}))
    assert "Product: Minerva LumaTech™ V-Tee" in doc.text
    assert "Categories: Women > Tops > Tees, Promotions > Women Sale" in doc.text


def test_ca_bundle_path_becomes_ssl_context(tmp_path):
    import ssl
    import subprocess

    from helpon.ingestion.magento.client import _ssl_verify
    key, cert = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                    "-out", str(cert), "-days", "1", "-subj", "/CN=test-ca"], check=True, capture_output=True)
    assert isinstance(_ssl_verify(str(cert)), ssl.SSLContext)
    assert _ssl_verify(False) is False


def test_product_links_become_metadata():
    from helpon.ingestion.magento.loader import product_links
    links = product_links({"product_links": [
        {"link_type": "crosssell", "linked_product_sku": "WP02"},
        {"link_type": "related", "linked_product_sku": "WS09"},
        {"link_type": "upsell", "linked_product_sku": "WS10"},
        {"link_type": "associated", "linked_product_sku": "X"}]})
    assert links == {"crosssell_skus": ["WP02"], "related_skus": ["WS09"], "upsell_skus": ["WS10"]}
