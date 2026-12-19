from typing import Literal

from pydantic import BaseModel, Field

ScenarioId = Literal[
    "normal",
    "auth_config_failure",
    "db_pool_exhaustion",
    "payment_latency",
]


class SimulatorRunRequest(BaseModel):
    scenario_id: ScenarioId = "db_pool_exhaustion"
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    create_incident: bool = True


class RemediationApprovalRequest(BaseModel):
    approver_name: str = Field(min_length=2, max_length=100)
    confirm: Literal[True]


class IncidentStatusRequest(BaseModel):
    status: Literal["open", "investigating", "resolved", "closed"]
