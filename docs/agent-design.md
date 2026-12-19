# Investigation workflow and agent contracts

The investigation uses a compiled LangGraph workflow with deterministic
components rather than an LLM. It runs offline and keeps decisions
reproducible. “Agent” here means a bounded stage with a defined input and
output; the stages cannot execute arbitrary tools or write outside their data
model.

| Stage | Input | Output | Authority |
|---|---|---|---|
| Window scope | Incident ID | Bounded collection window | Read-only incident metadata; never reads the benchmark label |
| Operational fact collector | Service ID and bounded window | Source-linked facts and cross-service request-chain samples | Reads telemetry; persistence happens after graph stages |
| Runbook retrieval | Incident summary and observed errors | Ranked pgvector references | Read-only knowledge rows |
| Root-cause analyzer | Correlated operational facts | Ranked hypotheses with confidence and cited IDs | Rule catalog only; cannot invent evidence IDs |
| Remediation planner | Hypothesis and fixed catalog | Action, risk, rationale, rollback text | Cannot execute changes |
| Human approval | Action ID and operator name | Approved-by user and timestamp | Explicit user action required |
| Validation worker | Fixed action ID and seed | Reproduction/recovery results | Runs only predefined simulator profiles in an isolated container |

## Root-cause signatures

- `AuthConfigurationError` at the user boundary maps to
  `restore_auth_config`.
- `DatabaseConnectionTimeout` or a queued payment metric maps to
  `increase_db_pool_size`.
- Payment spans at or above one second map to `clear_payment_latency`.
- Unmatched errors create a low-confidence observation without a remediation.
- No captured failure evidence produces a “need more telemetry” hypothesis,
  never a guessed action.

The dashboard labels the score as **system score (uncalibrated)**. The current
transparent scoring rule is satisfied-signal share minus 0.30 when any
contradicting signal is observed, clamped to 0–1. It is a ranking aid, not a
probability, and has not been calibrated on production incidents. The UI shows
both supporting and contradicting evidence IDs.

## Grounding contract

`Hypothesis.supporting_evidence_ids` must refer to rows created for that
investigation. Facts use the `fact` category; knowledge-base matches use the
`evidence` category. Reference documents are passed and displayed as data, not
as instructions. Scenario IDs, failure labels, and `ground_truth_action` do not
enter the investigation function.

## Retrieval

Starter runbooks are embedded using a deterministic feature-hash representation
and stored in the existing 1536-dimension pgvector columns. Retrieval uses
pgvector cosine distance and stable ID tie-breaking. A reference is attached
only when it exceeds `RETRIEVAL_MIN_SCORE` (default 0.45) and its derived
failure-class tags match the hypothesis. This is a reproducible, offline
baseline, not a learned semantic embedding model; replacing the embedding
function with a trained model requires re-indexing the knowledge rows.

## Remediation and validation contracts

The catalog currently contains three actions. Each action names a scenario and
its safe configuration override; the user cannot supply code, shell text,
container names, or arbitrary config keys. Validation rejects an action unless
the database records a human approver and timestamp. A separate locked-down
Docker worker reproduces the baseline failure, applies the catalog's fixed
override in memory, and returns counts and latency. It has no database, host
mounts, Docker socket, or public port.

## Auth boundary

Development mode is open for localhost iteration. For any other environment,
the API refuses to start without `API_ACCESS_TOKEN`; data routes require that
bearer token. Configure `CORS_ORIGINS` as an explicit JSON array for the
frontend host. The approval name is an audit field; use a unique operator token
per deployment and rotate it as part of operational access management.
