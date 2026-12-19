from fastapi import APIRouter
from simulator.generators.harness import run_scenario

from app.database.session import SessionLocal
from app.schemas.api import SimulatorRunRequest
from app.services.simulator_ingest import persist_run

router = APIRouter(tags=["simulator"])


@router.post("/simulator/runs", status_code=201)
async def create_simulator_run(
    request: SimulatorRunRequest,
) -> dict:
    result = await run_scenario(request.scenario_id, seed=request.seed)
    return persist_run(
        result,
        seed=request.seed,
        create_incident=request.create_incident,
        session_factory=SessionLocal,
    )
