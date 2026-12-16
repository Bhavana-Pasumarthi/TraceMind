# Simulator

## Implemented (Phase 3)

Four lightweight FastAPI services forming the request chain from the
spec:

```
user-service -> order-service -> inventory-service
                               -> payment-service
```

- `services/user_service.py` — entry point; simulated auth check, then
  forwards to order-service. Setting `auth_enabled=False` (the
  AUTH_CONFIG_FAILURE scenario, Phase 5) makes every request fail auth.
- `services/order_service.py` — orchestrates: reserves inventory, then
  charges payment. Propagates a single `trace_id`/`request_id` pair
  across every downstream call so the full chain is traceable.
- `services/inventory_service.py` — in-memory stock, leaf service.
- `services/payment_service.py` — simulates a DB connection pool
  (`asyncio.Semaphore` sized by `db_pool_size`); this is what
  DB_POOL_EXHAUSTION (Phase 5) will manipulate.
- `services/telemetry.py` / `services/tracing.py` — every service emits
  structured JSON log lines and trace spans to stdout, shaped to match
  the `logs`/`traces` table columns 1:1 — Phase 4's generators will
  capture these into Postgres rather than parsing free-text logs.

Run locally (requires Docker):
```bash
docker compose up inventory-service payment-service order-service user-service
curl -X POST http://localhost:8010/users/user_1/orders \
  -H "Content-Type: application/json" \
  -d '{"sku": "sku-widget", "quantity": 1, "amount_cents": 1999}'
```

Test without Docker (in-process, all four services wired via httpx
ASGITransport — no real network calls):
```bash
cd tracemind
pip install -r simulator/requirements.txt
pytest simulator/tests -v
```

## Not yet implemented

- `generators/` — Phase 4: runs load against these services and
  translates responses/latencies/errors into `logs`/`metrics`/`traces`
  rows in Postgres.
- `failure_scenarios/` — Phase 5: one file per failure scenario
  (trigger, expected evidence, ground truth), building on the knobs
  already wired into `services/config.py` (`db_pool_size`,
  `inventory_extra_latency_ms`, `payment_extra_latency_ms`,
  `auth_enabled`).
