"""
inventory-service — leaf service in the request chain.

Holds in-memory stock levels (this is a simulator, not a real
warehouse system — the point is to produce realistic request/response/
latency/error behavior for TraceMind to investigate later, not to be a
correct inventory system). `inventory_extra_latency_ms` lets failure
scenarios (Phase 5) inject artificial slowness here to simulate
DOWNSTREAM_LATENCY / API_TIMEOUT conditions.
"""

import asyncio
import time

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from simulator.services.config import settings
from simulator.services.control import install_control_routes
from simulator.services.telemetry import emit_log
from simulator.services.tracing import traced_operation

app = FastAPI(title="inventory-service")
install_control_routes(app)

# Deliberately small so RESOURCE_SATURATION / stock-out scenarios are easy to trigger.
_STOCK: dict[str, int] = {"sku-widget": 50, "sku-gadget": 10, "sku-gizmo": 0}


class ReserveRequest(BaseModel):
    sku: str
    quantity: int


class ReserveResponse(BaseModel):
    sku: str
    reserved: int
    remaining: int


@app.get("/health")
def health():
    return {"status": "ok", "service": "inventory-service"}


@app.post("/inventory/reserve", response_model=ReserveResponse)
async def reserve(
    req: ReserveRequest,
    x_request_id: str = Header(...),
    x_trace_id: str = Header(...),
):
    with traced_operation("inventory-service", "reserve", x_trace_id, x_request_id):
        if settings.inventory_extra_latency_ms:
            await asyncio.sleep(settings.inventory_extra_latency_ms / 1000)

        available = _STOCK.get(req.sku, 0)
        if available < req.quantity:
            emit_log(
                service="inventory-service",
                level="WARNING",
                message=f"Insufficient stock for {req.sku}: requested {req.quantity}, available {available}",
                request_id=x_request_id,
                trace_id=x_trace_id,
                endpoint="/inventory/reserve",
                error_type="InsufficientStock",
            )
            raise HTTPException(status_code=409, detail="Insufficient stock")

        _STOCK[req.sku] = available - req.quantity
        emit_log(
            service="inventory-service",
            level="INFO",
            message=f"Reserved {req.quantity} of {req.sku}",
            request_id=x_request_id,
            trace_id=x_trace_id,
            endpoint="/inventory/reserve",
        )
        return ReserveResponse(sku=req.sku, reserved=req.quantity, remaining=_STOCK[req.sku])


@app.post("/inventory/_reset")
def reset_stock():
    """Test/demo helper — resets in-memory stock to defaults. Not part of the "real" API surface."""
    global _STOCK
    _STOCK = {"sku-widget": 50, "sku-gadget": 10, "sku-gizmo": 0}
    return {"status": "reset"}
