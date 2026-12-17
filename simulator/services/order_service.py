"""
order-service — the middle of the request chain from the spec:

    User -> Order Service -> Inventory Service
                          -> Payment Service -> (simulated) Postgres

`get_http_client` is a FastAPI dependency (not a module-level client) so
tests can override it with an httpx.AsyncClient wired to an in-process
ASGITransport pointed at the actual inventory/payment FastAPI apps —
that gives genuine end-to-end request-chain testing without real
sockets or Docker. See simulator/tests/test_request_flow.py.
"""

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from simulator.services.config import settings
from simulator.services.control import install_control_routes
from simulator.services.telemetry import emit_log, new_request_id, new_trace_id
from simulator.services.tracing import traced_operation

app = FastAPI(title="order-service")
install_control_routes(app)


class CreateOrderRequest(BaseModel):
    sku: str
    quantity: int
    amount_cents: int


class CreateOrderResponse(BaseModel):
    order_id: str
    status: str
    charge_id: str


async def get_http_client():
    async with httpx.AsyncClient(timeout=5.0) as client:
        yield client


@app.get("/health")
def health():
    return {"status": "ok", "service": "order-service"}


@app.post("/orders", response_model=CreateOrderResponse)
async def create_order(
    req: CreateOrderRequest,
    client: httpx.AsyncClient = Depends(get_http_client),
    x_request_id: str | None = Header(default=None),
    x_trace_id: str | None = Header(default=None),
):
    request_id = x_request_id or new_request_id()
    trace_id = x_trace_id or new_trace_id()
    headers = {"x-request-id": request_id, "x-trace-id": trace_id}
    order_id = f"order_{request_id}"

    with traced_operation("order-service", "create_order", trace_id, request_id):
        # 1. Reserve inventory
        try:
            inv_resp = await client.post(
                f"{settings.inventory_service_url}/inventory/reserve",
                json={"sku": req.sku, "quantity": req.quantity},
                headers=headers,
            )
            inv_resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            emit_log(
                service="order-service",
                level="ERROR",
                message=f"Inventory reservation failed for order {order_id}: {exc}",
                request_id=request_id,
                trace_id=trace_id,
                endpoint="/orders",
                error_type="InventoryReservationFailed",
            )
            raise HTTPException(status_code=409, detail="Could not reserve inventory") from exc

        # 2. Charge payment
        try:
            pay_resp = await client.post(
                f"{settings.payment_service_url}/payments/charge",
                json={"order_id": order_id, "amount_cents": req.amount_cents},
                headers=headers,
            )
            pay_resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            emit_log(
                service="order-service",
                level="ERROR",
                message=f"Payment failed for order {order_id}: {exc}",
                request_id=request_id,
                trace_id=trace_id,
                endpoint="/orders",
                error_type="PaymentFailed",
            )
            # Preserve a dependency-unavailable response so clients can
            # distinguish transient service exhaustion from a bad request.
            status_code = 503 if exc.response.status_code == 503 else 502
            raise HTTPException(status_code=status_code, detail="Payment failed") from exc

        charge_id = pay_resp.json()["charge_id"]
        emit_log(
            service="order-service",
            level="INFO",
            message=f"Order {order_id} created successfully",
            request_id=request_id,
            trace_id=trace_id,
            endpoint="/orders",
        )
        return CreateOrderResponse(order_id=order_id, status="created", charge_id=charge_id)
