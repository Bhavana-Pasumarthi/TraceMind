"""Generate one deterministic simulator scenario and persist its evidence."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import sys
from pathlib import Path

# ``python scripts/generate_incidents.py`` puts scripts/ first on sys.path.
# Add the repository root so ``app`` and the mounted simulator package resolve
# the same way in Docker Compose and when run from a checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simulator.failure_scenarios.definitions import SCENARIOS
from simulator.generators.harness import run_scenario
from app.services.simulator_ingest import persist_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), default="db_pool_exhaustion")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--no-incident", action="store_true",
        help="persist telemetry without creating the labeled incident row",
    )
    args = parser.parse_args()

    # Scenario services emit JSON logs to stdout for container observability;
    # capture those here because the harness already collects them as events.
    with redirect_stdout(StringIO()):
        result = asyncio.run(run_scenario(args.scenario, seed=args.seed))
    persisted = persist_run(result, seed=args.seed, create_incident=not args.no_incident)
    print(json.dumps(persisted, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
