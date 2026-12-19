"""
Health check endpoint.

Deliberately checks a real DB round-trip (not just "is the process up")
so the endpoint proves that the backend can talk to Postgres.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "connected",
        "auth_required": bool(get_settings().api_access_token),
    }
