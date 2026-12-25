"""All settings come from environment variables (or a .env file during local runs)."""

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def normalize_db_url(url: str) -> str:
    """Hosting providers hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver name."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"), extra="ignore"
    )

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/northwind"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Tried in order when a model is overloaded, timing out or missing (see app/ai/llm.py).
    gemini_fallback_models: str = "gemini-3.6-flash,gemini-3.5-flash"
    gemini_timeout_seconds: int = 45
    gemini_base_url: str = ""  # tests only: point the real SDK at a local stand-in server
    # Grok (xAI), the second provider. Leave the key empty to use Gemini only.
    xai_api_key: str = ""
    xai_base_url: str = "https://api.grok.com/v1"
    grok_model: str = "grok-4.3"
    grok_fallback_models: str = ""
    # Which provider is tried first; a provider without a key is skipped.
    ai_provider_order: str = "gemini,grok"
    seed_password: str = "Northwind@123"
    seed_dir: Path = REPO_DIR / "seed"
    static_dir: Path = BACKEND_DIR / "static"
    cookie_secure: bool = False
    session_hours: int = 12
    hrms_today: date | None = None
    host: str = "0.0.0.0"
    port: int = 8000

    @field_validator("database_url")
    @classmethod
    def _normalize(cls, v: str) -> str:
        return normalize_db_url(v.strip())

    @field_validator("hrms_today", mode="before")
    @classmethod
    def _empty_date(cls, v):
        return None if v in ("", None) else v

    @field_validator("gemini_api_key", "xai_api_key")
    @classmethod
    def _strip_key(cls, v: str) -> str:
        return v.strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
