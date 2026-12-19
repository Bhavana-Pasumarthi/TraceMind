#!/usr/bin/env python3
"""End-to-end demo against a running TraceMind API (standard library only).

    python scripts/demo.py                       # simulate, investigate, show the result
    python scripts/demo.py --approve "Sam Lee"   # also record a human approval
    python scripts/demo.py --approve "Sam Lee" --validate   # and run isolated validation

Exits non-zero if any step fails or ``--expect-action`` does not match the top-ranked fix.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import uuid


def call(base: str, method: str, path: str, token: str | None, body=None, headers=None):
    request = urllib.request.Request(
        f"{base}/api{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read() or b"{}")
        message = payload.get("error", {}).get("message") or payload.get("detail") or exc.reason
        sys.exit(f"{method} {path} failed with {exc.code}: {message}")
    except urllib.error.URLError as exc:
        sys.exit(f"Cannot reach {base}: {exc.reason}. Is the stack running?")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=os.environ.get("TRACEMIND_URL", "http://localhost:8000"))
    parser.add_argument("--token", default=os.environ.get("API_ACCESS_TOKEN"))
    parser.add_argument("--scenario", default="db_pool_exhaustion",
                        choices=["db_pool_exhaustion", "auth_config_failure", "payment_latency"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--approve", metavar="NAME", help="approver name to record")
    parser.add_argument("--validate", action="store_true", help="validate in the isolated worker")
    parser.add_argument("--expect-action", help="fail unless this action is ranked first")
    args = parser.parse_args()
    base, token = args.base_url.rstrip("/"), args.token

    health = call(base, "GET", "/health", None)
    print(f"1. API healthy (database: {health['database']})")
    seeded = call(base, "POST", "/knowledge/seed", token)
    print(f"2. Runbooks indexed: {seeded['runbooks_indexed']}")
    run = call(base, "POST", "/simulator/runs", token,
               {"scenario_id": args.scenario, "seed": args.seed})
    incident_id = run["incident_id"]
    note = " (existing telemetry reused)" if run.get("reused_existing_telemetry") else ""
    print(f"3. Simulated {args.scenario} seed={args.seed} -> incident #{incident_id}{note}")

    key = f"demo-{args.scenario}-{args.seed}-{uuid.uuid4().hex[:8]}"
    result = call(base, "POST", f"/incidents/{incident_id}/investigations", token,
                  headers={"Idempotency-Key": key})
    print(f"4. Investigation #{result['id']}: {len(result['evidence'])} evidence records, "
          f"{len(result['hypotheses'])} hypotheses")
    for hypothesis in result["hypotheses"]:
        print(f"   #{hypothesis['rank']} {hypothesis['hypothesis_text']} "
              f"(score {hypothesis['confidence']:.2f}, "
              f"cites {len(hypothesis['supporting_evidence_ids'])} evidence items)")

    top = next((r for h in result["hypotheses"] for r in h["remediations"]), None)
    if args.expect_action and (top is None or top["action_type"] != args.expect_action):
        sys.exit(f"Expected top action {args.expect_action}, got {top and top['action_type']}")
    if top is None:
        print("5. No remediation proposed.")
        return
    print(f"5. Proposed fix: {top['action_type']} ({top['risk_level']} risk) - awaiting approval")

    if args.approve:
        call(base, "POST", f"/remediations/{top['id']}/approve", token,
             {"approver_name": args.approve, "confirm": True})
        print(f"6. Approved by {args.approve}")
        if args.validate:
            validation = call(base, "POST", f"/remediations/{top['id']}/validate", token)
            print(f"7. Validation {validation['status']}: {validation['summary']}")
            if validation["status"] != "passed":
                sys.exit(1)
    print("Done. Open the dashboard to explore the evidence.")


if __name__ == "__main__":
    main()
