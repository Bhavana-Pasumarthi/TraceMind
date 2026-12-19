from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import (
    Evidence,
    Incident,
    Investigation,
    Log,
    Metric,
    Trace,
    ValidationRun,
)
from app.models.enums import ValidationStatus

router = APIRouter(tags=["evaluation"])


@router.get("/evaluations/summary")
def evaluation_summary(db: Session = Depends(get_db)) -> dict:
    counts = {}
    for name, model in (
        ("incidents", Incident),
        ("investigations", Investigation),
        ("evidence", Evidence),
        ("logs", Log),
        ("metrics", Metric),
        ("traces", Trace),
        ("validations", ValidationRun),
    ):
        counts[name] = db.scalar(select(func.count()).select_from(model)) or 0
    passed = db.scalar(
        select(func.count()).select_from(ValidationRun).where(
            ValidationRun.status == ValidationStatus.PASSED
        )
    ) or 0
    total_validations = counts["validations"]
    return {
        "counts": counts,
        "validation_pass_rate": passed / total_validations if total_validations else None,
        "root_cause_benchmark": "Run the evaluation script to compare diagnoses against held-out simulator labels.",
    }
