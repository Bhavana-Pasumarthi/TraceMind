"""Safe runtime knobs for the simulated services.

Only the fields already used by failure scenarios can be changed.
There is no generic eval or shell execution.
"""

from pydantic import BaseModel, ConfigDict, Field

from simulator.services.config import settings

ALLOWED_FIELDS = (
    "auth_enabled",
    "db_pool_size",
    "payment_extra_latency_ms",
    "inventory_extra_latency_ms",
)


class SimConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auth_enabled: bool | None = None
    db_pool_size: int | None = Field(default=None, ge=1, le=100)
    payment_extra_latency_ms: int | None = Field(default=None, ge=0, le=10000)
    inventory_extra_latency_ms: int | None = Field(default=None, ge=0, le=10000)


def apply_config(update: SimConfigUpdate, on_pool_change=None) -> dict:
    applied = {}
    data = update.model_dump(exclude_none=True)
    for key, value in data.items():
        setattr(settings, key, value)
        applied[key] = value
    if "db_pool_size" in applied and on_pool_change is not None:
        on_pool_change(int(applied["db_pool_size"]))
    return applied


def install_control_routes(app, on_pool_change=None) -> None:
    @app.post("/_sim/config")
    def set_config(update: SimConfigUpdate) -> dict:
        return {"applied": apply_config(update, on_pool_change=on_pool_change)}
