"""
Centralized application configuration.

All configuration is read from environment variables (see .env.example).
Nothing is hard-coded here — this is the single place the rest of the
codebase imports settings from, so there's one source of truth for how
the app is configured in dev, test, and (hypothetically) prod.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Environment
    environment: str = "development"
    log_level: str = "INFO"
    api_access_token: str | None = None
    cors_origins: list[str] = Field(default_factory=list)

    # Database
    database_url: str = "postgresql+psycopg://tracemind:tracemind@localhost:5432/tracemind"

    # Backend
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    validation_service_url: str = "http://validation-runner:8100"
    retrieval_min_score: float = 0.45
    # Wall-clock budget for one investigation; stages check it between steps and
    # each database statement is capped by the remaining budget.
    investigation_timeout_seconds: int = Field(default=60, ge=1, le=600)

    # Optional provider settings; the deterministic workflow requires no key.
    llm_provider: str = "none"
    llm_model: str | None = None
    llm_api_key: str | None = None

    # Simulator
    simulator_seed: int = 42


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor — avoids re-parsing env vars on every call."""
    return Settings()
