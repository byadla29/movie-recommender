"""Configuration from environment variables (12-factor).

Every value comes from the environment (or a git-ignored `.env` when running outside
Docker). `database_url` is a SecretStr so it is masked if settings are ever printed/logged.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_name: str = "catalog-service"
    environment: Literal["local", "test", "ci", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # e.g. postgresql+psycopg://catalog_svc:<password>@127.0.0.1:5433/catalog_db
    # (127.0.0.1, not "localhost": on Windows localhost tries IPv6 first and can stall.)
    database_url: SecretStr
    db_connect_timeout_seconds: int = 2

    alembic_ini_path: Path = SERVICE_ROOT / "alembic.ini"

    # Poster URLs are built at read time: <base>/<size><poster_path>. Only this base is ever
    # used, and stored paths can't contain a host (DB check), so we never link elsewhere.
    poster_base_url: str = "https://image.tmdb.org/t/p"

    # Wikidata import (docs/adr/0002). Wikimedia requires automated clients to name a way to
    # contact their owner in the User-Agent; without it requests are refused (HTTP 403).
    # Set WIKIDATA_CONTACT (an email or URL) in .env: it is sent only to Wikidata.
    wikidata_contact: SecretStr | None = None
    wikidata_sparql_url: str = "https://query.wikidata.org/sparql"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
