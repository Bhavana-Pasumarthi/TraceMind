"""Isolated validation worker; accepts only fixed remediation action IDs."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from simulator.failure_scenarios.definitions import SCENARIOS
from simulator.failure_scenarios.validation_profiles import VALIDATION_PROFILES
from simulator.generators.harness import run_scenario, run_scenario_with_overrides

app = FastAPI(title="TraceMind Validation Worker", docs_url=None, redoc_url=None)


class ValidationRequest(BaseModel):
    action_type: Literal[
        "restore_auth_config",
        "increase_db_pool_size",
        "clear_payment_latency",
    ]
    seed: int = Field(default=42, ge=0, le=2**32 - 1)


def _payment_latency(result: dict) -> float:
    durations = [
        event["duration_ms"]
        for event in result["events"]
        if event.get("kind") == "span" and event.get("service") == "payment-service"
    ]
    return sum(durations) / len(durations) if durations else 0.0


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "validation_mode": "fixed-simulator-scenarios"}


@app.post("/validate")
async def validate(request: ValidationRequest) -> dict:
    scenario_id = VALIDATION_PROFILES[request.action_type]
    baseline = await run_scenario(scenario_id, seed=request.seed)
    if request.action_type == "restore_auth_config":
        overrides = {"auth_enabled": True}
    elif request.action_type == "increase_db_pool_size":
        overrides = {"db_pool_size": SCENARIOS[scenario_id].concurrency}
    else:
        overrides = {"payment_extra_latency_ms": 0}
    fixed = await run_scenario_with_overrides(scenario_id, seed=request.seed, **overrides)

    baseline_failures = sum(status >= 400 for status in baseline["http_statuses"])
    fixed_failures = sum(status >= 400 for status in fixed["http_statuses"])
    before_latency = _payment_latency(baseline)
    after_latency = _payment_latency(fixed)
    passed = (
        before_latency >= 1000.0 and after_latency < 1000.0
        if request.action_type == "clear_payment_latency"
        else baseline_failures > 0 and fixed_failures == 0
    )
    return {
        "passed": passed,
        "scenario": scenario_id,
        "requests": {
            "baseline": len(baseline["http_statuses"]),
            "fixed": len(fixed["http_statuses"]),
        },
        "baseline_failures": baseline_failures,
        "fixed_failures": fixed_failures,
        "payment_latency_before_ms": round(before_latency, 2),
        "payment_latency_after_ms": round(after_latency, 2),
        "checks": ["baseline symptom reproduced", "fixed configuration removed symptom"],
    }
