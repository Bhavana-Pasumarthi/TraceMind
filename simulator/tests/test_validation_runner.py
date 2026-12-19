import asyncio

import pytest

from simulator.validation_runner import ValidationRequest, validate


@pytest.mark.parametrize(
    "action_type",
    ["restore_auth_config", "increase_db_pool_size", "clear_payment_latency"],
)
def test_predefined_remediation_reproduces_then_removes_its_symptom(action_type):
    result = asyncio.run(validate(ValidationRequest(action_type=action_type, seed=71)))

    assert result["passed"] is True
    assert result["requests"]["baseline"] > 0
    assert result["requests"]["fixed"] > 0
    assert result["checks"] == [
        "baseline symptom reproduced",
        "fixed configuration removed symptom",
    ]
