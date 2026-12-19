"""Persist structured simulator output as TraceMind operational data."""

from collections import defaultdict
from datetime import UTC, datetime

from simulator.failure_scenarios.definitions import SCENARIOS
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models import Incident, Log, Metric, Service, Trace
from app.models.enums import IncidentStatus, LogLevel, Severity, TraceStatus

SERVICE_NAMES = (
    "user-service",
    "order-service",
    "inventory-service",
    "payment-service",
)
SEVERITY_BY_SCENARIO = {
    "auth_config_failure": Severity.HIGH,
    "db_pool_exhaustion": Severity.CRITICAL,
    "payment_latency": Severity.MEDIUM,
}


def _utc(timestamp: float) -> datetime:
    return datetime.fromtimestamp(timestamp, tz=UTC)


def _metric_rows(
    events: list[dict], scenario, service_ids: dict[str, int], sample_time: datetime
) -> list[Metric]:
    spans_by_service: dict[str, list[dict]] = defaultdict(list)
    request_ids_by_service: dict[str, set[str]] = defaultdict(set)
    failed_requests_by_service: dict[str, set[str]] = defaultdict(set)

    for event in events:
        service = event["service"]
        request_id = event.get("request_id")
        if event["kind"] == "span":
            spans_by_service[service].append(event)
            if request_id:
                request_ids_by_service[service].add(request_id)
        elif event["kind"] == "log" and request_id and (
            event.get("level") == "ERROR" or event.get("error_type")
        ):
            failed_requests_by_service[service].add(request_id)

    rows = []
    for service in SERVICE_NAMES:
        request_count = len(request_ids_by_service[service])
        failed_count = len(failed_requests_by_service[service])
        error_rate = 100.0 * failed_count / request_count if request_count else 0.0
        spans = spans_by_service[service]
        latency_ms = (
            sum(float(span["duration_ms"]) for span in spans) / len(spans)
            if spans
            else 0.0
        )
        db_connections = scenario.db_pool_size if service == "payment-service" else 0
        queue_length = (
            max(scenario.concurrency - scenario.db_pool_size, 0)
            if service == "payment-service"
            else 0
        )

        # Synthetic gauges derived from simulated workload and scenario knobs;
        # these are not measurements from the host running the simulator.
        cpu_usage = min(99.0, 8.0 + request_count * 1.5 + error_rate * 0.25)
        memory_usage = min(95.0, 25.0 + request_count * 0.5 + queue_length * 0.25)
        rows.append(
            Metric(
                timestamp=sample_time,
                service_id=service_ids[service],
                cpu_usage=cpu_usage,
                memory_usage=memory_usage,
                request_count=request_count,
                error_rate=error_rate,
                latency_ms=latency_ms,
                db_connections=db_connections,
                queue_length=queue_length,
            )
        )
    return rows


def persist_run(
    result: dict,
    seed: int,
    create_incident: bool = True,
    session_factory=SessionLocal,
) -> dict:
    """Persist one complete simulator result in a single transaction."""
    scenario_id = result["scenario_id"]
    scenario = SCENARIOS[scenario_id]
    events = result["events"]
    started_at = _utc(result["window_start"])
    sample_time = _utc((result["window_start"] + result["window_end"]) / 2)

    with session_factory() as db:
        services = {
            service.name: service
            for service in db.query(Service).filter(Service.name.in_(SERVICE_NAMES)).all()
        }
        for service_name in SERVICE_NAMES:
            if service_name not in services:
                services[service_name] = Service(
                    name=service_name,
                    description=f"TraceMind simulated {service_name}",
                )
                db.add(services[service_name])
        db.flush()
        service_ids = {name: service.id for name, service in services.items()}

        incident = None
        reused_incident = False
        affected_service = scenario.affected_service
        if create_incident and affected_service:
            title = f"Simulated incident: {scenario_id} (seed={seed})"
            incident = db.scalar(
                select(Incident).where(Incident.title == title).order_by(Incident.id).limit(1)
            )
            reused_incident = incident is not None
            if incident is None:
                incident = Incident(
                    title=title,
                    severity=SEVERITY_BY_SCENARIO[scenario_id],
                    service_id=service_ids[affected_service],
                    environment="simulated",
                    status=IncidentStatus.OPEN,
                    started_at=started_at,
                    scenario_id=scenario_id,
                    simulation_seed=seed,
                    description=(
                        "Generated by the deterministic TraceMind simulator. "
                        "The scenario label is ground truth for evaluation only."
                    ),
                )
                db.add(incident)
                db.flush()

        # Re-running a seed must not duplicate telemetry: duplicated rows would
        # inflate counts and blur the evidence for every investigation that
        # overlaps this run's time window.
        # Trace ids are counters that repeat from run to run, so a run is
        # identified by its first span's trace id *and* its simulated start time.
        first_span = next((e for e in events if e["kind"] == "span"), None)
        telemetry_exists = first_span is not None and db.scalar(
            select(Trace.id).where(
                Trace.trace_id == first_span["trace_id"],
                Trace.start_time == _utc(first_span["start_time"]),
            ).limit(1)
        ) is not None
        if telemetry_exists:
            db.commit()
            return {
                "scenario_id": scenario_id,
                "seed": seed,
                "incident_id": incident.id if incident else None,
                "logs_written": 0,
                "traces_written": 0,
                "metrics_written": 0,
                "http_statuses": result["http_statuses"],
                "reused_existing_telemetry": True,
                "reused_incident": reused_incident,
            }

        logs = []
        traces = []
        for event in events:
            service_id = service_ids[event["service"]]
            if event["kind"] == "log":
                logs.append(
                    Log(
                        timestamp=_utc(event["timestamp"]),
                        service_id=service_id,
                        environment="simulated",
                        level=LogLevel(event["level"]),
                        endpoint=event.get("endpoint"),
                        error_type=event.get("error_type"),
                        message=event["message"],
                        request_id=event.get("request_id"),
                        trace_id=event.get("trace_id"),
                    )
                )
            elif event["kind"] == "span":
                traces.append(
                    Trace(
                        trace_id=event["trace_id"],
                        request_id=event["request_id"],
                        service_id=service_id,
                        operation=event["operation"],
                        start_time=_utc(event["start_time"]),
                        duration_ms=float(event["duration_ms"]),
                        status=TraceStatus(event["status"]),
                    )
                )

        metrics = _metric_rows(events, scenario, service_ids, sample_time)
        db.add_all([*logs, *traces, *metrics])
        db.commit()
        return {
            "scenario_id": scenario_id,
            "seed": seed,
            "incident_id": incident.id if incident else None,
            "logs_written": len(logs),
            "traces_written": len(traces),
            "metrics_written": len(metrics),
            "http_statuses": result["http_statuses"],
            "reused_existing_telemetry": False,
            "reused_incident": reused_incident,
        }
