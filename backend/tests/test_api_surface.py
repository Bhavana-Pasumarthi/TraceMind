"""Error envelope, route-template metrics, bounded memory, filters, similar incidents."""

import pytest
from app import observability
from app.database.session import SessionLocal
from app.main import app
from app.services.simulator_ingest import persist_run
from fastapi.testclient import TestClient
from simulator.generators.harness import run_scenario
from sqlalchemy import text

client = TestClient(app)


def reset_incident_runs(incident_id: int) -> None:
    """Delete every investigation artifact of an incident so tests can be re-run."""
    with SessionLocal() as db:
        params = {"i": incident_id}
        scope = "SELECT id FROM investigations WHERE incident_id = :i"
        for sql in (
            f"DELETE FROM validation_runs WHERE remediation_id IN "
            f"(SELECT id FROM remediations WHERE investigation_id IN ({scope}))",
            f"DELETE FROM remediations WHERE investigation_id IN ({scope})",
            f"DELETE FROM hypotheses WHERE investigation_id IN ({scope})",
            "DELETE FROM evidence WHERE incident_id = :i",
            "DELETE FROM investigations WHERE incident_id = :i",
        ):
            db.execute(text(sql), params)
        db.commit()


async def fresh_incident(scenario: str, seed: int) -> int:
    result = await run_scenario(scenario, seed=seed)
    incident_id = persist_run(result, seed=seed)["incident_id"]
    reset_incident_runs(incident_id)
    return incident_id


def test_unknown_route_and_missing_incident_use_the_envelope():
    for url in ("/api/nope", "/api/incidents/999999999"):
        response = client.get(url)
        body = response.json()
        assert response.status_code == 404
        assert body["error"]["code"] == "not_found"
        assert body["error"]["request_id"] == response.headers["X-Request-ID"]
        assert body["detail"] == body["error"]["message"]


def test_validation_errors_list_fields():
    response = client.get("/api/incidents", params={"limit": 0})
    body = response.json()
    assert response.status_code == 422
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"][0]["field"].endswith("limit")


def test_unhandled_errors_do_not_leak_internals():
    @app.get("/api/_boom_test")
    def boom():
        raise RuntimeError("secret connection string")

    quiet = TestClient(app, raise_server_exceptions=False)
    response = quiet.get("/api/_boom_test")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text


def test_metrics_memory_is_bounded_and_routes_are_templates():
    observability.reset_metrics()
    for index in range(5000):
        observability.record_request("GET", "/api/incidents/{incident_id}", 200, 0.003 + index * 1e-6)
    observability.record_request("GET", None, 404, 0.2)
    text = observability.prometheus_metrics()

    assert not hasattr(observability, "_latency_seconds")  # no per-request list
    assert 'path="/api/incidents/{incident_id}",status="200"} 5000' in text
    assert 'path="unmatched",status="404"} 1' in text
    assert 'le="0.01"} 5000' in text and 'le="+Inf"} 5001' in text
    assert "tracemind_http_request_duration_seconds_count 5001" in text


@pytest.mark.asyncio
async def test_investigation_endpoint_is_counted_under_its_real_route():
    incident_id = await fresh_incident("payment_latency", 63_001)
    observability.reset_metrics()

    assert client.post(f"/api/incidents/{incident_id}/investigations").status_code == 201
    assert client.post("/api/incidents/999999999/investigations").status_code == 404
    text = client.get("/metrics").text

    assert 'path="/api/incidents/{incident_id}/investigations",status="201"} 1' in text
    assert 'tracemind_investigations_total{outcome="completed"} 1' in text
    assert 'tracemind_investigations_total{outcome="rejected"} 1' in text
    assert f"/api/incidents/{incident_id}/" not in text  # raw ids never become labels


@pytest.mark.asyncio
async def test_incident_filters_and_similar_incidents():
    ids = {}
    for scenario, seed in (("db_pool_exhaustion", 63_101), ("db_pool_exhaustion", 63_102),
                           ("payment_latency", 63_103)):
        ids[seed] = await fresh_incident(scenario, seed)
        assert client.post(f"/api/incidents/{ids[seed]}/investigations").status_code == 201

    found = client.get("/api/incidents", params={"q": "seed=63101"}).json()
    assert [item["id"] for item in found] == [ids[63_101]]
    assert client.get("/api/incidents", params={"q": "100%_nothing"}).json() == []
    assert client.get("/api/incidents", params={"status": "nonsense"}).status_code == 422

    similar = client.get(f"/api/incidents/{ids[63_101]}/similar").json()
    similar_ids = {item["id"] for item in similar}
    assert ids[63_102] in similar_ids
    assert ids[63_103] not in similar_ids and ids[63_101] not in similar_ids
    assert all(item["shared_action"] == "increase_db_pool_size" for item in similar)
    assert client.get("/api/incidents/999999999/similar").status_code == 404
