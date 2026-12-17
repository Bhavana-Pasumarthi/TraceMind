"""
Phase 3 exit criteria: "services runnable, produce a request chain."

Rather than requiring Docker to be running to prove that, this test
wires all four FastAPI apps together in-process using httpx's
ASGITransport (one per service, mounted by URL prefix) so a single test
process can exercise the full chain:

    user-service -> order-service -> inventory-service
                                   -> payment-service

with zero real network calls. This is also how you'd want to test
service-to-service logic in CI without spinning up containers.
"""

import httpx
import pytest

from simulator.services import inventory_service, order_service, payment_service, user_service
from simulator.services.config import settings


def _build_order_client() -> httpx.AsyncClient:
    """An httpx client for order-service's own outbound calls, routed
    in-process to the real inventory/payment FastAPI apps."""
    mounts = {
        f"{settings.inventory_service_url}/": httpx.ASGITransport(app=inventory_service.app),
        f"{settings.payment_service_url}/": httpx.ASGITransport(app=payment_service.app),
    }
    return httpx.AsyncClient(mounts=mounts, timeout=5.0)


def _build_user_client() -> httpx.AsyncClient:
    """An httpx client for user-service's own outbound call to order-service."""
    mounts = {
        f"{settings.order_service_url}/": httpx.ASGITransport(app=order_service.app),
    }
    return httpx.AsyncClient(mounts=mounts, timeout=5.0)


@pytest.fixture(autouse=True)
def wire_dependencies_in_process():
    """Override each service's outbound-HTTP dependency so the whole
    chain runs in one process. Reset stock and restore overrides after
    each test so tests don't leak state into each other."""

    async def order_client_override():
        async with _build_order_client() as client:
            yield client

    async def user_client_override():
        async with _build_user_client() as client:
            yield client

    order_service.app.dependency_overrides[order_service.get_http_client] = order_client_override
    user_service.app.dependency_overrides[user_service.get_http_client] = user_client_override

    yield

    order_service.app.dependency_overrides.clear()
    user_service.app.dependency_overrides.clear()
    inventory_service.reset_stock()


@pytest.mark.asyncio
async def test_full_request_chain_succeeds_for_in_stock_item():
    transport = httpx.ASGITransport(app=user_service.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/users/user_1/orders",
            json={"sku": "sku-widget", "quantity": 2, "amount_cents": 2500},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "created"
    assert body["charge_id"].startswith("chg_")


@pytest.mark.asyncio
async def test_full_request_chain_fails_for_out_of_stock_item():
    transport = httpx.ASGITransport(app=user_service.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/users/user_1/orders",
            # sku-gizmo starts with 0 stock — see inventory_service._STOCK
            json={"sku": "sku-gizmo", "quantity": 1, "amount_cents": 999},
        )

    # The failure status is propagated through user-service to the caller.
    assert response.status_code == 409
    body = response.json()
    assert body["detail"] == "Could not reserve inventory"


@pytest.mark.asyncio
async def test_auth_config_failure_scenario_blocks_all_requests():
    """
    Confirms the AUTH_CONFIG_FAILURE failure scenario's mechanism works:
    flipping settings.auth_enabled off rejects every request with 401,
    regardless of the order/inventory/payment services underneath.
    """
    original = settings.auth_enabled
    settings.auth_enabled = False
    try:
        transport = httpx.ASGITransport(app=user_service.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.post(
                "/users/user_1/orders",
                json={"sku": "sku-widget", "quantity": 1, "amount_cents": 500},
            )
        assert response.status_code == 401
    finally:
        settings.auth_enabled = original
