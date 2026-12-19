from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import HistoricalIncident, Runbook, Service
from app.models.enums import Severity
from app.services.knowledge import (
    FAILURE_CLASSES,
    embed_text,
    retrieve_documents,
    seed_runbooks,
)

router = APIRouter(tags=["knowledge"])


class RunbookInput(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    content_md: str = Field(min_length=20, max_length=20000)
    service_id: int | None = None
    failure_class: str | None = Field(default=None, pattern="^[a-z_]+$")


class HistoricalIncidentInput(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    severity: Severity
    service_id: int
    symptoms: str = Field(min_length=10, max_length=10000)
    root_cause: str = Field(min_length=5, max_length=10000)
    resolution: str = Field(min_length=5, max_length=10000)
    timestamp: str
    failure_class: str | None = Field(default=None, pattern="^[a-z_]+$")


def _check_failure_class(value: str | None) -> None:
    if value is not None and value not in FAILURE_CLASSES:
        raise HTTPException(
            status_code=422,
            detail=f"failure_class must be one of {sorted(FAILURE_CLASSES)}",
        )


@router.get("/knowledge/runbooks")
def list_runbooks(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Runbook).order_by(Runbook.title)).all()
    return [{"id": row.id, "title": row.title, "service_id": row.service_id} for row in rows]


@router.post("/knowledge/seed")
def seed_knowledge(db: Session = Depends(get_db)) -> dict:
    return {"runbooks_indexed": seed_runbooks(db)}


@router.post("/knowledge/runbooks", status_code=201)
def create_runbook(request: RunbookInput, db: Session = Depends(get_db)) -> dict:
    if request.service_id is not None and db.get(Service, request.service_id) is None:
        raise HTTPException(status_code=404, detail="Service not found")
    _check_failure_class(request.failure_class)
    row = Runbook(
        failure_class=request.failure_class,
        title=request.title.strip(),
        content_md=request.content_md,
        service_id=request.service_id,
        embedding=embed_text(f"{request.title}\n{request.content_md}"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "title": row.title, "service_id": row.service_id}


@router.post("/knowledge/historical-incidents", status_code=201)
def create_historical_incident(
    request: HistoricalIncidentInput,
    db: Session = Depends(get_db),
) -> dict:
    if db.get(Service, request.service_id) is None:
        raise HTTPException(status_code=404, detail="Service not found")
    try:
        timestamp = datetime.fromisoformat(request.timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="timestamp must be ISO 8601") from exc
    _check_failure_class(request.failure_class)
    row = HistoricalIncident(
        failure_class=request.failure_class,
        title=request.title.strip(),
        severity=request.severity,
        service_id=request.service_id,
        symptoms=request.symptoms,
        root_cause=request.root_cause,
        resolution=request.resolution,
        timestamp=timestamp,
        embedding=embed_text(
            f"{request.title}\n{request.symptoms}\n{request.root_cause}\n{request.resolution}"
        ),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "title": row.title}


@router.get("/knowledge/search")
def search_knowledge(
    q: str = Query(min_length=2, max_length=1000),
    limit: int = Query(default=4, ge=1, le=10),
    db: Session = Depends(get_db),
) -> list[dict]:
    return retrieve_documents(db, q, limit=limit)
