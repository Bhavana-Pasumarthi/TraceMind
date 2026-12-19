import ast
from pathlib import Path

import pytest
from app.agents.workflow import build_investigation_graph
from app.api.remediations import _validation_seed_for_incident
from app.models.enums import LogLevel, TraceStatus
from app.models.incident import Incident
from app.models.log import Log
from app.models.metric import Metric
from app.models.service import Service
from app.models.trace import Trace
from app.services.investigation import (
    _diagnoses,
    _select_context_rows,
    select_relevant_retrievals,
)
from app.services.knowledge import FAILURE_CLASSES, embed_text, parse_failure_class


def test_database_pool_rule_cites_observed_pool_evidence():
    logs = [
        Log(
            id=11,
            level=LogLevel.ERROR,
            error_type="DatabaseConnectionTimeout",
            message="Timed out waiting for a database connection",
        )
    ]
    payment = Service(id=4, name="payment-service")
    metrics = [Metric(id=12, service=payment, queue_length=8)]

    result = _diagnoses(logs, metrics, [])[0]

    assert result["action"] == "increase_db_pool_size"
    assert result["confidence"] >= 0.9
    assert {row.id for row in result["support"]} == {11, 12}


def test_latency_rule_only_uses_slow_payment_spans():
    payment = Service(id=4, name="payment-service")
    span = Trace(
        id=21,
        service=payment,
        operation="charge",
        duration_ms=1250,
        status=TraceStatus.OK,
    )

    result = _diagnoses([], [], [span])[0]

    assert result["action"] == "clear_payment_latency"
    assert result["support"] == [span]


def test_no_signal_does_not_recommend_an_unsafe_action():
    result = _diagnoses([], [], [])[0]

    assert result["action"] is None
    assert "more telemetry" in result["text"]


def test_offline_embedding_is_stable_and_normalized():
    first = embed_text("database connection pool wait timeout")
    second = embed_text("database connection pool wait timeout")

    assert first == second
    assert len(first) == 1536
    assert sum(value * value for value in first) == pytest.approx(1.0)


def test_langgraph_workflow_has_bounded_investigation_stages():
    graph = build_investigation_graph()

    assert set(graph.get_graph().nodes) == {
        "__start__",
        "scope_window",
        "collect_operational_facts",
        "retrieve_runbook_context",
        "rank_root_cause_hypotheses",
        "__end__",
    }


def test_payment_latency_does_not_cite_authentication_runbook():
    docs = [
        {"title": "Authentication service configuration failures", "content": "restore auth configuration", "score": 0.95, "failure_classes": ["restore_auth_config"]},
        {"title": "Payment latency", "content": "slow payment spans", "score": 0.58, "failure_classes": ["clear_payment_latency"]},
    ]
    selected = select_relevant_retrievals(docs, "clear_payment_latency")
    assert [item["title"] for item in selected] == ["Payment latency"]


def test_retrieval_requires_minimum_score_and_matching_failure_tag():
    docs = [
        {"title": "Payment latency", "content": "slow payment", "score": 0.2},
        {"title": "Authentication", "content": "login auth", "score": 0.9},
    ]
    assert select_relevant_retrievals(docs, "clear_payment_latency") == []
    # Tags are explicit: matching words in the text no longer create a failure class.
    assert parse_failure_class("# Auth\n<!-- failure_class: restore_auth_config -->") == "restore_auth_config"
    assert parse_failure_class("# Auth\nlogin auth failures") is None
    assert parse_failure_class("<!-- failure_class: rm_rf -->") is None


def test_failure_classes_match_the_remediation_catalog():
    from app.services.investigation import REMEDIATION_CATALOG

    assert set(REMEDIATION_CATALOG) == set(FAILURE_CLASSES)


def test_contradicting_pool_signal_reduces_uncalibrated_score():
    payment = Service(id=4, name="payment-service")
    observed_queue = Metric(id=12, service=payment, queue_length=8, db_connections=20)
    contradictory_sample = Metric(id=13, service=payment, queue_length=0, db_connections=0)
    baseline = _diagnoses([], [observed_queue], [])[0]
    mixed = _diagnoses([], [observed_queue, contradictory_sample], [])[0]
    assert mixed["confidence"] < baseline["confidence"]
    assert contradictory_sample in mixed["contradictions"]


def test_validation_prefers_stored_seed_and_falls_back_to_legacy_title():
    stored = Incident(id=9, title="renamed by an operator", simulation_seed=4_000_000_001)
    assert _validation_seed_for_incident(stored) == 4_000_000_001
    legacy = Incident(id=9, title="Simulated incident: payment_latency (seed=817)")
    assert _validation_seed_for_incident(legacy) == 817


def test_routine_info_logs_are_not_persisted_as_context_evidence():
    routine = Log(id=1, level=LogLevel.INFO, message="Charged order successfully")
    warning = Log(id=2, level=LogLevel.WARNING, message="Retrying request")
    assert _select_context_rows("logs", [routine, warning], set()) == [warning]


def test_cited_log_is_kept_even_when_it_is_not_top_context():
    routine = Log(id=1, level=LogLevel.INFO, message="Signal supporting a rule")
    context = [Log(id=i, level=LogLevel.WARNING, message="warning") for i in range(2, 8)]
    selected = _select_context_rows("logs", [routine, *context], {("logs", 1)})
    assert routine in selected
    assert len([row for row in selected if row.level == LogLevel.WARNING]) == 3


def test_investigation_path_does_not_reference_ground_truth_fields():
    source_files = [
        Path(__file__).parents[1] / "app" / "services" / "investigation.py",
        Path(__file__).parents[1] / "app" / "agents" / "workflow.py",
    ]
    forbidden = {"scenario_id", "ground_truth_action", "affected_service"}
    for path in source_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        referenced = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        referenced |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert not (forbidden & referenced), f"Ground-truth field referenced in {path.name}"
