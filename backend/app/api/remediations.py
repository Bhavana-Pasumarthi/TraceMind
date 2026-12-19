import re
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db
from app.models import Incident, Remediation, User, ValidationRun
from app.models.enums import ValidationStatus
from app.schemas.api import RemediationApprovalRequest
from app.services.investigation import REMEDIATION_CATALOG

router = APIRouter(tags=["remediation"])


def _validation_seed_for_incident(incident: Incident) -> int:
    """Stored seed first; the title is parsed only for rows created before it existed."""
    if incident.simulation_seed is not None:
        return int(incident.simulation_seed)
    match = re.search(r"\bseed=(\d+)\b", incident.title or "")
    return int(match.group(1)) if match else incident.id


def _validation_payload(row: ValidationRun) -> dict:
    return {
        "id": row.id,
        "remediation_id": row.remediation_id,
        "status": row.status.value,
        "tests_run": row.tests_run_json,
        "results": row.results_json,
        "summary": row.summary,
        "started_at": row.started_at.isoformat(),
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


@router.post("/remediations/{remediation_id}/approve")
def approve_remediation(
    remediation_id: int,
    request: RemediationApprovalRequest,
    db: Session = Depends(get_db),
) -> dict:
    if request.confirm is not True:
        raise HTTPException(status_code=422, detail="Explicit approval is required")
    # Lock the row: two simultaneous approvals must not both pass the check below.
    remediation = db.get(Remediation, remediation_id, with_for_update=True)
    if remediation is None:
        raise HTTPException(status_code=404, detail="Remediation not found")
    if remediation.action_type not in REMEDIATION_CATALOG:
        raise HTTPException(status_code=409, detail="Action is outside the fixed remediation catalog")
    if remediation.approved_by is not None:
        raise HTTPException(status_code=409, detail="This remediation has already been approved")

    name = request.approver_name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Approver name must contain at least two characters")
    approver = db.scalar(select(User).where(User.name == name))
    if approver is None:
        approver = User(name=name, role="engineer")
        db.add(approver)
        db.flush()
    remediation.approved_by = approver.id
    remediation.approved_at = datetime.now(UTC)
    db.commit()
    return {
        "id": remediation.id,
        "action_type": remediation.action_type,
        "approved": True,
        "approved_by": approver.name,
        "approved_at": remediation.approved_at.isoformat(),
    }


@router.post("/remediations/{remediation_id}/validate", status_code=201)
async def validate_remediation(
    remediation_id: int,
    db: Session = Depends(get_db),
) -> dict:
    remediation = db.get(Remediation, remediation_id)
    if remediation is None:
        raise HTTPException(status_code=404, detail="Remediation not found")
    if remediation.approved_by is None or remediation.approved_at is None:
        raise HTTPException(status_code=409, detail="Human approval is required before validation")
    option = REMEDIATION_CATALOG.get(remediation.action_type)
    if option is None:
        raise HTTPException(status_code=409, detail="Action is outside the fixed remediation catalog")

    started = datetime.now(UTC)
    incident = remediation.hypothesis.investigation.incident
    validation_seed = _validation_seed_for_incident(incident)
    validation = ValidationRun(
        remediation_id=remediation.id,
        status=ValidationStatus.NOT_VALIDATED,
        started_at=started,
        tests_run_json={"scenario": option["scenario"], "seed": validation_seed, "mode": "isolated_validation_container"},
    )
    db.add(validation)
    db.commit()
    db.refresh(validation)

    try:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.validation_service_url.rstrip('/')}/validate",
                json={"action_type": remediation.action_type, "seed": validation_seed},
            )
            response.raise_for_status()
            outcome = response.json()
        validation.tests_run_json = {
            "scenario": option["scenario"],
            "seed": validation_seed,
            "mode": "isolated_validation_container",
            "requests": outcome["requests"],
            "checks": outcome["checks"],
        }
        validation.results_json = {
            "baseline_failures": outcome["baseline_failures"],
            "fixed_failures": outcome["fixed_failures"],
            "payment_latency_before_ms": outcome["payment_latency_before_ms"],
            "payment_latency_after_ms": outcome["payment_latency_after_ms"],
            "change_under_test": remediation.action_type,
            "passed": outcome["passed"],
        }
        validation.status = ValidationStatus.PASSED if outcome["passed"] else ValidationStatus.FAILED
        validation.summary = (
            "The known failure was reproduced and the approved configuration removed it."
            if outcome["passed"]
            else "The scenario did not meet both reproduction and recovery checks."
        )
    except Exception as exc:
        validation.status = ValidationStatus.FAILED
        validation.summary = f"Validation could not complete: {type(exc).__name__}."
        validation.results_json = {"passed": False, "error_type": type(exc).__name__}
    validation.finished_at = datetime.now(UTC)
    db.commit()
    db.refresh(validation)
    return _validation_payload(validation)


@router.get("/remediations/{remediation_id}/validations")
def list_validations(remediation_id: int, db: Session = Depends(get_db)) -> list[dict]:
    if db.get(Remediation, remediation_id) is None:
        raise HTTPException(status_code=404, detail="Remediation not found")
    rows = db.scalars(
        select(ValidationRun)
        .where(ValidationRun.remediation_id == remediation_id)
        .order_by(ValidationRun.started_at.desc())
    ).all()
    return [_validation_payload(row) for row in rows]
