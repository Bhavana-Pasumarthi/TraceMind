"""Generator tests that do not need Postgres."""

import pytest

from simulator.generators.harness import run_scenario


@pytest.mark.asyncio
async def test_auth_scenario_emits_auth_errors_only_on_user_service():
    result = await run_scenario("auth_config_failure", seed=42)
    auth_logs = [
        e
        for e in result["events"]
        if e["kind"] == "log" and e.get("error_type") == "AuthConfigurationError"
    ]
    assert len(auth_logs) >= 5
    assert all(e["service"] == "user-service" for e in auth_logs)
    assert all(code == 401 for code in result["http_statuses"])
    services = {e["service"] for e in result["events"]}
    assert "payment-service" not in services


@pytest.mark.asyncio
async def test_same_seed_repeats_request_ids():
    first = await run_scenario("normal", seed=42)
    second = await run_scenario("normal", seed=42)
    ids1 = [e["request_id"] for e in first["events"] if e["kind"] == "log"]
    ids2 = [e["request_id"] for e in second["events"] if e["kind"] == "log"]
    assert ids1 == ids2
    assert ids1


@pytest.mark.asyncio
async def test_pool_scenario_emits_connection_timeouts():
    result = await run_scenario("db_pool_exhaustion", seed=42)
    timeouts = [
        e
        for e in result["events"]
        if e["kind"] == "log" and e.get("error_type") == "DatabaseConnectionTimeout"
    ]
    assert len(timeouts) >= 3
    assert all(e["service"] == "payment-service" for e in timeouts)
    assert 503 in result["http_statuses"]


@pytest.mark.asyncio
async def test_payment_latency_spans_are_slow():
    result = await run_scenario("payment_latency", seed=42)
    spans = [
        e
        for e in result["events"]
        if e["kind"] == "span" and e["service"] == "payment-service"
    ]
    assert spans
    assert sum(e["duration_ms"] for e in spans) / len(spans) >= 500
