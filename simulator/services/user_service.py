"""
user-service — entry point of the request chain.

Does a trivial simulated auth check before forwarding to order-service.
`settings.auth_enabled` toggling off is exactly what the
AUTH_CONFIG_FAILURE scenario (Phase 5) injects — a misconfiguration
that makes every request fail auth, independent of anything about the
user or their credentials.
"""

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from simulator.services.config import settings
from simulator.services.control import install_control_routes
from simulator.services.telemetry import emit_log, new_request_id, new_trace_id
from simulator.services.tracing import traced_operation

app = FastAPI(title="user-service")
install_control_routes(app)


class PlaceOrderRequest(BaseModel):
    sku: str
    quantity: int
    amount_cents: int


async def get_http_client():
    async with httpx.AsyncClient(timeout=5.0) as client:
        yield client


@app.get("/health")
def health():
    return {"status": "ok", "service": "user-service"}


@app.post("/users/{user_id}/orders")
async def place_order(
    user_id: str,
    req: PlaceOrderRequest,
    client: httpx.AsyncClient = Depends(get_http_client),
    authorization: str | None = Header(default=None),
):
    request_id = new_request_id()
    trace_id = new_trace_id()

    with traced_operation("user-service", "place_order", trace_id, request_id):
        if not settings.auth_enabled:
            emit_log(
                service="user-service",
                level="ERROR",
                message=f"Auth rejected for user {user_id}: authentication is misconfigured",
                request_id=request_id,
                trace_id=trace_id,
                endpoint=f"/users/{user_id}/orders",
                error_type="AuthConfigurationError",
            )
            raise HTTPException(status_code=401, detail="Authentication failed")

        headers = {"x-request-id": request_id, "x-trace-id": trace_id}
        resp = await client.post(
            f"{settings.order_service_url}/orders",
            json=req.model_dump(),
            headers=headers,
        )
        emit_log(
            service="user-service",
            level="INFO",
            message=f"Order request for user {user_id} forwarded (status {resp.status_code})",
            request_id=request_id,
            trace_id=trace_id,
            endpoint=f"/users/{user_id}/orders",
        )
        if resp.is_error:
            try:
                error_body = resp.json()
            except ValueError:
                error_body = {"detail": resp.text}
            return JSONResponse(status_code=resp.status_code, content=error_body)
        return resp.json()
