"""Offline LangGraph orchestration for bounded incident investigation."""

import time
from datetime import datetime, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.errors import InvestigationTimeout
from app.models import Deployment, Incident, Log, Metric, Service, Trace
from app.services.knowledge import retrieve_documents


class InvestigationState(TypedDict, total=False):
    db: Session
    incident: Incident
    service_name: str
    window_start: datetime
    window_end: datetime
    collected: dict[str, list[Any]]
    chain_logs: list[Log]
    chain_metrics: list[Metric]
    chain_traces: list[Trace]
    retrieved: list[dict]
    candidates: list[dict]
    deadline: float


def check_deadline(deadline: float | None) -> None:
    """Abort cooperatively once the overall investigation budget is spent."""
    if deadline is not None and time.monotonic() >= deadline:
        raise InvestigationTimeout("The investigation exceeded its time budget")


def _scope_window(state: InvestigationState) -> dict:
    check_deadline(state.get("deadline"))
    incident = state["incident"]
    return {
        "window_start": incident.started_at - timedelta(minutes=5),
        "window_end": (incident.ended_at or incident.started_at) + timedelta(minutes=15),
        "service_name": state["db"].scalar(
            select(Service.name).where(Service.id == incident.service_id)
        ),
    }


def _collect_operational_facts(state: InvestigationState) -> dict:
    check_deadline(state.get("deadline"))
    db, incident = state["db"], state["incident"]
    start, end = state["window_start"], state["window_end"]
    filters = (
        (Log, Log.timestamp),
        (Metric, Metric.timestamp),
        (Trace, Trace.start_time),
        (Deployment, Deployment.timestamp),
    )
    collected = {}
    for model, time_column in filters:
        collected[model.__tablename__] = list(db.scalars(
            select(model)
            .where(
                model.service_id == incident.service_id,
                time_column >= start,
                time_column <= end,
            )
            .order_by(time_column, model.id)
            .limit(500)
        ).all())
    # Correlation follows the distributed request chain across services, while
    # the persisted evidence above remains scoped to the incident's service.
    chain_logs = list(db.scalars(
        select(Log).options(joinedload(Log.service)).where(
            Log.timestamp >= start,
            Log.timestamp <= end,
            Log.environment == incident.environment,
        ).order_by(Log.timestamp, Log.id).limit(500)
    ).all())
    chain_metrics = list(db.scalars(
        select(Metric).options(joinedload(Metric.service)).where(Metric.timestamp >= start, Metric.timestamp <= end).order_by(Metric.timestamp, Metric.id).limit(500)
    ).all())
    chain_traces = list(db.scalars(
        select(Trace).options(joinedload(Trace.service)).where(Trace.start_time >= start, Trace.start_time <= end).order_by(Trace.start_time, Trace.id).limit(500)
    ).all())
    return {
        "collected": collected,
        "chain_logs": chain_logs,
        "chain_metrics": chain_metrics,
        "chain_traces": chain_traces,
    }


def _retrieve_context(state: InvestigationState) -> dict:
    check_deadline(state.get("deadline"))
    incident = state["incident"]
    query_text = " ".join([
        incident.title,
        incident.description or "",
        state.get("service_name") or "",
        *[
            row.error_type or row.message
            for row in state["chain_logs"]
            if row.level.value == "ERROR" or row.error_type
        ],
    ])[:6000]
    return {"retrieved": retrieve_documents(state["db"], query_text, limit=4)}


def _rank_hypotheses(state: InvestigationState) -> dict:
    check_deadline(state.get("deadline"))
    # Deferred import keeps diagnosis rules alongside the evidence persistence
    # service without making the graph module import that service at startup.
    from app.services.investigation import _diagnoses

    return {"candidates": _diagnoses(
        state["chain_logs"], state["chain_metrics"], state["chain_traces"]
    )}


def build_investigation_graph():
    """Create a fresh, uncheckpointed workflow; DB writes stay in the service."""
    graph = StateGraph(InvestigationState)
    graph.add_node("scope_window", _scope_window)
    graph.add_node("collect_operational_facts", _collect_operational_facts)
    graph.add_node("retrieve_runbook_context", _retrieve_context)
    graph.add_node("rank_root_cause_hypotheses", _rank_hypotheses)
    graph.add_edge(START, "scope_window")
    graph.add_edge("scope_window", "collect_operational_facts")
    graph.add_edge("collect_operational_facts", "retrieve_runbook_context")
    graph.add_edge("retrieve_runbook_context", "rank_root_cause_hypotheses")
    graph.add_edge("rank_root_cause_hypotheses", END)
    return graph.compile()


def run_investigation_graph(
    db: Session, incident: Incident, deadline: float | None = None
) -> InvestigationState:
    initial: InvestigationState = {"db": db, "incident": incident}
    if deadline is not None:
        initial["deadline"] = deadline
    return build_investigation_graph().invoke(initial)
