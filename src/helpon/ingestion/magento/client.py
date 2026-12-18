"""Thin Magento 2 REST client: Bearer auth, timeouts, errors, pagination."""
import ssl
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from helpon.core.config import get_settings
from helpon.core.exceptions import MagentoError

# A filter is (field, value, condition_type), e.g. ("status", "1", "eq").
Filter = tuple[str, str, str]


def build_search_params(filters: list[Filter] | None, page_size: int, page: int) -> dict[str, Any]:
    """Build Magento searchCriteria query params.

    Each filter goes into its own filter_group, so they are combined with AND.
    (Filters inside the same group would be combined with OR.)
    """
    params: dict[str, Any] = {
        "searchCriteria[pageSize]": page_size,
        "searchCriteria[currentPage]": page,
    }
    for group, (field, value, condition) in enumerate(filters or []):
        prefix = f"searchCriteria[filter_groups][{group}][filters][0]"
        params[f"{prefix}[field]"] = field
        params[f"{prefix}[value]"] = value
        params[f"{prefix}[condition_type]"] = condition
    return params


def _ssl_verify(verify: bool | str) -> bool | ssl.SSLContext:
    """True/False, or a path to a CA file (e.g. mkcert's rootCA.pem) -> context trusting that CA."""
    if isinstance(verify, str):
        return ssl.create_default_context(cafile=verify)
    return verify


class MagentoClient:
    def __init__(self, base_url: str, token: str, verify_ssl: bool | str = True,
                 timeout: float = 30.0, transport: httpx.BaseTransport | None = None):
        if not base_url or not token:
            raise MagentoError("MAGENTO_API_URL and MAGENTO_ACCESS_TOKEN must be set in .env")
        # e.g. https://demo.local/rest/V1  (trailing slash removed to avoid //products)
        self.base_url = base_url.rstrip("/")
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            verify=_ssl_verify(verify_ssl),
            timeout=timeout,
            transport=transport,   # lets tests inject a fake server
        )

    @property
    def storefront_url(self) -> str:
        """https://demo.local/rest/V1 -> https://demo.local"""
        return self.base_url.split("/rest/")[0]

    @retry(retry=retry_if_exception_type(httpx.TransportError),
           stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        resp = self._http.get(url, params=params)
        if resp.status_code == 401:
            raise MagentoError(
                f"401 Unauthorized. Magento says: {resp.text[:300]}\n"
                "Check MAGENTO_ACCESS_TOKEN, the integration's Resource Access, and in Magento admin enable "
                "Stores > Configuration > Services > OAuth > Consumer Settings > "
                "'Allow OAuth Access Tokens to be used as standalone Bearer tokens'."
            )
        if resp.is_error:
            raise MagentoError(f"GET {url} failed: {resp.status_code} {resp.text[:300]}")
        return resp.json()

    def search(self, path: str, filters: list[Filter] | None = None,
               page_size: int = 100) -> Iterator[dict[str, Any]]:
        """Yield every item of a Magento search endpoint, page by page."""
        page, seen = 1, 0
        while True:
            data = self.get(path, build_search_params(filters, page_size, page))
            items = data.get("items") or []
            yield from items
            seen += len(items)
            # Magento quirk: asking for a page past the end returns the LAST page again,
            # so we must stop using total_count, not by waiting for an empty page.
            if not items or seen >= data.get("total_count", 0):
                break
            page += 1

    def close(self) -> None:
        self._http.close()


@lru_cache
def get_magento_client() -> MagentoClient:
    s = get_settings()
    # a CA bundle path keeps certificate checks ON for local stores with mkcert certificates
    verify: bool | str = s.magento_ca_bundle or s.magento_verify_ssl
    return MagentoClient(s.magento_api_url, s.magento_access_token, verify)
