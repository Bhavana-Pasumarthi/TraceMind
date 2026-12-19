"""Deterministic evidence collection, retrieval, and root-cause analysis."""

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.workflow import check_deadline, run_investigation_graph
from app.config import get_settings
from app.errors import InvestigationConflict
from app.models import (
    Evidence,
    HistoricalIncident,
    Hypothesis,
    Incident,
    Investigation,
    Log,
    Metric,
    Remediation,
    Runbook,
    Trace,
)
from app.models.enums import (
    EvidenceCategory,
    IncidentStatus,
    InvestigationStatus,
    RiskLevel,
)

REMEDIATION_CATALOG = {
    "restore_auth_config": {
        "scenario": "auth_config_failure",
        "label": "Restore the last known good authentication configuration",
        "risk": RiskLevel.HIGH,
        "rollback": "Reapply the previous reviewed configuration and verify both valid and invalid login paths.",
        "knobs": {"auth_enabled": True},
    },
    "increase_db_pool_size": {
        "scenario": "db_pool_exhaustion",
        "label": "Increase the database pool within database capacity",
        "risk": RiskLevel.MEDIUM,
        "rollback": "Restore the previous pool size and verify connection saturation has cleared.",
        "knobs": {},
    },
    "clear_payment_latency": {
        "scenario": "payment_latency",
        "label": "Remove the confirmed payment latency setting",
        "risk": RiskLevel.MEDIUM,
        "rollback": "Restore the previous reviewed latency setting if the change causes a regression.",
        "knobs": {"payment_extra_latency_ms": 0},
    },
}


def _mark_failed(db: Session, incident_id: int, investigation_id: int, exc: Exception) -> None:
    """Record a failed run on its own investigation row and reopen the incident."""
    db.rollback()
    failed = db.get(Investigation, investigation_id)
    if failed is not None and failed.status == InvestigationStatus.RUNNING:
        failed.status = InvestigationStatus.FAILED
        failed.finished_at = datetime.now(UTC)
        failed.plan_json = {**(failed.plan_json or {}), "error": type(exc).__name__}
    incident = db.get(Incident, incident_id)
    if incident is not None and incident.status == IncidentStatus.INVESTIGATING:
        incident.status = IncidentStatus.OPEN
    db.commit()


def _expire_abandoned_runs(db: Session, incident_id: int, max_age_seconds: int) -> None:
    """Fail RUNNING rows left by a crashed process so they cannot block retries."""
    cutoff = datetime.now(UTC) - timedelta(seconds=max_age_seconds)
    stale = db.scalars(
        select(Investigation).where(
            Investigation.incident_id == incident_id,
            Investigation.status == InvestigationStatus.RUNNING,
            Investigation.started_at < cutoff,
        )
    ).all()
    for row in stale:
        row.status = InvestigationStatus.FAILED
        row.finished_at = datetime.now(UTC)
        row.plan_json = {**(row.plan_json or {}), "error": "AbandonedRun"}
    if stale:
        db.commit()


def _plain(row) -> dict:
    payload = {}
    for column in row.__table__.columns:
        value = getattr(row, column.key)
        if hasattr(value, "value"):
            value = value.value
        elif isinstance(value, datetime):
            value = value.isoformat()
        payload[column.key] = value
    return payload


def _evidence(
    db: Session,
    incident_id: int,
    investigation_id: int,
    source_type: str,
    row,
    label: str,
    category: EvidenceCategory = EvidenceCategory.FACT,
    payload: dict | None = None,
) -> Evidence:
    evidence = Evidence(
        incident_id=incident_id,
        investigation_id=investigation_id,
        source_type=source_type,
        source_ref_id=row.id,
        label=label[:300],
        category=category,
        payload_json=payload if payload is not None else _plain(row),
    )
    db.add(evidence)
    db.flush()
    return evidence


def _unique(items: list[Evidence]) -> list[Evidence]:
    return list({item.id: item for item in items}.values())


def _context_rank(source_name: str, row) -> tuple:
    """Higher-impact source rows sort first; timestamp and id keep ties stable."""
    if source_name == "logs":
        impact = {"ERROR": 3, "WARNING": 2}.get(row.level.value, 0)
        impact += 1 if row.error_type else 0
        timestamp = row.timestamp
    elif source_name == "metrics":
        impact = int(row.error_rate > 0) + int(row.queue_length > 0) + int(row.latency_ms > 1000)
        timestamp = row.timestamp
    elif source_name == "traces":
        impact = int(row.status.value == "error") * 2 + int(row.duration_ms >= 1000)
        timestamp = row.start_time
    else:
        impact = 1
        timestamp = row.timestamp
    return (-impact, timestamp, row.id)


def _select_context_rows(source_name: str, rows: list, cited_sources: set[tuple[str, int]]) -> list:
    cited = [row for row in rows if (source_name, row.id) in cited_sources]
    if source_name == "logs":
        context = [row for row in rows if row.level.value in {"ERROR", "WARNING"}]
    elif source_name == "metrics":
        context = [row for row in rows if row.error_rate > 0 or row.queue_length > 0 or row.latency_ms > 1000]
    elif source_name == "traces":
        context = [row for row in rows if row.duration_ms >= 1000 or row.status.value != "ok"]
    else:
        context = []
    ordered = sorted(context, key=lambda row: _context_rank(source_name, row))[:3]
    return list({row.id: row for row in [*ordered, *cited]}.values())


def select_relevant_retrievals(documents: list[dict], failure_class: str | None, threshold: float = 0.45) -> list[dict]:
    """Only cite sufficiently similar references explicitly tagged for the finding."""
    return [
        doc for doc in documents
        if failure_class
        and doc["score"] >= threshold
        and failure_class in doc.get("failure_classes", [])
    ][:2]


def _diagnoses(logs: list[Log], metrics: list[Metric], traces: list[Trace]) -> list[dict]:
    """Use observable failure signatures only; never read incidents.scenario_id."""
    candidates = []
    error_logs = [row for row in logs if row.level.value == "ERROR" or row.error_type]
    auth = [row for row in error_logs if row.error_type == "AuthConfigurationError"]
    pool = [row for row in error_logs if row.error_type == "DatabaseConnectionTimeout"]
    payment_metrics = [row for row in metrics if row.service.name == "payment-service"]
    queued = [row for row in payment_metrics if row.queue_length > 0]
    payment_spans = [row for row in traces if row.service.name == "payment-service"]
    slow_spans = [row for row in payment_spans if row.duration_ms >= 1000.0]

    def score(support: list, contradictions: list) -> float:
        """Uncalibrated score = satisfied share - 0.30 per contradiction (not probability)."""
        total = max(1, len(support) + len(contradictions))
        return round(max(0.0, min(1.0, len(support) / total - 0.30 * bool(contradictions))), 3)

    auth_contradictions = [row for row in logs if row.error_type != "AuthConfigurationError" and row.level.value == "ERROR"]
    pool_contradictions = [
        row for row in metrics
        if row.service.name == "payment-service"
        and row.db_connections is not None
        and row.db_connections < 1
        and row.queue_length == 0
    ]
    latency_contradictions = [row for row in traces if row.service.name == "payment-service" and row.duration_ms < 1000.0]
    if auth:
        candidates.append({
            "action": "restore_auth_config",
            "text": "Authentication configuration is rejecting requests at the user-service boundary.",
            "confidence": score(auth, auth_contradictions),
            "support": auth,
            "contradictions": auth_contradictions[:3],
        })
    if pool or queued:
        candidates.append({
            "action": "increase_db_pool_size",
            "text": "Payment requests are timing out while waiting for a database connection.",
            "confidence": score(pool + queued, pool_contradictions[:3]),
            "support": pool + queued,
            "contradictions": pool_contradictions[:3],
        })
    if slow_spans:
        candidates.append({
            "action": "clear_payment_latency",
            "text": "Payment spans show sustained latency above one second.",
            "confidence": score(slow_spans, latency_contradictions[:3]),
            "support": slow_spans,
            "contradictions": latency_contradictions[:3],
        })

    if not candidates and error_logs:
        candidates.append({
            "action": None,
            "text": "The captured request path contains service errors; the available evidence does not match a safe remediation rule.",
            "confidence": score(error_logs[:5], []),
            "support": error_logs[:5],
            "contradictions": [],
        })
    if not candidates and not error_logs:
        candidates.append({
            "action": None,
            "text": "No supported failure signature was found in the collected window. The incident needs more telemetry before a cause can be proposed.",
            "confidence": 0.0,
            "support": metrics[:3] or traces[:3],
            "contradictions": [],
        })
    return sorted(candidates, key=lambda candidate: candidate["confidence"], reverse=True)


def investigate(
    db: Session,
    incident_id: int,
    idempotency_key: str | None = None,
    timeout_seconds: int | None = None,
) -> dict:
    """Run one bounded investigation.

    * ``idempotency_key``: a retry with the same key returns the original result
      (``idempotent_replay`` is true) instead of starting a second run.
    * At most one RUNNING investigation per incident, enforced by a partial unique
      index; a concurrent start raises ``InvestigationConflict``.
    * ``timeout_seconds`` (default from settings) bounds the whole run; exceeding it
      raises ``InvestigationTimeout`` and marks the investigation failed.
    """
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise LookupError("Incident not found")
    budget = timeout_seconds if timeout_seconds is not None else (
        get_settings().investigation_timeout_seconds
    )

    def _replay() -> dict | None:
        if not idempotency_key:
            return None
        existing = db.scalar(
            select(Investigation).where(
                Investigation.incident_id == incident_id,
                Investigation.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            return None
        return {**serialize_investigation(db, existing.id), "idempotent_replay": True}

    if (replayed := _replay()) is not None:
        return replayed
    _expire_abandoned_runs(db, incident_id, max(budget * 2, 120))

    investigation = Investigation(
        incident_id=incident.id,
        started_at=datetime.now(UTC),
        status=InvestigationStatus.RUNNING,
        idempotency_key=idempotency_key,
        plan_json={"workflow": "langgraph-deterministic-investigation", "version": 1},
    )
    db.add(investigation)
    incident.status = IncidentStatus.INVESTIGATING
    try:
        db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        if (replayed := _replay()) is not None:
            return replayed
        raise InvestigationConflict(
            "An investigation for this incident is already running"
        ) from None
    investigation_id = investigation.id

    deadline = time.monotonic() + budget
    try:
        return _run_investigation(db, incident_id, investigation_id, deadline, budget)
    except Exception as exc:
        _mark_failed(db, incident_id, investigation_id, exc)
        raise


def _run_investigation(
    db: Session, incident_id: int, investigation_id: int, deadline: float, budget: int
) -> dict:
    incident = db.get(Incident, incident_id)
    investigation = db.get(Investigation, investigation_id)

    # Cap every statement by what is left of the overall budget (floor 1 s).
    remaining_ms = max(1000, min(30_000, int((deadline - time.monotonic()) * 1000)))
    db.execute(text(f"SET LOCAL statement_timeout = {remaining_ms}"))
    state = run_investigation_graph(db, incident, deadline)
    check_deadline(deadline)
    window_start = state["window_start"]
    window_end = state["window_end"]
    collected = state["collected"]
    candidates = state["candidates"]
    cited_sources = {
        (row.__tablename__, row.id)
        for candidate in candidates
        for row in [*candidate["support"][:5], *candidate.get("contradictions", [])[:3]]
    }
    evidence_counts = {}
    for source_name, rows in collected.items():
        relevant = _select_context_rows(source_name, rows, cited_sources)
        evidence_counts[source_name] = {"observed": len(rows), "persisted": len(relevant), "omitted": max(0, len(rows) - len(relevant))}
        for row in relevant:
            if source_name == "logs":
                label = f"{row.level.value} log: {row.error_type or row.message[:100]}"
            elif source_name == "metrics":
                label = (
                    f"Metric sample: errors {row.error_rate:.1f}%, "
                    f"latency {row.latency_ms:.1f} ms, queue {row.queue_length}"
                )
            elif source_name == "traces":
                label = f"Trace span {row.operation}: {row.duration_ms:.1f} ms ({row.status.value})"
            else:
                label = f"Deployment {row.version}: {row.change_summary}"
            _evidence(db, incident.id, investigation.id, source_name, row, label)

    persisted_source_keys = {
        (item.source_type, item.source_ref_id)
        for item in db.scalars(select(Evidence).where(Evidence.investigation_id == investigation.id)).all()
    }
    # Cross-service request-chain signals can support a diagnosis even when
    # they are outside the incident service's own telemetry slice.
    for candidate in candidates:
        cited_rows = [*candidate["support"][:5], *candidate.get("contradictions", [])[:3]]
        for row in cited_rows:
            source_name = row.__tablename__
            if (source_name, row.id) in persisted_source_keys:
                continue
            if source_name == "logs":
                label = f"{row.level.value} correlated log: {row.error_type or row.message[:100]}"
            elif source_name == "metrics":
                label = f"Correlated metric: errors {row.error_rate:.1f}%, latency {row.latency_ms:.1f} ms, queue {row.queue_length}"
            else:
                label = f"Correlated trace {row.operation}: {row.duration_ms:.1f} ms ({row.status.value})"
            _evidence(db, incident.id, investigation.id, source_name, row, label)
            persisted_source_keys.add((source_name, row.id))

    retrieved = state["retrieved"]
    retrieved_evidence = []
    failure_class = next((c["action"] for c in candidates if c["action"]), None)
    relevant_retrievals = select_relevant_retrievals(
        retrieved, failure_class, get_settings().retrieval_min_score
    )
    for document in relevant_retrievals:
        model = Runbook if document["source_type"] == "runbook" else HistoricalIncident
        source = db.get(model, document["source_ref_id"])
        if source is not None:
            item = _evidence(
                db,
                incident.id,
                investigation.id,
                document["source_type"],
                source,
                f"Retrieved reference: {document['title']} (score {document['score']:.2f})",
                category=EvidenceCategory.EVIDENCE,
                payload={**document, "content": document["content"][:8000]},
            )
            retrieved_evidence.append(item)

    by_source_id = {
        (item.source_type, item.source_ref_id): item
        for item in db.scalars(
            select(Evidence).where(Evidence.investigation_id == investigation.id)
        ).all()
    }
    for rank, candidate in enumerate(candidates, start=1):
        source_items = []
        for row in candidate["support"]:
            source_type = row.__tablename__
            if (source_type, row.id) in by_source_id:
                source_items.append(by_source_id[(source_type, row.id)])
        support_ids = [item.id for item in _unique(source_items)]
        if candidate["action"] == failure_class:
            support_ids.extend(item.id for item in retrieved_evidence)
        hypothesis = Hypothesis(
            investigation_id=investigation.id,
            hypothesis_text=candidate["text"],
            confidence=candidate["confidence"],
            supporting_evidence_ids=list(dict.fromkeys(support_ids)),
            contradicting_evidence_ids=[
                by_source_id[(row.__tablename__, row.id)].id
                for row in candidate.get("contradictions", [])
                if (row.__tablename__, row.id) in by_source_id
            ],
            reasoning_summary=(
                f"Rule-based finding from {len(source_items)} operational facts. "
                "Retrieved runbooks are contextual evidence; they do not override observed telemetry."
            ),
            rank=rank,
        )
        db.add(hypothesis)
        db.flush()
        action = candidate["action"]
        if action in REMEDIATION_CATALOG:
            option = REMEDIATION_CATALOG[action]
            remediation = Remediation(
                investigation_id=investigation.id,
                hypothesis_id=hypothesis.id,
                action_type=action,
                rationale=f"{option['label']}. Suggested because the cited evidence supports: {candidate['text']}",
                risk_level=option["risk"],
                rollback_plan=option["rollback"],
                requires_approval=True,
            )
            db.add(remediation)

    investigation.plan_json = {
        "workflow": "langgraph-deterministic-investigation",
        "version": 2,
        "stages": [
            "scope_window",
            "collect_operational_facts",
            "retrieve_runbook_context",
            "rank_root_cause_hypotheses",
        ],
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "evidence_collected": evidence_counts,
        "retrieved_references": len(retrieved_evidence),
        "analysis": "observable-signature-rules; ground truth is not read",
        "timeout_seconds": budget,
    }
    investigation.status = InvestigationStatus.COMPLETED
    investigation.finished_at = datetime.now(UTC)
    db.commit()
    return serialize_investigation(db, investigation.id)


def serialize_investigation(db: Session, investigation_id: int) -> dict:
    investigation = db.get(Investigation, investigation_id)
    if investigation is None:
        raise LookupError("Investigation not found")
    evidence = db.scalars(
        select(Evidence)
        .where(Evidence.investigation_id == investigation.id)
        .order_by(Evidence.id)
    ).all()
    hypotheses = db.scalars(
        select(Hypothesis)
        .where(Hypothesis.investigation_id == investigation.id)
        .order_by(Hypothesis.rank)
    ).all()
    hypothesis_payload = []
    for hypothesis in hypotheses:
        remediations = db.scalars(
            select(Remediation).where(Remediation.hypothesis_id == hypothesis.id)
        ).all()
        hypothesis_payload.append({
            **_plain(hypothesis),
            "remediations": [{
                **_plain(remediation),
                "approved": remediation.approved_by is not None,
            } for remediation in remediations],
        })
    return {
        "id": investigation.id,
        "incident_id": investigation.incident_id,
        "status": investigation.status.value,
        "started_at": investigation.started_at.isoformat(),
        "finished_at": investigation.finished_at.isoformat() if investigation.finished_at else None,
        "plan": investigation.plan_json,
        "evidence": [{**_plain(item), "category": item.category.value} for item in evidence],
        "hypotheses": hypothesis_payload,
    }
