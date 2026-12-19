"""Regression tests: one simulator run must not leak into another's investigation."""

from datetime import timedelta

import pytest
from app.database.session import SessionLocal
from app.services.investigation import investigate
from app.services.simulator_ingest import persist_run
from simulator.generators.harness import run_scenario, run_start

SEED_A, SEED_B = 61_001, 61_002


def test_each_seed_gets_its_own_day():
    first = run_start("db_pool_exhaustion", SEED_A)
    second = run_start("db_pool_exhaustion", SEED_B)
    # Investigation windows span -5/+15 minutes, so a day apart cannot overlap.
    assert abs(second - first) >= timedelta(days=1)
    assert run_start("db_pool_exhaustion", SEED_A) == first


@pytest.mark.asyncio
async def test_second_run_does_not_change_first_runs_evidence():
    first_run = await run_scenario("db_pool_exhaustion", seed=SEED_A)
    first = persist_run(first_run, seed=SEED_A)
    with SessionLocal() as db:
        before = investigate(db, first["incident_id"])

    second_run = await run_scenario("db_pool_exhaustion", seed=SEED_B)
    persist_run(second_run, seed=SEED_B)
    with SessionLocal() as db:
        after = investigate(db, first["incident_id"])

    assert len(after["evidence"]) == len(before["evidence"])
    assert after["hypotheses"][0]["supporting_evidence_ids"] != []
    assert (
        after["hypotheses"][0]["remediations"][0]["action_type"]
        == before["hypotheses"][0]["remediations"][0]["action_type"]
        == "increase_db_pool_size"
    )


@pytest.mark.asyncio
async def test_persisting_the_same_seed_twice_does_not_duplicate_telemetry():
    result = await run_scenario("payment_latency", seed=SEED_A)
    first = persist_run(result, seed=SEED_A)
    second = persist_run(result, seed=SEED_A)

    assert second["reused_existing_telemetry"] is True
    assert second["reused_incident"] is True
    assert second["incident_id"] == first["incident_id"]
    assert second["logs_written"] == second["traces_written"] == second["metrics_written"] == 0
