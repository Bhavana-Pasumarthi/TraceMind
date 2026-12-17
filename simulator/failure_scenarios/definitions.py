"""Failure scenarios for the simulated order path.

`ground_truth_action` is for tests and the evaluation label on the
incident row. The investigation pipeline must not import this module.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    requests: int
    concurrency: int
    sku: str
    auth_enabled: bool = True
    db_pool_size: int = 20
    payment_extra_latency_ms: int = 0
    inventory_extra_latency_ms: int = 0
    # None means healthy traffic and no incident is expected.
    ground_truth_action: str | None = None
    affected_service: str | None = None


SCENARIOS: dict[str, Scenario] = {
    "normal": Scenario(
        scenario_id="normal",
        requests=12,
        concurrency=1,
        sku="sku-widget",
    ),
    "auth_config_failure": Scenario(
        scenario_id="auth_config_failure",
        requests=8,
        concurrency=1,
        sku="sku-widget",
        auth_enabled=False,
        ground_truth_action="restore_auth_config",
        affected_service="user-service",
    ),
    "db_pool_exhaustion": Scenario(
        scenario_id="db_pool_exhaustion",
        requests=24,
        concurrency=24,
        sku="sku-widget",
        db_pool_size=1,
        ground_truth_action="increase_db_pool_size",
        affected_service="payment-service",
    ),
    "payment_latency": Scenario(
        scenario_id="payment_latency",
        requests=4,
        concurrency=1,
        sku="sku-widget",
        payment_extra_latency_ms=1200,
        ground_truth_action="clear_payment_latency",
        affected_service="payment-service",
    ),
}

SCENARIO_ORDER = ("normal", "auth_config_failure", "db_pool_exhaustion", "payment_latency")
