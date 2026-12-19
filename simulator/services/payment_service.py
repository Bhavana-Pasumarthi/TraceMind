"""
payment-service — the service every failure scenario in the spec that
mentions "database" actually targets.

`_pool` is a simulated connection pool (an asyncio.Semaphore sized by
settings.db_pool_size, not a real Postgres pool — this service doesn't
persist anything). Each charge briefly "holds" a connection; if the pool
is exhausted, callers wait up to POOL_WAIT_TIMEOUT_MS and then get a
DatabaseConnectionTimeout — this is what DB_POOL_EXHAUSTION (Phase 5)
exercises by shrinking db_pool_size and running concurrent load.
"""

import asyncio
import random
import time

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from simulator.services.config import settings
from simulator.services.control import install_control_routes
from simulator.services.telemetry import emit_log
from simulator.services.tracing import traced_operation

app = FastAPI(title="payment-service")

_pool = asyncio.Semaphore(settings.db_pool_size)
POOL_WAIT_TIMEOUT_MS = 300
# How long a "connection" is held to do simulated DB work.
QUERY_TIME_MS = (20, 80)


def resize_pool(size: int) -> None:
    """Replace the simulated pool. The semaphore is created at import, so
    failure scenarios must call this after changing settings.db_pool_size."""
    global _pool
    _pool = asyncio.Semaphore(max(1, int(size)))


install_control_routes(app, on_pool_change=resize_pool)


class ChargeRequest(BaseModel):
    order_id: str
    amount_cents: int


class ChargeResponse(BaseModel):
    order_id: str
    status: str
    charge_id: str


@app.get("/health")
def health():
    return {"status": "ok", "service": "payment-service", "db_pool_size": settings.db_pool_size}


@app.post("/payments/charge", response_model=ChargeResponse)
async def charge(
    req: ChargeRequest,
    x_request_id: str = Header(...),
    x_trace_id: str = Header(...),
):
    with traced_operation("payment-service", "charge", x_trace_id, x_request_id):
        if settings.payment_extra_latency_ms:
            await asyncio.sleep(settings.payment_extra_latency_ms / 1000)

        try:
            # Known simplification: asyncio.wait_for() cancelling a
            # Semaphore.acquire() has a documented edge case where, in
            # rare timing, the permit is acquired right as the timeout
            # fires and is never released (see CPython asyncio docs).
            # For this simulator that would very slightly and rarely
            # shrink the effective pool size under heavy contention —
            # acceptable for a portfolio project's failure-scenario
            # simulator, but worth naming rather than presenting this
            # as airtight concurrency code.
            await asyncio.wait_for(_pool.acquire(), timeout=POOL_WAIT_TIMEOUT_MS / 1000)
        except TimeoutError:
            emit_log(
                service="payment-service",
                level="ERROR",
                message="Connection pool exhausted",
                request_id=x_request_id,
                trace_id=x_trace_id,
                endpoint="/payments/charge",
                error_type="DatabaseConnectionTimeout",
            )
            raise HTTPException(status_code=503, detail="Database connection pool exhausted") from None

        try:
            await asyncio.sleep(random.uniform(*QUERY_TIME_MS) / 1000)
            charge_id = f"chg_{int(time.time() * 1000)}"
            emit_log(
                service="payment-service",
                level="INFO",
                message=f"Charged order {req.order_id} for {req.amount_cents} cents",
                request_id=x_request_id,
                trace_id=x_trace_id,
                endpoint="/payments/charge",
            )
            return ChargeResponse(order_id=req.order_id, status="charged", charge_id=charge_id)
        finally:
            _pool.release()
