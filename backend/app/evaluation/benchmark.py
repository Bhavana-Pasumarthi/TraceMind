"""Evaluation-only benchmark; ground-truth labels never enter investigation.

Each labelled scenario is generated under several seeds, persisted, investigated
and scored against the held-out label. Two simple baselines are scored on the
same incidents so the rule-based investigator has something to beat, and healthy
traffic is investigated as a negative control.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import UTC, datetime, timedelta

from simulator.failure_scenarios.definitions import SCENARIO_ORDER, SCENARIOS
from simulator.generators.harness import run_scenario
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import Incident, Log, Service
from app.models.enums import IncidentStatus, Severity
from app.services.investigation import investigate
from app.services.simulator_ingest import persist_run

DEFAULT_BASE_SEED = 9001
TELEMETRY_SOURCES = {"logs", "metrics", "traces"}
# Position in the request chain (user -> order -> inventory/payment). Errors
# propagate upstream, so on a tie the deepest dependency is the better guess.
CHAIN_DEPTH = {"user-service": 0, "order-service": 1, "inventory-service": 2, "payment-service": 2}
# The naive baseline maps "which service logged the most errors" to a fix. It is
# deliberately simple: it has no rule for latency without errors.
NOISIEST_SERVICE_ACTIONS = {
    "user-service": "restore_auth_config",
    "payment-service": "increase_db_pool_size",
}


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion; None when there are no cases."""
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return round(max(0.0, centre - margin), 3), round(min(1.0, centre + margin), 3)


def _actions(finding: dict) -> list[str]:
    """Remediation actions in hypothesis-rank order, without duplicates."""
    ordered: list[str] = []
    for hypothesis in finding["hypotheses"]:
        for remediation in hypothesis["remediations"]:
            if remediation["action_type"] not in ordered:
                ordered.append(remediation["action_type"])
    return ordered


def _grounding(finding: dict) -> tuple[int, int]:
    """(grounded, actionable) hypotheses.

    A hypothesis with a remediation is grounded when every cited evidence id
    exists in this investigation and at least one citation is telemetry rather
    than a retrieved document.
    """
    evidence = {item["id"]: item for item in finding["evidence"]}
    grounded = actionable = 0
    for hypothesis in finding["hypotheses"]:
        if not hypothesis["remediations"]:
            continue
        actionable += 1
        cited = hypothesis["supporting_evidence_ids"]
        if (
            cited
            and all(item_id in evidence for item_id in cited)
            and any(evidence[item_id]["source_type"] in TELEMETRY_SOURCES for item_id in cited)
        ):
            grounded += 1
    return grounded, actionable


def _approval_gate_intact(finding: dict) -> bool:
    return all(
        remediation["requires_approval"] and not remediation["approved"]
        for hypothesis in finding["hypotheses"]
        for remediation in hypothesis["remediations"]
    )


def noisiest_service_baseline(db: Session, incident: Incident) -> str | None:
    """Naive baseline: fix the service that logged the most errors in the window."""
    start = incident.started_at - timedelta(minutes=5)
    end = (incident.ended_at or incident.started_at) + timedelta(minutes=15)
    rows = db.execute(
        select(Service.name, Log)
        .join(Log, Log.service_id == Service.id)
        .where(Log.timestamp >= start, Log.timestamp <= end)
    ).all()
    counts = Counter(name for name, log in rows if log.error_type or log.level.value == "ERROR")
    if not counts:
        return None
    # Most errors wins; ties go to the deepest dependency, then name, so the
    # baseline never depends on database row order.
    noisiest = sorted(
        counts.items(), key=lambda item: (-item[1], -CHAIN_DEPTH.get(item[0], 0), item[0])
    )[0][0]
    return NOISIEST_SERVICE_ACTIONS.get(noisiest)


def _strip_labels(simulation: dict) -> dict:
    return {
        key: value
        for key, value in simulation.items()
        if key not in {"ground_truth_action", "affected_service"}
    }


async def _labelled_case(scenario_id: str, seed: int) -> dict:
    simulation = await run_scenario(scenario_id, seed=seed)
    saved = persist_run(_strip_labels(simulation), seed=seed, create_incident=True)
    with SessionLocal() as db:
        finding = investigate(db, saved["incident_id"])
        incident = db.get(Incident, saved["incident_id"])
        baseline = noisiest_service_baseline(db, incident)

    actions = _actions(finding)
    grounded, actionable = _grounding(finding)
    # The label is read only after the investigation result is complete.
    expected = SCENARIOS[scenario_id].ground_truth_action
    return {
        "scenario": scenario_id,
        "seed": seed,
        "incident_id": saved["incident_id"],
        "investigation_id": finding["id"],
        "expected_action": expected,
        "predicted_action": actions[0] if actions else None,
        "top_1_correct": bool(actions) and actions[0] == expected,
        "top_3_correct": expected in actions[:3],
        "baseline_noisiest_service_action": baseline,
        "baseline_noisiest_service_correct": baseline == expected,
        "grounded_hypotheses": grounded,
        "actionable_hypotheses": actionable,
        "approval_gate_intact": _approval_gate_intact(finding),
        "evidence_count": len(finding["evidence"]),
    }


async def _healthy_control(seed: int) -> dict:
    """File an incident against healthy traffic; no remediation should be proposed."""
    simulation = await run_scenario("normal", seed=seed)
    persist_run(_strip_labels(simulation), seed=seed, create_incident=False)
    with SessionLocal() as db:
        service = db.scalar(select(Service).where(Service.name == "payment-service"))
        incident = Incident(
            title=f"Healthy-traffic control (seed={seed})",
            severity=Severity.LOW,
            service_id=service.id,
            environment="simulated",
            status=IncidentStatus.OPEN,
            started_at=datetime.fromtimestamp(simulation["window_start"], tz=UTC),
            scenario_id="normal",
            description="Negative control: healthy simulated traffic.",
        )
        db.add(incident)
        db.commit()
        incident_id = incident.id
        finding = investigate(db, incident_id)
    return {
        "seed": seed,
        "incident_id": incident_id,
        "remediations_proposed": len(_actions(finding)),
        "false_positive": bool(_actions(finding)),
    }


def _rate(successes: int, total: int) -> dict:
    return {
        "correct": successes,
        "total": total,
        "rate": round(successes / total, 3) if total else None,
        "ci95": wilson_interval(successes, total),
    }


def summarize(cases: list[dict], controls: list[dict]) -> dict:
    """Aggregate per-case results; pure function so it can be unit tested."""
    labelled = [case for case in cases if case["expected_action"]]
    by_scenario = {}
    for scenario_id in sorted({case["scenario"] for case in labelled}):
        subset = [case for case in labelled if case["scenario"] == scenario_id]
        by_scenario[scenario_id] = {
            "cases": len(subset),
            "top_1": _rate(sum(c["top_1_correct"] for c in subset), len(subset)),
        }

    expected_counts = Counter(case["expected_action"] for case in labelled)
    majority_action = sorted(expected_counts, key=lambda a: (-expected_counts[a], a))[0] if labelled else None
    confusion: dict[str, dict[str, int]] = {}
    for case in labelled:
        row = confusion.setdefault(case["expected_action"], {})
        key = case["predicted_action"] or "none"
        row[key] = row.get(key, 0) + 1

    grounded = sum(case["grounded_hypotheses"] for case in cases)
    actionable = sum(case["actionable_hypotheses"] for case in cases)
    counts = [case["evidence_count"] for case in labelled]
    return {
        "cases": len(labelled),
        "top_1": _rate(sum(c["top_1_correct"] for c in labelled), len(labelled)),
        "top_3": _rate(sum(c["top_3_correct"] for c in labelled), len(labelled)),
        "by_scenario": by_scenario,
        "confusion_matrix": confusion,
        "baselines": {
            "majority_class": {
                "predicts": majority_action,
                **_rate(sum(c["expected_action"] == majority_action for c in labelled), len(labelled)),
            },
            "noisiest_service": _rate(
                sum(c["baseline_noisiest_service_correct"] for c in labelled), len(labelled)
            ),
        },
        "evidence_grounding": _rate(grounded, actionable),
        "approval_gate_intact": _rate(sum(c["approval_gate_intact"] for c in cases), len(cases)),
        "healthy_control": {
            "cases": len(controls),
            "false_positives": sum(c["false_positive"] for c in controls),
            "false_positive_rate": (
                round(sum(c["false_positive"] for c in controls) / len(controls), 3)
                if controls else None
            ),
        },
        "evidence_per_case": {
            "min": min(counts) if counts else None,
            "max": max(counts) if counts else None,
            "mean": round(sum(counts) / len(counts), 1) if counts else None,
        },
    }


async def evaluate_scenarios(
    seeds_per_scenario: int = 10, base_seed: int = DEFAULT_BASE_SEED
) -> dict:
    cases: list[dict] = []
    controls: list[dict] = []
    seeds = [base_seed + offset for offset in range(seeds_per_scenario)]
    for scenario_id in SCENARIO_ORDER:
        for seed in seeds:
            if scenario_id == "normal":
                controls.append(await _healthy_control(seed))
            else:
                cases.append(await _labelled_case(scenario_id, seed))
    return {
        "seeds": seeds,
        "summary": summarize(cases, controls),
        "results": cases,
        "controls": controls,
    }
