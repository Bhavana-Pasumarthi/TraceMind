"""
Phase 1 exit-criteria test: the app boots and can prove DB connectivity.
Run with: pytest backend/tests -v
(requires the db service to be up — see README "Running tests")
"""

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_check_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_request_id_is_echoed_and_metrics_are_exposed():
    response = client.get("/api/health", headers={"X-Request-ID": "tier1-check-42"})
    assert response.headers["X-Request-ID"] == "tier1-check-42"
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "tracemind_http_requests_total" in metrics.text
