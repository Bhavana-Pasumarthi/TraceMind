# Deterministic service simulator

Four FastAPI services form the order path:

```text
user-service → order-service → inventory-service
                            └→ payment-service
```

The in-process harness connects these apps through HTTPX ASGI transports. A
seeded scenario captures structured log and span events; the backend maps the
captured events to PostgreSQL rows.

## Supported scenarios

| ID | Injected condition | Observed failure signature |
|---|---|---|
| `normal` | No injected failure | Successful request chain |
| `auth_config_failure` | Authentication disabled | `AuthConfigurationError`, 401 |
| `db_pool_exhaustion` | Payment pool size one under concurrency | `DatabaseConnectionTimeout`, 503, queue pressure |
| `payment_latency` | Added payment latency | Payment spans over one second |

## Commands

From the repository root:

```bash
docker compose run --rm backend python scripts/generate_incidents.py \
  --scenario db_pool_exhaustion --seed 42

docker compose run --rm backend pytest simulator/tests -q
```

The `run_scenario_with_overrides` helper is intended for the fixed remediation
validation profiles. Concurrent scenario runs are serialized because the
simulator shares in-process service configuration.

Metrics are deterministic workload estimates, not host CPU or memory
measurements. The payment “database pool” is an `asyncio.Semaphore`, not a
real PostgreSQL connection pool.
