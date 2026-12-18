import httpx

from helpon.ingestion.magento.client import MagentoClient
from helpon.live.magento_live import MagentoLiveData, final_price
from helpon.vectorstore.base import SearchResult


def attrs(**kw):
    return [{"attribute_code": k, "value": v} for k, v in kw.items()]


def store(source_items_ok=True):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/configurable-products/MH01/children"):
            return httpx.Response(200, json=[
                {"sku": "MH01-M-Blue", "price": 50, "status": 1, "custom_attributes": attrs(color="49", size="168")},
                {"sku": "MH01-L-Blue", "price": 50, "status": 1, "custom_attributes": attrs(
                    color="49", size="169", special_price="39", special_from_date="2000-01-01 00:00:00")},
                {"sku": "MH01-S-Black", "price": 50, "status": 1, "custom_attributes": attrs(color="50", size="167")},
            ])
        if path.endswith("/inventory/source-items"):
            if not source_items_ok:
                return httpx.Response(404, json={"message": "MSI disabled"})
            return httpx.Response(200, json={"items": [
                {"sku": "MH01-M-Blue", "quantity": 3, "status": 1},
                {"sku": "MH01-L-Blue", "quantity": 1, "status": 1},
                {"sku": "MH01-S-Black", "quantity": 0, "status": 0},
                {"sku": "WS07", "quantity": 5, "status": 1}], "total_count": 4})
        if path.endswith("/stockItems/WS07"):
            return httpx.Response(200, json={"is_in_stock": True})
        if path.endswith("/products/WS07"):
            return httpx.Response(200, json={"sku": "WS07", "name": "Juliana", "price": 42, "custom_attributes": []})
        if path.endswith("/products/attributes/color"):
            return httpx.Response(200, json={"frontend_input": "select", "options": [
                {"value": "49", "label": "Blue"}, {"value": "50", "label": "Black"}]})
        if path.endswith("/products/attributes/size"):
            return httpx.Response(200, json={"frontend_input": "select", "options": [
                {"value": "167", "label": "S"}, {"value": "168", "label": "M"}, {"value": "169", "label": "L"}]})
        return httpx.Response(404, json={"message": "not found"})
    client = MagentoClient("https://shop.test/rest/V1", "t", transport=httpx.MockTransport(handler))
    return MagentoLiveData(client, variant_codes=["color", "size"])


def result(sku, type_id):
    return SearchResult(id=sku, text="", source=f"magento:product:{sku}", score=1.0,
                        metadata={"type": "product", "sku": sku, "type_id": type_id, "name": sku})


def test_special_price_window():
    item = {"price": 50, "custom_attributes": attrs(special_price="39", special_to_date="2000-01-01")}
    assert final_price(item, today="2026-12-18") == (50, False)        # sale ended
    assert final_price(item, today="1999-12-31") == (39.0, True)


def test_configurable_live_data_only_lists_variants_in_stock():
    live = store().get("MH01", "configurable", "Chaz Hoodie")
    assert live.in_stock is True
    assert live.price == 39.0 and live.on_sale is True
    assert live.variants_in_stock == ["Blue / L", "Blue / M"]            # Black / S is sold out
    assert "available now: Blue / L, Blue / M" in live.to_text()


def test_simple_product_and_stockitems_fallback():
    live = store(source_items_ok=False).get("WS07", "simple", "Juliana")
    assert live.price == 42 and live.in_stock is True


def test_for_results_takes_only_top_products():
    data = store().for_results([result("WS07", "simple"), result("MH01", "configurable")])
    assert set(data) == {"WS07", "MH01"}
