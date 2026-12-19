"""Investigation reliability: timeout, idempotency, concurrency, stale runs, scoping."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from app.agents import workflow
from app.database.session import SessionLocal
from app.errors import InvestigationConflict, InvestigationTimeout
from app.main import app
from app.models import Evidence, Incident, Investigation
from app.models.enums import IncidentStatus, InvestigationStatus
from app.services import investigation as investigation_service
from app.services.investigation import investigate
from app.services.simulator_ingest import persist_run
from fastapi.testclient import TestClient
from simulator.generators.harness import run_scenario
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

client = TestClient(app)


async def make_incident(seed: int, scenario: str = "db_pool_exhaustion") -> int:
    result = await run_scenario(scenario, seed=seed)
    incident_id = persist_run(result, seed=seed)["incident_id"]
    reset_incident_runs(incident_id)
    return incident_id


def reset_incident_runs(incident_id: int) -> None:
    """Delete every investigation artifact of an incident so tests can be re-run."""
    with SessionLocal() as db:
        params = {"i": incident_id}
        scope = "SELECT id FROM investigations WHERE incident_id = :i"
        for sql in (
            f"DELETE FROM validation_runs WHERE remediation_id IN "
            f"(SELECT id FROM remediations WHERE investigation_id IN ({scope}))",
            f"DELETE FROM remediations WHERE investigation_id IN ({scope})",
            f"DELETE FROM hypotheses WHERE investigation_id IN ({scope})",
            "DELETE FROM evidence WHERE incident_id = :i",
            "DELETE FROM investigations WHERE incident_id = :i",
        ):
            db.execute(text(sql), params)
        db.commit()


def investigations_for(incident_id: int) -> list[Investigation]:
    with SessionLocal() as db:
        return list(db.scalars(select(Investigation).where(Investigation.incident_id == incident_id)))


def test_check_deadline_only_raises_once_the_budget_is_spent():
    workflow.check_deadline(None)
    workflow.check_deadline(10**12)
    with pytest.raises(InvestigationTimeout):
        workflow.check_deadline(0.0)


@pytest.mark.asyncio
async def test_overall_timeout_fails_the_run_and_reopens_the_incident(monkeypatch):
    incident_id = await make_incident(62_001)
    # The workflow sees a clock far past any deadline, so its first stage aborts.
    monkeypatch.setattr(workflow, "time", SimpleNamespace(monotonic=lambda: 10**12))
    with SessionLocal() as db, pytest.raises(InvestigationTimeout):
        investigate(db, incident_id, timeout_seconds=5)
    monkeypatch.undo()

    (run,) = investigations_for(incident_id)
    assert run.status == InvestigationStatus.FAILED
    assert run.finished_at is not None
    assert run.plan_json["error"] == "InvestigationTimeout"
    with SessionLocal() as db:
        assert db.get(Incident, incident_id).status == IncidentStatus.OPEN


@pytest.mark.asyncio
async def test_unexpected_failure_marks_only_its_own_run(monkeypatch):
    incident_id = await make_incident(62_002)

    def boom(*_args):
        raise RuntimeError("worker crashed")

    monkeypatch.setattr(investigation_service, "run_investigation_graph", boom)
    with SessionLocal() as db, pytest.raises(RuntimeError):
        investigate(db, incident_id)
    (run,) = investigations_for(incident_id)
    assert (run.status, run.plan_json["error"]) == (InvestigationStatus.FAILED, "RuntimeError")


@pytest.mark.asyncio
async def test_second_concurrent_investigation_is_rejected_by_the_database():
    incident_id = await make_incident(62_003)
    with SessionLocal() as db:
        db.add(Investigation(
            incident_id=incident_id,
            started_at=datetime.now(UTC),
            status=InvestigationStatus.RUNNING,
        ))
        db.commit()

    with SessionLocal() as db, pytest.raises(InvestigationConflict):
        investigate(db, incident_id)

    # The constraint itself, independent of the service code:
    with SessionLocal() as db:
        db.add(Investigation(
            incident_id=incident_id,
            started_at=datetime.now(UTC),
            status=InvestigationStatus.RUNNING,
        ))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.asyncio
async def test_conflict_is_a_409_with_the_error_envelope():
    incident_id = await make_incident(62_004)
    with SessionLocal() as db:
        db.add(Investigation(
            incident_id=incident_id,
            started_at=datetime.now(UTC),
            status=InvestigationStatus.RUNNING,
        ))
        db.commit()

    response = client.post(f"/api/incidents/{incident_id}/investigations")
    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "conflict"
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    assert body["detail"] == body["error"]["message"]


@pytest.mark.asyncio
async def test_abandoned_running_row_does_not_block_new_investigations():
    incident_id = await make_incident(62_005)
    with SessionLocal() as db:
        db.add(Investigation(
            incident_id=incident_id,
            started_at=datetime.now(UTC) - timedelta(hours=1),
            status=InvestigationStatus.RUNNING,
        ))
        db.commit()
    with SessionLocal() as db:
        finding = investigate(db, incident_id)
    statuses = sorted(run.status.value for run in investigations_for(incident_id))
    assert statuses == ["completed", "failed"]
    assert finding["hypotheses"]


@pytest.mark.asyncio
async def test_idempotency_key_replays_the_original_investigation():
    incident_id = await make_incident(62_006)
    headers = {"Idempotency-Key": "retry-key-0001"}
    first = client.post(f"/api/incidents/{incident_id}/investigations", headers=headers)
    second = client.post(f"/api/incidents/{incident_id}/investigations", headers=headers)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["idempotent_replay"] is True
    assert len(investigations_for(incident_id)) == 1

    other = client.post(
        f"/api/incidents/{incident_id}/investigations", headers={"Idempotency-Key": "retry-key-0002"}
    )
    assert other.status_code == 201 and other.json()["id"] != first.json()["id"]


def test_malformed_idempotency_key_is_a_validation_error():
    response = client.post("/api/incidents/1/investigations", headers={"Idempotency-Key": "bad key!"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.asyncio
async def test_rerun_creates_a_new_investigation_with_its_own_evidence():
    incident_id = await make_incident(62_007)
    with SessionLocal() as db:
        first = investigate(db, incident_id)
        second = investigate(db, incident_id)
        counts = dict(db.execute(
            select(Evidence.investigation_id, func.count()).group_by(Evidence.investigation_id)
        ).all())
    assert first["id"] != second["id"]
    assert counts[first["id"]] == counts[second["id"]] == len(first["evidence"])
    assert {item["id"] for item in first["evidence"]}.isdisjoint(item["id"] for item in second["evidence"])


def test_migration_0002_created_columns_and_guards():
    with SessionLocal() as db:
        indexes = {row[0] for row in db.execute(text("SELECT indexname FROM pg_indexes"))}
        columns = {
            (row[0], row[1])
            for row in db.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE column_name IN ('simulation_seed','idempotency_key','failure_class')"
            ))
        }
    assert {
        "uq_investigations_one_running_per_incident",
        "uq_investigations_incident_idempotency_key",
        "ix_evidence_investigation_id",
        "ix_hypotheses_investigation_rank",
        "ix_remediations_hypothesis_id",
        "ix_investigations_incident_started",
    } <= indexes
    assert columns >= {
        ("incidents", "simulation_seed"),
        ("investigations", "idempotency_key"),
        ("runbooks", "failure_class"),
        ("historical_incidents", "failure_class"),
    }
