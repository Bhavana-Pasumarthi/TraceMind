"""In-process load against the four simulated services.

Captures the structured events those services already emit. Does not
write to Postgres; the backend persists the returned events.
"""

import asyncio
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from io import StringIO

import httpx

from simulator.failure_scenarios.definitions import SCENARIOS, Scenario
from simulator.services import inventory_service, order_service, payment_service, user_service
from simulator.services.config import settings
from simulator.services.control import SimConfigUpdate, apply_config
from simulator.services.telemetry import (
    begin_deterministic,
    end_deterministic,
    register_listener,
    unregister_listener,
)

# Fixed windows so the same seed lands on the same timestamps.
_BASES = {
    "normal": datetime(2026, 3, 1, 12, 0, tzinfo=UTC),
    "auth_config_failure": datetime(2026, 3, 1, 13, 0, tzinfo=UTC),
    "db_pool_exhaustion": datetime(2026, 3, 1, 14, 0, tzinfo=UTC),
    "payment_latency": datetime(2026, 3, 1, 15, 0, tzinfo=UTC),
}
_SCENARIO_LOCK = asyncio.Lock()
# Each (scenario, seed) pair gets its own simulated day so telemetry from one run
# can never fall inside another run's investigation window. Seeds that differ by
# a multiple of this value would share a day; the persistence layer treats a
# repeated trace as a duplicate rather than writing it twice.
_SEED_DAY_SPAN = 20_000


def run_start(scenario_id: str, seed: int) -> datetime:
    """Deterministic, seed-isolated start time for a simulated run."""
    return _BASES[scenario_id] + timedelta(days=seed % _SEED_DAY_SPAN)


def _order_client() -> httpx.AsyncClient:
    mounts = {
        f"{settings.inventory_service_url}/": httpx.ASGITransport(app=inventory_service.app),
        f"{settings.payment_service_url}/": httpx.ASGITransport(app=payment_service.app),
    }
    return httpx.AsyncClient(mounts=mounts, timeout=10.0)


def _user_client() -> httpx.AsyncClient:
    mounts = {f"{settings.order_service_url}/": httpx.ASGITransport(app=order_service.app)}
    return httpx.AsyncClient(mounts=mounts, timeout=10.0)


def _install_overrides() -> tuple[httpx.AsyncClient, httpx.AsyncClient]:
    """Install reusable clients for the lifetime of one scenario run.

    Creating and closing an AsyncClient for every synthetic request adds
    substantial overhead (especially on Windows) and makes a small seeded
    scenario take tens of seconds. A shared AsyncClient is safe here: httpx
    supports concurrent requests, and ASGITransport keeps the calls in-process.
    """
    order_client = _order_client()
    user_client = _user_client()

    async def order_client_override():
        return order_client

    async def user_client_override():
        return user_client

    order_service.app.dependency_overrides[order_service.get_http_client] = order_client_override
    user_service.app.dependency_overrides[user_service.get_http_client] = user_client_override
    return order_client, user_client


async def _clear_overrides(clients: tuple[httpx.AsyncClient, httpx.AsyncClient]) -> None:
    order_service.app.dependency_overrides.clear()
    user_service.app.dependency_overrides.clear()
    for client in clients:
        await client.aclose()


def _apply_scenario(scenario: Scenario) -> dict:
    update = SimConfigUpdate(
        auth_enabled=scenario.auth_enabled,
        db_pool_size=scenario.db_pool_size,
        payment_extra_latency_ms=scenario.payment_extra_latency_ms,
        inventory_extra_latency_ms=scenario.inventory_extra_latency_ms,
    )
    return apply_config(update, on_pool_change=payment_service.resize_pool)


def _restore_defaults() -> None:
    apply_config(
        SimConfigUpdate(
            auth_enabled=True,
            db_pool_size=20,
            payment_extra_latency_ms=0,
            inventory_extra_latency_ms=0,
        ),
        on_pool_change=payment_service.resize_pool,
    )
    inventory_service.reset_stock()


async def _one_order(client: httpx.AsyncClient, sku: str, index: int) -> int:
    response = await client.post(
        f"/users/user_{index}/orders",
        json={"sku": sku, "quantity": 1, "amount_cents": 1999},
    )
    return response.status_code


async def run_scenario(scenario_id: str, seed: int = 42) -> dict:
    async with _SCENARIO_LOCK:
        with redirect_stdout(StringIO()):
            return await _run_scenario(scenario_id, seed=seed)


async def run_scenario_with_overrides(
    scenario_id: str, seed: int = 42, **scenario_overrides
) -> dict:
    """Run a known scenario with fixed, typed knob overrides for validation."""
    scenario = replace(SCENARIOS[scenario_id], **scenario_overrides)
    async with _SCENARIO_LOCK:
        with redirect_stdout(StringIO()):
            return await _run_scenario(scenario_id, seed=seed, scenario=scenario)


async def _run_scenario(
    scenario_id: str, seed: int = 42, scenario: Scenario | None = None
) -> dict:
    scenario = scenario or SCENARIOS[scenario_id]
    events: list[dict] = []

    def _capture(event: dict) -> None:
        events.append(dict(event))

    service_clients = _install_overrides()
    inventory_service.reset_stock()
    applied = _apply_scenario(scenario)
    started = run_start(scenario_id, seed)
    begin_deterministic(seed, started.timestamp())
    register_listener(_capture)
    statuses: list[int] = []
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=user_service.app),
            base_url="http://testserver",
            timeout=10.0,
        ) as client:
            if scenario.concurrency > 1:
                statuses = list(
                    await asyncio.gather(
                        *[_one_order(client, scenario.sku, i) for i in range(scenario.requests)]
                    )
                )
            else:
                for i in range(scenario.requests):
                    statuses.append(await _one_order(client, scenario.sku, i))
    finally:
        unregister_listener(_capture)
        end_deterministic()
        _restore_defaults()
        await _clear_overrides(service_clients)

    timestamps = [e["timestamp"] for e in events if "timestamp" in e]
    return {
        "scenario_id": scenario_id,
        "seed": seed,
        "events": events,
        "http_statuses": statuses,
        "knobs": applied,
        "window_start": min(timestamps) if timestamps else started.timestamp(),
        "window_end": max(timestamps) if timestamps else started.timestamp(),
        "affected_service": scenario.affected_service,
        "ground_truth_action": scenario.ground_truth_action,
    }
