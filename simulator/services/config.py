"""
Shared config for the four simulated services.

Two things worth noting for later phases:

1. `db_pool_size` exists here (not just in the real backend) because the
   DB_POOL_EXHAUSTION failure scenario (Phase 5) works by shrinking
   *this* value for payment-service and re-running load — it's a
   simulated pool, not a real Postgres connection pool, since these
   services don't persist anything themselves.
2. Service URLs default to Docker Compose service names (`http://
   order-service:8001`) but are overridable via env vars so tests and
   local (non-Docker) runs can point at `localhost` instead.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class SimulatorSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SIM_", extra="ignore")

    user_service_url: str = "http://user-service:8000"
    order_service_url: str = "http://order-service:8001"
    payment_service_url: str = "http://payment-service:8002"
    inventory_service_url: str = "http://inventory-service:8003"

    # Manipulated by failure scenarios (Phase 5), e.g. DB_POOL_EXHAUSTION
    # reduces this from its default to simulate connection pool pressure.
    db_pool_size: int = 20

    # Manipulated by DOWNSTREAM_LATENCY / API_TIMEOUT scenarios.
    inventory_extra_latency_ms: int = 0
    payment_extra_latency_ms: int = 0

    # Manipulated by AUTH_CONFIG_FAILURE scenario.
    auth_enabled: bool = True


settings = SimulatorSettings()
