"""Central settings: secrets from .env, tunables from config/settings.yaml."""
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
# HELPON_CONFIG_DIR is set in Docker, where the package lives in site-packages
CONFIG_DIR = Path(os.getenv("HELPON_CONFIG_DIR", str(ROOT_DIR / "config")))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_key: str = "change-me"

    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str = ""

    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "helpon_docs"

    redis_url: str = "redis://localhost:6379/0"


    magento_api_url: str = ""
    magento_consumer_key: str = ""
    magento_consumer_secret: str = ""
    magento_access_token: str = ""
    magento_access_token_secret: str = ""
    magento_verify_ssl: bool = True   # set false ONLY for a local store with a self-signed cert
    magento_ca_bundle: str = ""       # better than disabling: path to the CA that signed the store's cert
                                     # (mkcert: "$(mkcert -CAROOT)/rootCA.pem")

    yaml_config: dict[str, Any] = {}

    def section(self, name: str) -> dict[str, Any]:
        return self.yaml_config.get(name, {})


@lru_cache
def get_settings() -> Settings:
    cfg_path = CONFIG_DIR / "settings.yaml"
    yaml_cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    return Settings(yaml_config=yaml_cfg or {})
