# Evaluation

The deterministic investigator is scored against held-out simulator labels. Each
labelled scenario is generated under several seeds, persisted, investigated, and
only then compared with the label. Two simple baselines are scored on the same
incidents, and healthy traffic is investigated as a negative control.

```bash
# default: 10 seeds per scenario (30 labelled incidents + 10 healthy controls)
docker compose run --rm backend python scripts/evaluate.py

# larger run, full JSON saved
docker compose run --rm backend python scripts/evaluate.py \
  --seeds-per-scenario 20 --output /data/benchmark.json   # appears in ./data/

# CI gate: exit 1 if top-1 accuracy drops below the threshold
python scripts/evaluate.py --seeds-per-scenario 3 --min-top1 1.0
```

The benchmark labels (`ground_truth_action`, `affected_service`) are removed from
each simulation before ingestion and are read only after the investigator has
returned. Every (scenario, seed) pair is simulated on its own day, so one run's
telemetry cannot fall inside another run's investigation window, and re-running a
seed reuses the stored telemetry instead of duplicating it. Re-running the
benchmark therefore adds new investigation rows but does not change the results.

## Latest measured run

10 seeds per scenario (seeds 9001–9010), run in a clean
PostgreSQL 16 + pgvector database; full per-case output is in
[`results/benchmark-10-seeds.json`](results/benchmark-10-seeds.json).
Two clean-database reruns produced identical numbers.

| Method | Top-1 correct | 95% CI |
|---|---|---|
| **TraceMind rule-based investigator** | 30/30 (100.0%) | 89–100% |
| Naive baseline: fix the service with the most error logs | 20/30 (66.7%) | 49–81% |
| Majority-class baseline (always `clear_payment_latency`) | 10/30 (33.3%) | 19–51% |

- **Top-3:** 30/30 (100.0%).
- **Evidence grounding:** 30/30 (100.0%) of actionable hypotheses cite
  only evidence that exists in their investigation, including at least one
  telemetry fact (not only a retrieved document).
- **Approval gate:** 30/30 (100.0%) of investigations left every
  remediation requiring approval and unapproved.
- **Healthy-traffic control:** 0 remediations proposed across
  10 incidents filed against healthy traffic.
- **Evidence records per incident:** 5–12
  (mean 9.0).

Per scenario, the investigator is correct on all 10 seeds of each of
authentication configuration, database pool exhaustion, and payment latency. The
naive error-count baseline handles the first two but cannot identify payment
latency, because latency without errors produces no error logs.

## How to read these numbers

- **They are an upper bound, not a general accuracy estimate.** The diagnosis
  rules were written against these same three scenarios, so 100% mostly shows the
  rules and the simulator agree. Different seeds change request ids and timing,
  not the failure mechanism, so seeds are not independent samples of the real
  world. The confidence interval reflects sample size only.
- **The baselines are intentionally simple.** Beating "most errors" and
  "majority class" shows the rules use more than error counts; it does not show
  the investigator would beat an experienced engineer or a learned model.
- **The honest next test** is a scenario family the rules were not written for
  (new failure types, noisy or partial telemetry, two overlapping faults) and
  scoring both the rules and any future LLM analysis stage on it.

## Metrics

- **Top-1 / Top-3:** the held-out action appears first / in the first three
  distinct remediation actions, ordered by hypothesis rank.
- **Naive baseline:** the service with the most error logs in the incident window
  (ties go to the deepest dependency in the request chain) mapped to a fix.
- **Evidence grounding:** share of hypotheses with a remediation whose cited
  evidence ids all exist in the same investigation and include telemetry.
- **Healthy-traffic control:** an incident opened against healthy simulated
  traffic must not produce a remediation.
- **Retrieval quality:** not yet measured against a judged relevance set. The
  starter index uses deterministic feature hashing, so retrieval scores should not
  be read as semantic relevance probabilities.
- **Validation pass rate:** reported by `/api/evaluations/summary` from stored
  validation runs.
