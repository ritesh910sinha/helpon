"""Tenants: each store that embeds the widget (site key, allowed websites, data collection, UI texts)."""
from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from helpon.core.config import CONFIG_DIR


@dataclass
class Tenant:
    id: str
    name: str
    site_key: str
    allowed_origins: list[str] = field(default_factory=list)
    collection: str | None = None
    language: str = "en"
    theme_color: str = "#1f6feb"
    greeting: str = ""
    currency: str = ""
    theme: dict = field(default_factory=dict)      # widget look: colors, font, launcher, cards... (widget.js)
    starter_prompts: dict[str, list[str]] = field(default_factory=dict)

    def allows(self, origin: str | None) -> bool:
        return bool(origin) and origin.rstrip("/") in {o.rstrip("/") for o in self.allowed_origins}


class TenantRegistry:
    def __init__(self, tenants: list[Tenant]):
        self._by_key = {t.site_key: t for t in tenants}
        self.tenants = tenants

    def by_site_key(self, key: str | None) -> Tenant | None:
        return self._by_key.get(key or "")

    def all_origins(self) -> list[str]:
        return sorted({o.rstrip("/") for t in self.tenants for o in t.allowed_origins})


def parse_tenants(data: dict) -> TenantRegistry:
    tenants = []
    for tid, cfg in (data.get("tenants") or {}).items():
        if not cfg or not cfg.get("site_key"):
            continue
        tenants.append(Tenant(
            id=tid, name=cfg.get("name", tid), site_key=cfg["site_key"],
            allowed_origins=cfg.get("allowed_origins", []), collection=cfg.get("collection") or None,
            language=cfg.get("language", "en"), theme_color=cfg.get("theme_color", "#1f6feb"),
            greeting=cfg.get("greeting", ""), currency=cfg.get("currency", ""),
            theme=cfg.get("theme") or {},
            starter_prompts=cfg.get("starter_prompts", {}),
        ))
    return TenantRegistry(tenants)


@lru_cache
def get_tenants() -> TenantRegistry:
    path = CONFIG_DIR / "tenants.yaml"
    return parse_tenants(yaml.safe_load(path.read_text()) if path.exists() else {})
