"""Run the root-cause benchmark against held-out simulator labels.

Examples:
    python scripts/evaluate.py
    python scripts/evaluate.py --seeds-per-scenario 20 --output docs/results/latest.json
    python scripts/evaluate.py --seeds-per-scenario 3 --min-top1 1.0   # CI gate
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.evaluation.benchmark import DEFAULT_BASE_SEED, evaluate_scenarios  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds-per-scenario", type=int, default=10)
    parser.add_argument("--base-seed", type=int, default=DEFAULT_BASE_SEED)
    parser.add_argument("--output", type=Path, help="write the full JSON report here")
    parser.add_argument("--min-top1", type=float, help="exit 1 if top-1 accuracy is lower")
    args = parser.parse_args()

    report = asyncio.run(evaluate_scenarios(args.seeds_per_scenario, args.base_seed))
    text = json.dumps(report, indent=2, sort_keys=True, default=str)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n")
    print(json.dumps(report["summary"], indent=2, sort_keys=True, default=str))

    top1 = report["summary"]["top_1"]["rate"]
    if args.min_top1 is not None and (top1 is None or top1 < args.min_top1):
        print(f"top-1 accuracy {top1} is below the required {args.min_top1}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
