from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Hypothesis, Incident, Investigation, Remediation, Service
from app.models.enums import IncidentStatus, InvestigationStatus, Severity
from app.schemas.api import IncidentStatusRequest
from app.services.investigation import investigate, serialize_investigation

router = APIRouter(tags=["incidents"])


def _timestamp(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@router.get("/incidents")
def list_incidents(
    limit: int = Query(default=100, ge=1, le=250),
    status: IncidentStatus | None = None,
    severity: Severity | None = None,
    service: str | None = Query(default=None, max_length=100),
    q: str | None = Query(default=None, max_length=100, description="Title contains"),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(Incident, Service.name).join(Service, Service.id == Incident.service_id)
    if status is not None:
        query = query.where(Incident.status == status)
    if severity is not None:
        query = query.where(Incident.severity == severity)
    if service:
        query = query.where(Service.name == service)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(Incident.title.ilike(f"%{escaped}%", escape="\\"))
    rows = db.execute(
        query.order_by(Incident.started_at.desc(), Incident.id.desc()).limit(limit)
    ).all()
    return [{
        "id": incident.id,
        "title": incident.title,
        "severity": incident.severity.value,
        "service": service_name,
        "environment": incident.environment,
        "status": incident.status.value,
        "started_at": _timestamp(incident.started_at),
        "description": incident.description,
    } for incident, service_name in rows]


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db)) -> dict:
    row = db.execute(
        select(Incident, Service.name)
        .join(Service, Service.id == Incident.service_id)
        .where(Incident.id == incident_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident, service_name = row
    investigations = db.scalars(
        select(Investigation)
        .where(Investigation.incident_id == incident.id)
        .order_by(Investigation.started_at.desc(), Investigation.id.desc())
    ).all()
    return {
        "id": incident.id,
        "title": incident.title,
        "severity": incident.severity.value,
        "service": service_name,
        "environment": incident.environment,
        "status": incident.status.value,
        "started_at": _timestamp(incident.started_at),
        "ended_at": _timestamp(incident.ended_at),
        "description": incident.description,
        "investigations": [{
            "id": item.id,
            "status": item.status.value,
            "started_at": _timestamp(item.started_at),
        } for item in investigations],
    }


@router.post("/incidents/{incident_id}/investigations", status_code=201)
def start_investigation(
    incident_id: int,
    response: Response,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description="Retries with the same key return the original investigation.",
    ),
    db: Session = Depends(get_db),
) -> dict:
    try:
        result = investigate(db, incident_id, idempotency_key=idempotency_key)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if result.get("idempotent_replay"):
        response.status_code = 200
    return result


@router.get("/incidents/{incident_id}/similar")
def similar_incidents(
    incident_id: int,
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Other incidents whose latest completed investigation ranked the same fix first.

    Similarity here is the diagnosed remediation action, which is explainable and
    deterministic; it is not an embedding distance.
    """

    def _top_action(target_id: int) -> tuple[str | None, float | None]:
        row = db.execute(
            select(Remediation.action_type, Hypothesis.confidence)
            .join(Hypothesis, Hypothesis.id == Remediation.hypothesis_id)
            .join(Investigation, Investigation.id == Hypothesis.investigation_id)
            .where(
                Investigation.incident_id == target_id,
                Investigation.status == InvestigationStatus.COMPLETED,
            )
            .order_by(Investigation.started_at.desc(), Investigation.id.desc(), Hypothesis.rank)
            .limit(1)
        ).first()
        return (row[0], row[1]) if row else (None, None)

    if db.get(Incident, incident_id) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    action, _ = _top_action(incident_id)
    if action is None:
        return []
    rows = db.execute(
        select(Incident, Service.name, Hypothesis.confidence)
        .join(Service, Service.id == Incident.service_id)
        .join(Investigation, Investigation.incident_id == Incident.id)
        .join(Hypothesis, Hypothesis.investigation_id == Investigation.id)
        .join(Remediation, Remediation.hypothesis_id == Hypothesis.id)
        .where(
            Incident.id != incident_id,
            Remediation.action_type == action,
            Hypothesis.rank == 1,
            Investigation.status == InvestigationStatus.COMPLETED,
        )
        .order_by(Incident.started_at.desc(), Incident.id.desc())
        .limit(limit * 3)
    ).all()
    seen: dict[int, dict] = {}
    for incident, service_name, confidence in rows:
        seen.setdefault(incident.id, {
            "id": incident.id,
            "title": incident.title,
            "severity": incident.severity.value,
            "service": service_name,
            "status": incident.status.value,
            "started_at": _timestamp(incident.started_at),
            "shared_action": action,
            "confidence": confidence,
        })
    return list(seen.values())[:limit]


@router.get("/investigations/{investigation_id}")
def get_investigation(investigation_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        return serialize_investigation(db, investigation_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/incidents/{incident_id}/status")
def update_incident_status(
    incident_id: int,
    request: IncidentStatusRequest,
    db: Session = Depends(get_db),
) -> dict:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident.status = IncidentStatus(request.status)
    db.commit()
    return {"id": incident.id, "status": incident.status.value}
